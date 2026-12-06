"""S3 Integration: Amazon S3 Presigned URLs & Permanent Storage.

Wraps presigned upload/download URLs, object existence verification, and asset uploads
with automatic offline mock support for local and test environments.
"""

import asyncio
import contextlib
import logging
import os
import re
from abc import ABC, abstractmethod
from typing import Any

import aioboto3
from botocore.config import Config
from botocore.exceptions import ClientError

from app.core.config import get_settings
from app.core.exceptions import BadGatewayException

logger = logging.getLogger(__name__)

_SAFE_DOWNLOAD_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


def _sanitize_download_filename(filename: str) -> str:
    """Keep only ASCII filename characters safe for Content-Disposition headers."""
    cleaned = _SAFE_DOWNLOAD_FILENAME_RE.sub("_", filename).strip("._")
    return cleaned or "transcript"


class S3Client(ABC):
    """Interface for Amazon S3 asset operations."""

    @abstractmethod
    async def generate_presigned_upload_url(
        self,
        s3_key: str,
        content_type: str,
        max_size_bytes: int = 2097152,
        expires_in: int = 900,
    ) -> dict[str, Any]: ...

    @abstractmethod
    async def generate_presigned_download_url(
        self,
        s3_key: str,
        expires_in: int = 3600,
        *,
        download_filename: str | None = None,
    ) -> str: ...

    @abstractmethod
    async def object_exists(self, s3_key: str) -> bool: ...

    @abstractmethod
    async def head_object(self, s3_key: str) -> dict[str, Any] | None: ...

    @abstractmethod
    async def upload_bytes(
        self,
        s3_key: str,
        data: bytes,
        content_type: str = "application/octet-stream",
    ) -> str: ...

    @abstractmethod
    async def download_bytes(self, s3_key: str) -> bytes | None: ...

    @abstractmethod
    async def delete_object(self, s3_key: str) -> None:
        """Delete a single object at the exact given key."""

    @abstractmethod
    async def delete_prefix(
        self,
        prefix: str,
        *,
        raise_on_partial_error: bool = False,
    ) -> int:
        """Delete all objects stored under the given key prefix and return count deleted."""

    def build_cdn_url(self, s3_key: str) -> str:
        """Build the public CDN URL for an uploaded S3 object key."""
        settings = get_settings()
        base = settings.s3.cdn_base_url.rstrip("/")
        return f"{base}/{s3_key.lstrip('/')}"


class MockS3Client(S3Client):
    """In-memory offline mock for local development and pytest suites."""

    def __init__(self) -> None:
        self.storage: dict[str, bytes] = {}
        self.content_types: dict[str, str] = {}

    async def generate_presigned_upload_url(
        self,
        s3_key: str,
        content_type: str,
        max_size_bytes: int = 2097152,
        expires_in: int = 900,
    ) -> dict[str, Any]:
        settings = get_settings()
        logger.info("Generated mock presigned upload URL for: %s", s3_key)
        return {
            "uploadUrl": f"/api/v1/users/me/avatar/mock-upload/{s3_key}",
            "s3Key": s3_key,
            "fields": {
                "key": s3_key,
                "Content-Type": content_type,
                "bucket": settings.s3.bucket_name,
            },
            "expiresIn": expires_in,
            "maxSizeBytes": max_size_bytes,
        }

    async def generate_presigned_download_url(
        self,
        s3_key: str,
        expires_in: int = 3600,
        *,
        download_filename: str | None = None,
    ) -> str:
        base = f"{self.build_cdn_url(s3_key)}?expires={expires_in}"
        if download_filename:
            return f"{base}&filename={_sanitize_download_filename(download_filename)}"
        return base

    async def object_exists(self, s3_key: str) -> bool:
        return s3_key in self.storage

    async def head_object(self, s3_key: str) -> dict[str, Any] | None:
        if s3_key not in self.storage:
            return None
        return {
            "content_length": len(self.storage[s3_key]),
            "content_type": self.content_types.get(s3_key, "application/octet-stream"),
        }

    async def upload_bytes(
        self,
        s3_key: str,
        data: bytes,
        content_type: str = "application/octet-stream",
    ) -> str:
        self.storage[s3_key] = data
        self.content_types[s3_key] = content_type
        logger.info("Mock S3 uploaded %d bytes to %s", len(data), s3_key)
        return self.build_cdn_url(s3_key)

    async def download_bytes(self, s3_key: str) -> bytes | None:
        return self.storage.get(s3_key)

    async def delete_object(self, s3_key: str) -> None:
        self.storage.pop(s3_key, None)
        self.content_types.pop(s3_key, None)

    async def delete_prefix(
        self,
        prefix: str,
        *,
        raise_on_partial_error: bool = False,
    ) -> int:
        if not prefix or not prefix.strip("/"):
            raise ValueError("S3 delete prefix must be non-empty")
        matching_keys = [key for key in self.storage if key.startswith(prefix)]
        for key in matching_keys:
            self.storage.pop(key, None)
            self.content_types.pop(key, None)
        logger.info("Mock S3 deleted %d object(s) under prefix %s", len(matching_keys), prefix)
        return len(matching_keys)


