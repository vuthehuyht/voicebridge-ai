"""Unit tests for Avatar request schemas (app.schemas.requests.avatar)."""

import pytest
from pydantic import ValidationError

from app.schemas.requests.avatar import (
    MAX_AVATAR_SIZE_BYTES,
    AvatarConfirmRequest,
    AvatarUploadUrlRequest,
)


@pytest.mark.parametrize("mime", ["image/jpeg", "image/png", "image/webp"])
def test_avatar_upload_url_request_valid_mime_and_size_bounds(mime: str) -> None:
    req_min = AvatarUploadUrlRequest(fileName="a.png", fileType=mime, fileSizeBytes=1)  # type: ignore[arg-type]
    assert req_min.file_size_bytes == 1

    req_max = AvatarUploadUrlRequest(
        fileName="b.png",
        fileType=mime,  # type: ignore[arg-type]
        fileSizeBytes=MAX_AVATAR_SIZE_BYTES,
    )
    assert req_max.file_size_bytes == MAX_AVATAR_SIZE_BYTES


def test_avatar_upload_url_request_rejects_invalid_size_and_mime() -> None:
    with pytest.raises(ValidationError):
        AvatarUploadUrlRequest(fileName="a.png", fileType="image/png", fileSizeBytes=0)

    with pytest.raises(ValidationError):
        AvatarUploadUrlRequest(
            fileName="a.png",
            fileType="image/png",
            fileSizeBytes=MAX_AVATAR_SIZE_BYTES + 1,
        )

    with pytest.raises(ValidationError):
        AvatarUploadUrlRequest(
            fileName="a.gif",
            fileType="image/gif",  # type: ignore[arg-type]
            fileSizeBytes=100,
        )

    with pytest.raises(ValidationError):
        AvatarUploadUrlRequest(fileName="", fileType="image/png", fileSizeBytes=100)


def test_avatar_confirm_request_validation() -> None:
    req = AvatarConfirmRequest(s3Key="avatars/u-1/pic.png")
    assert req.s3_key == "avatars/u-1/pic.png"

    with pytest.raises(ValidationError):
        AvatarConfirmRequest(s3Key="")

    with pytest.raises(ValidationError):
        AvatarConfirmRequest(s3Key="a" * 513)
