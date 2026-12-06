"""Unit tests for S3 Storage Integration (app.integrations.s3)."""

from unittest.mock import AsyncMock, MagicMock

import pytest
from botocore.exceptions import ClientError

from app.core.exceptions import BadGatewayException
from app.integrations.s3 import AwsS3Client, get_s3_client


async def test_s3_presigned_urls_and_upload() -> None:
    s3 = get_s3_client()
    s3_key = "avatars/user-123/avatar.png"

    # 1. Generate presigned upload URL
    upload_data = await s3.generate_presigned_upload_url(
        s3_key=s3_key,
        content_type="image/png",
        max_size_bytes=2097152,
    )
    assert upload_data["s3Key"] == s3_key
    assert "uploadUrl" in upload_data
    assert upload_data["maxSizeBytes"] == 2097152

    # 2. Object does not exist initially
    assert await s3.object_exists(s3_key) is False
    assert await s3.head_object(s3_key) is None

    # 3. Upload bytes directly
    image_bytes = b"\x89PNG\r\n\x1a\n" + b"\x00" * 100
    cdn_url = await s3.upload_bytes(s3_key, image_bytes, content_type="image/png")
    assert s3_key in cdn_url
    assert await s3.object_exists(s3_key) is True
    assert await s3.head_object(s3_key) == {
        "content_length": len(image_bytes),
        "content_type": "image/png",
    }

    # 4. Generate presigned download URL
    download_url = await s3.generate_presigned_download_url(s3_key, expires_in=1800)
    assert s3_key in download_url
    assert "expires=1800" in download_url


async def test_mock_s3_delete_prefix_only_deletes_matching_prefix() -> None:
    s3 = get_s3_client()
    await s3.upload_bytes("avatars/user-1/a.png", b"aaa", content_type="image/png")
    await s3.upload_bytes("avatars/user-1/b.png", b"bbb", content_type="image/png")
    await s3.upload_bytes("avatars/user-2/c.png", b"ccc", content_type="image/png")

    deleted = await s3.delete_prefix("avatars/user-1/")

    assert deleted == 2
    assert await s3.object_exists("avatars/user-1/a.png") is False
    assert await s3.object_exists("avatars/user-1/b.png") is False
    assert await s3.object_exists("avatars/user-2/c.png") is True

    with pytest.raises(ValueError, match="non-empty"):
        await s3.delete_prefix("")
    with pytest.raises(ValueError, match="non-empty"):
        await s3.delete_prefix("///")


async def test_aws_s3_delete_prefix_paginates_handles_partial_errors_and_client_error() -> None:
    mock_boto = AsyncMock()
    mock_boto.list_objects_v2.side_effect = [
        {
            "Contents": [{"Key": "avatars/u1/1.png"}, {"Key": "avatars/u1/2.png"}],
            "IsTruncated": True,
            "NextContinuationToken": "tok-2",
        },
        {
            "Contents": [{"Key": "avatars/u1/3.png"}],
            "IsTruncated": False,
        },
    ]
    mock_boto.delete_objects.side_effect = [
        {"Errors": [{"Key": "avatars/u1/2.png", "Code": "AccessDenied"}]},
        {"Errors": []},
    ]

    s3 = AwsS3Client(bucket_name="live-bucket", region="ap-southeast-1")
    ctx = MagicMock()
    ctx.__aenter__ = AsyncMock(return_value=mock_boto)
    ctx.__aexit__ = AsyncMock(return_value=False)
    s3.session = MagicMock()
    s3.session.client.return_value = ctx

    with pytest.raises(ValueError, match="non-empty"):
        await s3.delete_prefix("/")

    deleted = await s3.delete_prefix("avatars/u1/")

    # 3 attempted minus 1 reported error = 2 successfully deleted
    assert deleted == 2
    assert mock_boto.delete_objects.await_count == 2

    mock_boto.list_objects_v2.side_effect = ClientError(
        {"Error": {"Code": "AccessDenied", "Message": "Denied"}},
        "ListObjectsV2",
    )
    with pytest.raises(BadGatewayException, match="Storage service error"):
        await s3.delete_prefix("avatars/u1/")


