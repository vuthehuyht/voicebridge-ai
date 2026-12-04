"""AppSync Integration: AWS AppSync Events WebSocket Realtime Fan-out.

Wraps AWS AppSync Events HTTP publish calls to fan out subtitle tokens, final
sentences, and room control events to up to 1,000 concurrent listeners per room.
"""

from __future__ import annotations

import json
import logging
from abc import ABC, abstractmethod
from typing import Any
from urllib.parse import urlsplit

import httpx

from app.core.config import get_settings

logger = logging.getLogger(__name__)

DEFAULT_APPSYNC_TIMEOUT_SECONDS = 5.0


def build_appsync_channel(room_id: str, target_lang: str) -> str:
    """Map room + target language to an AppSync Events publish channel.

    AWS AppSync Events forbids wildcard `*` in publish channels (wildcards are
    subscribe-only), so room-wide broadcasts target a dedicated control channel.
    """
    if target_lang == "*":
        return f"/rooms/{room_id}/control"
    return f"/rooms/{room_id}/lang/{target_lang}"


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
    ) -> bool:
        event = {
            "roomId": room_id,
            "targetLang": target_lang,
            "eventType": event_type,
            "payload": payload,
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
    """Live AWS AppSync Events HTTP publisher backed by a pooled httpx.AsyncClient."""

    def __init__(
        self,
        *,
        endpoint_url: str,
        api_key: str,
        timeout_seconds: float = DEFAULT_APPSYNC_TIMEOUT_SECONDS,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        cleaned_key = api_key.strip()
        if not cleaned_key:
            raise ValueError("AppSync api_key must be non-empty")
        self._publish_url = normalize_publish_url(endpoint_url)
        self._api_key = cleaned_key
        self._owns_client = http_client is None
        self._client = http_client or httpx.AsyncClient(timeout=timeout_seconds)

    async def publish_subtitle_event(
        self,
        room_id: str,
        target_lang: str,
        event_type: str,
        payload: dict[str, Any],
    ) -> bool:
        channel = build_appsync_channel(room_id, target_lang)
        event_json = json.dumps(
            {
                "roomId": room_id,
                "targetLang": target_lang,
                "eventType": event_type,
                "payload": payload,
            },
            ensure_ascii=False,
        )
        try:
            response = await self._client.post(
                self._publish_url,
                headers={
                    "Content-Type": "application/json",
                    "x-api-key": self._api_key,
                },
                json={"channel": channel, "events": [event_json]},
            )
        except httpx.HTTPError as exc:
            logger.warning(
                "AppSync Events publish error: room=%s channel=%s type=%s err=%s",
                room_id,
                channel,
                event_type,
                exc.__class__.__name__,
            )
            return False

        if response.status_code < 200 or response.status_code >= 300:
            logger.warning(
                "AppSync Events publish failed: room=%s channel=%s type=%s status=%s",
                room_id,
                channel,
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
                "AppSync Events publish unexpected response: room=%s channel=%s type=%s",
                room_id,
                channel,
                event_type,
            )
            return False

        if body.get("failed"):
            logger.warning(
                "AppSync Events publish partial failure: room=%s channel=%s type=%s failed=%d",
                room_id,
                channel,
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
            api_key = (settings.appsync.api_key or "").strip()
            if endpoint_url and api_key:
                try:
                    _appsync_instance = AwsAppSyncEventsClient(
                        endpoint_url=endpoint_url,
                        api_key=api_key,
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
                    "AppSync endpoint/api_key not configured in env=%s; using NoOpAppSyncClient",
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