class AwsS3Client(S3Client):
    """Production Amazon S3 client using aioboto3."""

    def __init__(
        self,
        bucket_name: str,
        region: str = "ap-southeast-1",
        aws_access_key_id: str | None = None,
        aws_secret_access_key: str | None = None,
        aws_session_token: str | None = None,
        endpoint_url: str | None = None,
    ) -> None:
        self.bucket_name = bucket_name
        self.region = region
        # Regional S3 endpoint avoids 307 redirects that break browser CORS preflight on PUT.
        self.endpoint_url = endpoint_url or f"https://s3.{region}.amazonaws.com"
        self._boto_config = Config(
            signature_version="s3v4",
            s3={"addressing_style": "virtual"},
            connect_timeout=5,
            read_timeout=15,
            max_pool_connections=50,
        )
        session_kwargs: dict[str, str] = {"region_name": region}
        if aws_access_key_id and aws_secret_access_key:
            session_kwargs["aws_access_key_id"] = aws_access_key_id
            session_kwargs["aws_secret_access_key"] = aws_secret_access_key
            if aws_session_token:
                session_kwargs["aws_session_token"] = aws_session_token
        self.session = aioboto3.Session(**session_kwargs)
        self._client_lock = asyncio.Lock()
        self._exit_stack: contextlib.AsyncExitStack | None = None
        self._client: Any | None = None

    async def _ensure_client(self) -> Any:
        if self._client is not None:
            return self._client
        async with self._client_lock:
            if self._client is not None:
                return self._client
            stack = contextlib.AsyncExitStack()
            try:
                client = await stack.enter_async_context(
                    self.session.client(
                        "s3",
                        region_name=self.region,
                        endpoint_url=self.endpoint_url,
                        config=self._boto_config,
                    )
                )
            except BaseException:
                await stack.aclose()
                raise
            self._exit_stack = stack
            self._client = client
            return client

    async def startup(self) -> None:
        """Open the long-lived Amazon S3 client and connection pool."""
        await self._ensure_client()

    async def aclose(self) -> None:
        """Close the long-lived Amazon S3 client and connection pool."""
        async with self._client_lock:
            stack = self._exit_stack
            self._exit_stack = None
            self._client = None
        if stack is not None:
            await stack.aclose()

    async def generate_presigned_upload_url(
        self,
        s3_key: str,
        content_type: str,
        max_size_bytes: int = 2097152,
        expires_in: int = 900,
    ) -> dict[str, Any]:
        client = await self._ensure_client()
        try:
            presigned = await client.generate_presigned_post(
                Bucket=self.bucket_name,
                Key=s3_key,
                Fields={"Content-Type": content_type},
                Conditions=[
                    {"Content-Type": content_type},
                    ["content-length-range", 1, max_size_bytes],
                ],
                ExpiresIn=expires_in,
            )
        except ClientError as e:
            logger.error("S3 generate_presigned_post failed for %s: %s", s3_key, e)
            raise BadGatewayException("Storage service error") from e

        return {
            "uploadUrl": presigned["url"],
            "s3Key": s3_key,
            "fields": presigned["fields"],
            "expiresIn": expires_in,
            "maxSizeBytes": max_size_bytes,
        }

    async def generate_presigned_download_url(
        self,
        s3_key: str,
        expires_in: int = 3600,
        *,
        download_filename: str | None = None,
    ) -> str:
        client = await self._ensure_client()
        params: dict[str, Any] = {"Bucket": self.bucket_name, "Key": s3_key}
        if download_filename:
            safe = _sanitize_download_filename(download_filename)
            params["ResponseContentDisposition"] = f'attachment; filename="{safe}"'
        try:
            url: str = await client.generate_presigned_url(
                "get_object",
                Params=params,
                ExpiresIn=expires_in,
            )
            return url
        except ClientError as e:
            logger.error("S3 generate_presigned_download_url failed for %s: %s", s3_key, e)
            raise BadGatewayException("Storage service error") from e

    async def object_exists(self, s3_key: str) -> bool:
        return (await self.head_object(s3_key)) is not None

    async def head_object(self, s3_key: str) -> dict[str, Any] | None:
        client = await self._ensure_client()
        try:
            response = await client.head_object(Bucket=self.bucket_name, Key=s3_key)
            return {
                "content_length": int(response.get("ContentLength", 0)),
                "content_type": str(response.get("ContentType") or ""),
            }
        except ClientError as e:
            error_code = str(e.response.get("Error", {}).get("Code", ""))
            if error_code in ("404", "NoSuchKey", "NotFound"):
                return None
            logger.error("S3 head_object failed for %s: %s", s3_key, e)
            raise BadGatewayException("Storage service error") from e

    async def upload_bytes(
        self,
        s3_key: str,
        data: bytes,
        content_type: str = "application/octet-stream",
    ) -> str:
        client = await self._ensure_client()
        try:
            await client.put_object(
                Bucket=self.bucket_name,
                Key=s3_key,
                Body=data,
                ContentType=content_type,
            )
        except ClientError as e:
            logger.error("S3 put_object failed for %s: %s", s3_key, e)
            raise BadGatewayException("Storage service error") from e
        return self.build_cdn_url(s3_key)

    async def download_bytes(self, s3_key: str) -> bytes | None:
        client = await self._ensure_client()
        try:
            response = await client.get_object(Bucket=self.bucket_name, Key=s3_key)
            body = response["Body"]
            return bytes(await body.read())
        except ClientError as e:
            error_code = str(e.response.get("Error", {}).get("Code", ""))
            if error_code in ("404", "NoSuchKey", "NotFound"):
                return None
            logger.error("S3 get_object failed for %s: %s", s3_key, e)
            raise BadGatewayException("Storage service error") from e

    async def delete_object(self, s3_key: str) -> None:
        if not s3_key or not s3_key.strip("/"):
            raise ValueError("S3 key must be non-empty")
        client = await self._ensure_client()
        try:
            await client.delete_object(Bucket=self.bucket_name, Key=s3_key)
        except ClientError as e:
            logger.error("S3 delete_object failed for %s: %s", s3_key, e)
            raise BadGatewayException("Storage service error") from e

    async def delete_prefix(
        self,
        prefix: str,
        *,
        raise_on_partial_error: bool = False,
    ) -> int:
        if not prefix or not prefix.strip("/"):
            raise ValueError("S3 delete prefix must be non-empty")
        deleted_count = 0
        continuation_token: str | None = None
        client = await self._ensure_client()
        try:
            while True:
                list_kwargs: dict[str, Any] = {
                    "Bucket": self.bucket_name,
                    "Prefix": prefix,
                }
                if continuation_token:
                    list_kwargs["ContinuationToken"] = continuation_token
                response = await client.list_objects_v2(**list_kwargs)
                contents = response.get("Contents", [])
                if contents:
                    objects_to_delete = [{"Key": obj["Key"]} for obj in contents]
                    delete_resp = await client.delete_objects(
                        Bucket=self.bucket_name,
                        Delete={"Objects": objects_to_delete, "Quiet": True},
                    )
                    errors = (delete_resp or {}).get("Errors", [])
                    if errors:
                        logger.warning(
                            "S3 delete_objects reported %d error(s) under prefix %s: %s",
                            len(errors),
                            prefix,
                            errors,
                        )
                        if raise_on_partial_error:
                            raise BadGatewayException("Storage service error")
                    deleted_count += max(0, len(objects_to_delete) - len(errors))
                continuation_token = response.get("NextContinuationToken")
                if not response.get("IsTruncated") or not continuation_token:
                    break
        except ClientError as e:
            logger.error("S3 delete_prefix failed for %s: %s", prefix, e)
            raise BadGatewayException("Storage service error") from e
        return deleted_count