def test_s3client_is_abstract_and_implemented_by_every_client() -> None:
    # The ABC contract makes a missing method fail at instantiation instead of mid-request.
    import inspect

    from app.integrations.s3 import AwsS3Client, MockS3Client, S3Client

    with pytest.raises(TypeError):
        S3Client()  # type: ignore[abstract]
    for impl in (MockS3Client, AwsS3Client):
        assert issubclass(impl, S3Client)
        assert not inspect.isabstract(impl)


async def test_aws_s3_client_reuses_persistent_client_and_closes_on_aclose() -> None:
    mock_boto = AsyncMock()
    mock_boto.head_object = AsyncMock(return_value={})
    mock_boto.put_object = AsyncMock(return_value={})

    s3 = AwsS3Client(bucket_name="live-bucket", region="ap-southeast-1")
    ctx = MagicMock()
    ctx.__aenter__ = AsyncMock(return_value=mock_boto)
    ctx.__aexit__ = AsyncMock(return_value=False)
    s3.session = MagicMock()
    s3.session.client.return_value = ctx

    assert s3._boto_config.connect_timeout == 5
    assert s3._boto_config.read_timeout == 15

    await s3.startup()
    await s3.upload_bytes("tts/rm_1/seg-1_en-US.mp3", b"abc", content_type="audio/mpeg")
    assert await s3.object_exists("tts/rm_1/seg-1_en-US.mp3") is True
    assert s3.session.client.call_count == 1

    await s3.aclose()
    ctx.__aexit__.assert_awaited_once()
    assert s3._client is None


async def test_aws_s3_presigned_post_enforces_size_and_content_type_and_head_object() -> None:
    mock_boto = AsyncMock()
    mock_boto.generate_presigned_post = AsyncMock(
        return_value={
            "url": "https://live-bucket.s3.ap-southeast-1.amazonaws.com",
            "fields": {"key": "avatars/u1/a.png", "Content-Type": "image/png"},
        }
    )
    mock_boto.head_object = AsyncMock(
        side_effect=[
            {"ContentLength": 1024, "ContentType": "image/png"},
            ClientError({"Error": {"Code": "404", "Message": "Not Found"}}, "HeadObject"),
            ClientError({"Error": {"Code": "AccessDenied", "Message": "Denied"}}, "HeadObject"),
        ]
    )

    s3 = AwsS3Client(bucket_name="live-bucket", region="ap-southeast-1")
    ctx = MagicMock()
    ctx.__aenter__ = AsyncMock(return_value=mock_boto)
    ctx.__aexit__ = AsyncMock(return_value=False)
    s3.session = MagicMock()
    s3.session.client.return_value = ctx

    presigned = await s3.generate_presigned_upload_url(
        s3_key="avatars/u1/a.png",
        content_type="image/png",
        max_size_bytes=2097152,
        expires_in=900,
    )
    assert presigned["uploadUrl"] == "https://live-bucket.s3.ap-southeast-1.amazonaws.com"
    assert presigned["fields"]["key"] == "avatars/u1/a.png"
    mock_boto.generate_presigned_post.assert_awaited_once_with(
        Bucket="live-bucket",
        Key="avatars/u1/a.png",
        Fields={"Content-Type": "image/png"},
        Conditions=[
            {"Content-Type": "image/png"},
            ["content-length-range", 1, 2097152],
        ],
        ExpiresIn=900,
    )

    meta = await s3.head_object("avatars/u1/a.png")
    assert meta == {"content_length": 1024, "content_type": "image/png"}
    assert await s3.head_object("avatars/u1/missing.png") is None
    with pytest.raises(BadGatewayException, match="Storage service error"):
        await s3.head_object("avatars/u1/denied.png")


async def test_mock_download_bytes_round_trip() -> None:
    s3 = get_s3_client()
    await s3.upload_bytes("transcripts/rm-1/master.json", b'{"ok":true}', "application/json")
    assert await s3.download_bytes("transcripts/rm-1/master.json") == b'{"ok":true}'


