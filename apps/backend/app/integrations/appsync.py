"""AppSync Integration: AWS AppSync Events WebSocket Realtime Fan-out.

Wraps AWS AppSync Events HTTP publish calls to fan out subtitle tokens, final
sentences, and room control events to up to 1,000 concurrent listeners per room.
"""

from __future__ import annotations

import asyncio
import json
import logging
import secrets
from abc import ABC, abstractmethod
from collections.abc import Callable
from typing import Any
from urllib.parse import urlsplit

import botocore.session
import httpx
import redis.asyncio as aioredis
from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest

from app.core.config import get_settings

logger = logging.getLogger(__name__)

DEFAULT_APPSYNC_TIMEOUT_SECONDS = 5.0
DEFAULT_CHANNEL_SECRET_TTL_SECONDS = 43_200


async def get_or_create_room_channel_secret(
    redis_client: aioredis.Redis,
    room_id: str,
    *,
    ttl_seconds: int = DEFAULT_CHANNEL_SECRET_TTL_SECONDS,
) -> str:
    """Return the room's 128-bit AppSync channel secret, creating it atomically if absent."""
    meta_key = f"room:{{{room_id}}}:meta"
    candidate = secrets.token_urlsafe(16)
    await redis_client.hsetnx(meta_key, "channel_secret", candidate)
    await redis_client.expire(meta_key, ttl_seconds)
    stored = await redis_client.hget(meta_key, "channel_secret")
    if isinstance(stored, bytes):
        return stored.decode("utf-8")
    return str(stored) if stored else candidate


def build_appsync_channel(room_id: str, target_lang: str, *, channel_secret: str = "") -> str:
    """Map room + optional secret + target language to an AppSync Events publish channel.

    AWS AppSync Events forbids wildcard `*` in publish channels (wildcards are
    subscribe-only), so room-wide broadcasts target a dedicated control channel.
    """
    prefix = f"/rooms/{room_id}/{channel_secret}" if channel_secret else f"/rooms/{room_id}"
    if target_lang == "*":
        return f"{prefix}/control"
    return f"{prefix}/lang/{target_lang}"