_s3_instance: S3Client | None = None


def _has_live_s3_config(bucket_name: str) -> bool:
    """Return True when S3 bucket name is a non-placeholder live bucket."""
    return (
        bool(bucket_name)
        and not bucket_name.endswith("-local-media")
        and not bucket_name.startswith("dummy")
    )


def get_s3_client() -> S3Client:
    """Retrieve singleton S3Client instance (returns MockS3Client for local/test)."""
    global _s3_instance
    if _s3_instance is None:
        settings = get_settings()
        has_live = _has_live_s3_config(settings.s3.bucket_name)
        if not settings.app.is_local or (settings.env != "test" and has_live):
            _s3_instance = AwsS3Client(
                bucket_name=settings.s3.bucket_name,
                region=settings.aws_region,
                aws_access_key_id=settings.aws_access_key_id,
                aws_secret_access_key=settings.aws_secret_access_key,
                aws_session_token=os.getenv("AWS_SESSION_TOKEN"),
                endpoint_url=settings.aws_endpoint_url,
            )
        else:
            _s3_instance = MockS3Client()
    return _s3_instance


def set_s3_client(client: S3Client) -> None:
    """Explicitly override S3 client for test dependency injection."""
    global _s3_instance
    _s3_instance = client


async def init_s3_client() -> None:
    """Warm up the S3 client connection pool during FastAPI lifespan startup."""
    client = get_s3_client()
    if isinstance(client, AwsS3Client):
        await client.startup()


async def close_s3_client() -> None:
    """Dispose of the S3 client connection pool during FastAPI lifespan shutdown."""
    global _s3_instance
    client = _s3_instance
    _s3_instance = None
    if isinstance(client, AwsS3Client):
        await client.aclose()