async def test_mock_download_bytes_missing_returns_none() -> None:
    s3 = get_s3_client()
    assert await s3.download_bytes("transcripts/rm-missing/master.json") is None


async def test_aws_s3_download_bytes_handles_success_missing_and_error() -> None:
    body = AsyncMock()
    body.read = AsyncMock(return_value=b"hello-s3")
    mock_boto = AsyncMock()
    mock_boto.get_object.side_effect = [
        {"Body": body},
        ClientError({"Error": {"Code": "NoSuchKey", "Message": "Missing"}}, "GetObject"),
        ClientError({"Error": {"Code": "AccessDenied", "Message": "Denied"}}, "GetObject"),
    ]

    s3 = AwsS3Client(bucket_name="live-bucket", region="ap-southeast-1")
    ctx = MagicMock()
    ctx.__aenter__ = AsyncMock(return_value=mock_boto)
    ctx.__aexit__ = AsyncMock(return_value=False)
    s3.session = MagicMock()
    s3.session.client.return_value = ctx

    assert await s3.download_bytes("k1") == b"hello-s3"
    assert await s3.download_bytes("k-missing") is None
    with pytest.raises(BadGatewayException, match="Storage service error"):
        await s3.download_bytes("k-denied")


async def test_mock_presigned_download_url_carries_sanitized_filename() -> None:
    s3 = get_s3_client()
    url = await s3.generate_presigned_download_url(
        "transcripts/rm-1/srt/vi-VN.srt",
        download_filename='room "1"\r\n.srt',
    )
    assert "filename=room_1_.srt" in url


async def test_aws_presigned_download_url_sets_content_disposition() -> None:
    mock_boto = AsyncMock()
    mock_boto.generate_presigned_url.return_value = "https://s3.example.com/signed"
    s3 = AwsS3Client(bucket_name="live-bucket", region="ap-southeast-1")
    ctx = MagicMock()
    ctx.__aenter__ = AsyncMock(return_value=mock_boto)
    ctx.__aexit__ = AsyncMock(return_value=False)
    s3.session = MagicMock()
    s3.session.client.return_value = ctx

    url = await s3.generate_presigned_download_url(
        "transcripts/rm-1/transcript.txt",
        expires_in=3600,
        download_filename="ABC-123.txt",
    )
    assert url == "https://s3.example.com/signed"
    mock_boto.generate_presigned_url.assert_awaited_once_with(
        "get_object",
        Params={
            "Bucket": "live-bucket",
            "Key": "transcripts/rm-1/transcript.txt",
            "ResponseContentDisposition": 'attachment; filename="ABC-123.txt"',
        },
        ExpiresIn=3600,
    )


async def test_delete_object_only_removes_exact_key() -> None:
    s3 = get_s3_client()
    await s3.upload_bytes("summaries/rm_1", b"one")
    await s3.upload_bytes("summaries/rm_10/summary.json", b"ten")
    await s3.delete_object("summaries/rm_1")
    assert await s3.object_exists("summaries/rm_1") is False
    assert await s3.object_exists("summaries/rm_10/summary.json") is True


async def test_aws_s3_delete_prefix_raises_on_partial_error_when_enabled() -> None:
    mock_boto = AsyncMock()
    mock_boto.list_objects_v2.return_value = {
        "Contents": [{"Key": "transcripts/rm-1/master.json"}],
        "IsTruncated": False,
    }
    mock_boto.delete_objects.return_value = {
        "Errors": [{"Key": "transcripts/rm-1/master.json", "Code": "AccessDenied"}]
    }
    s3 = AwsS3Client(bucket_name="live-bucket", region="ap-southeast-1")
    ctx = MagicMock()
    ctx.__aenter__ = AsyncMock(return_value=mock_boto)
    ctx.__aexit__ = AsyncMock(return_value=False)
    s3.session = MagicMock()
    s3.session.client.return_value = ctx

    with pytest.raises(BadGatewayException, match="Storage service error"):
        await s3.delete_prefix("transcripts/rm-1/", raise_on_partial_error=True)