def normalize_publish_url(endpoint_url: str) -> str:
    """Normalize an AppSync Events HTTP base or publish URL to end with `/event`."""
    cleaned = endpoint_url.strip().rstrip("/")
    parsed = urlsplit(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("AppSync publish endpoint_url must be a valid http(s) URL")
    if cleaned.endswith("/event"):
        return cleaned
    return f"{cleaned}/event"


class AppSyncClient(ABC):
    """Interface for AppSync Events publisher."""

    @abstractmethod
    async def publish_subtitle_event(
        self,
        room_id: str,
        target_lang: str,
        event_type: str,
        payload: dict[str, Any],
        *,
        channel_secret: str = "",
    ) -> bool: ...

    async def aclose(self) -> None:
        """Release any underlying transport resources."""
        return None


class NoOpAppSyncClient(AppSyncClient):
    """Stateless no-op publisher used outside `test` when AppSync is unconfigured."""

    async def publish_subtitle_event(
        self,
        room_id: str,
        target_lang: str,
        event_type: str,
        payload: dict[str, Any],  # noqa: ARG002
        *,
        channel_secret: str = "",  # noqa: ARG002
    ) -> bool:
        logger.debug(
            "AppSync no-op publish: room=%s lang=%s type=%s",
            room_id,
            target_lang,
            event_type,
        )
        return True


class MockAppSyncClient(AppSyncClient):
    """In-memory offline mock for pytest suites."""

    def __init__(self) -> None:
        self.published_events: list[dict[str, Any]] = []

    async def publish_subtitle_event(
        self,
        room_id: str,
        target_lang: str,
        event_type: str,
        payload: dict[str, Any],
        *,
        channel_secret: str = "",
    ) -> bool:
        event = {
            "roomId": room_id,
            "targetLang": target_lang,
            "eventType": event_type,
            "payload": payload,
            "channel": build_appsync_channel(
                room_id, target_lang, channel_secret=channel_secret
            ),
        }
        self.published_events.append(event)
        logger.info(
            "Mock AppSync published event: room=%s lang=%s type=%s",
            room_id,
            target_lang,
            event_type,
        )
        return True


class AwsAppSyncEventsClient(AppSyncClient):
    """Live AWS AppSync Events HTTP publisher signed with IAM SigV4."""

    def __init__(
        self,
        *,
        endpoint_url: str,
        region: str = "ap-southeast-1",
        timeout_seconds: float = DEFAULT_APPSYNC_TIMEOUT_SECONDS,
        http_client: httpx.AsyncClient | None = None,
        credentials_provider: Callable[[], Any] | None = None,
    ) -> None:
        cleaned_region = region.strip()
        if not cleaned_region:
            raise ValueError("AppSync region must be non-empty")
        self._publish_url = normalize_publish_url(endpoint_url)
        self._region = cleaned_region
        self._owns_client = http_client is None
        self._client = http_client or httpx.AsyncClient(timeout=timeout_seconds)
        self._botocore_session = (
            botocore.session.get_session() if credentials_provider is None else None
        )
        self._credentials_provider = credentials_provider

    def _resolve_frozen_credentials(self) -> Any:
        if self._credentials_provider is not None:
            creds = self._credentials_provider()
        else:
            assert self._botocore_session is not None
            creds = self._botocore_session.get_credentials()
        if creds is None:
            raise RuntimeError("AWS credentials unavailable for AppSync SigV4 signing")
        frozen = (
            creds.get_frozen_credentials()
            if hasattr(creds, "get_frozen_credentials")
            else creds
        )
        if not getattr(frozen, "access_key", None) or not getattr(frozen, "secret_key", None):
            raise RuntimeError("AWS credentials missing access/secret key for AppSync SigV4")
        return frozen

    def _sign_headers(self, body_bytes: bytes) -> dict[str, str]:
        frozen = self._resolve_frozen_credentials()
        request = AWSRequest(
            method="POST",
            url=self._publish_url,
            data=body_bytes,
            headers={"Content-Type": "application/json"},
        )
        SigV4Auth(frozen, "appsync", self._region).add_auth(request)
        return {str(k): str(v) for k, v in request.headers.items()}

    async def publish_subtitle_event(
        self,
        room_id: str,
        target_lang: str,
        event_type: str,
        payload: dict[str, Any],
        *,
        channel_secret: str = "",
    ) -> bool:
        channel = build_appsync_channel(room_id, target_lang, channel_secret=channel_secret)
        event_json = json.dumps(
            {
                "roomId": room_id,
                "targetLang": target_lang,
                "eventType": event_type,
                "payload": payload,
            },
            ensure_ascii=False,
        )
        body_bytes = json.dumps(
            {"channel": channel, "events": [event_json]},
            ensure_ascii=False,
        ).encode("utf-8")
        try:
            headers = await asyncio.to_thread(self._sign_headers, body_bytes)
        except RuntimeError as exc:
            logger.warning(
                "AppSync Events SigV4 signing failed: room=%s target_lang=%s type=%s err=%s",
                room_id,
                target_lang,
                event_type,
                exc,
            )
            return False

        try:
            response = await self._client.post(
                self._publish_url,
                headers=headers,
                content=body_bytes,
            )
        except httpx.HTTPError as exc:
            logger.warning(
                "AppSync Events publish error: room=%s target_lang=%s type=%s err=%s",
                room_id,
                target_lang,
                event_type,
                exc.__class__.__name__,
            )
            return False

        if response.status_code < 200 or response.status_code >= 300:
            logger.warning(
                "AppSync Events publish failed: room=%s target_lang=%s type=%s status=%s",
                room_id,
                target_lang,
                event_type,
                response.status_code,
            )
            return False

        try:
            body = response.json()
        except ValueError:
            body = None

        if not isinstance(body, dict):
            logger.warning(
                "AppSync Events publish unexpected response: room=%s target_lang=%s type=%s",
                room_id,
                target_lang,
                event_type,
            )
            return False

        if body.get("failed"):
            logger.warning(
                "AppSync Events publish partial failure: room=%s target_lang=%s type=%s failed=%d",
                room_id,
                target_lang,
                event_type,
                len(body["failed"]),
            )
            return False

        return True

    async def aclose(self) -> None:
        """Close the owned httpx.AsyncClient pool."""
        if self._owns_client:
            await self._client.aclose()


_appsync_instance: AppSyncClient | None = None


def get_appsync_client() -> AppSyncClient:
    """Retrieve singleton AppSyncClient (Mock in test, live when configured, else NoOp)."""
    global _appsync_instance
    if _appsync_instance is None:
        settings = get_settings()
        if settings.env == "test":
            _appsync_instance = MockAppSyncClient()
        else:
            endpoint_url = (settings.appsync.endpoint_url or "").strip()
            if endpoint_url:
                try:
                    _appsync_instance = AwsAppSyncEventsClient(
                        endpoint_url=endpoint_url,
                        region=settings.aws_region,
                    )
                except ValueError as exc:
                    logger.warning(
                        "Invalid AppSync config in env=%s (%s); using NoOpAppSyncClient",
                        settings.env,
                        exc,
                    )
                    _appsync_instance = NoOpAppSyncClient()
            else:
                logger.info(
                    "AppSync endpoint_url not configured in env=%s; using NoOpAppSyncClient",
                    settings.env,
                )
                _appsync_instance = NoOpAppSyncClient()
    return _appsync_instance


def set_appsync_client(client: AppSyncClient | None) -> None:
    """Explicitly override or reset AppSync client for test dependency injection."""
    global _appsync_instance
    _appsync_instance = client


async def close_appsync_client() -> None:
    """Close pooled AppSync HTTP client during FastAPI shutdown."""
    global _appsync_instance
    client = _appsync_instance
    _appsync_instance = None
    if client is not None:
        await client.aclose()
