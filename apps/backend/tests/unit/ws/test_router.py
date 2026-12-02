"""Unit tests for WebSocket Router helper functions (app.ws.router)."""

from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any
from unittest import mock

import fakeredis.aioredis
import pytest
from starlette.datastructures import Headers

import app.ws.router as router_module
from app.ws.router import (
    _extract_bearer_token,
    _parse_client_message,
    _prior_duration_seconds,
    _reject_with_close_code,
    _resolve_subscribe_lang,
    get_ws_session_factory,
)


def _fake_websocket(headers: dict[str, str] | None = None) -> mock.Mock:
    websocket = mock.Mock()
    websocket.headers = Headers(headers=headers or {})
    return websocket


def test_extract_bearer_token_prefers_query_token() -> None:
    websocket = _fake_websocket(headers={"authorization": "Bearer header-token"})
    token = _extract_bearer_token(websocket, "  query-token  ")
    assert token == "query-token"


def test_extract_bearer_token_falls_back_to_authorization_header() -> None:
    websocket = _fake_websocket(headers={"authorization": "Bearer header-token"})
    token = _extract_bearer_token(websocket, None)
    assert token == "header-token"


def test_extract_bearer_token_ignores_blank_query_token() -> None:
    websocket = _fake_websocket(headers={"authorization": "Bearer header-token"})
    token = _extract_bearer_token(websocket, "   ")
    assert token == "header-token"


def test_extract_bearer_token_returns_none_when_header_not_bearer_scheme() -> None:
    websocket = _fake_websocket(headers={"authorization": "Basic abc123"})
    token = _extract_bearer_token(websocket, None)
    assert token is None


def test_extract_bearer_token_returns_none_when_no_token_anywhere() -> None:
    websocket = _fake_websocket()
    token = _extract_bearer_token(websocket, None)
    assert token is None


async def test_reject_with_close_code_accepts_then_closes_with_code_and_reason() -> None:
    websocket = mock.AsyncMock()

    await _reject_with_close_code(websocket, 4401, "Unauthorized")

    websocket.accept.assert_awaited_once()
    websocket.close.assert_awaited_once_with(code=4401, reason="Unauthorized")


def test_get_ws_session_factory_returns_core_session_factory() -> None:
    fake_factory = mock.Mock()
    with mock.patch.object(router_module, "get_session_factory", return_value=fake_factory):
        result = get_ws_session_factory()

    assert result is fake_factory


def _room(
    *,
    total_duration_sec: int | None = 0,
    started_at: datetime | None = None,
) -> Any:
    return SimpleNamespace(
        id="room-1",
        total_duration_sec=total_duration_sec,
        started_at=started_at,
    )


async def test_prior_duration_adds_live_segment_from_redis_marker() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    await redis.hset("room:room-1:state", "segmentStartedAt", "1000.0")

    result = await _prior_duration_seconds(redis, _room(total_duration_sec=60), now=1030.9)

    assert result == 90


async def test_prior_duration_falls_back_to_room_started_at_without_marker() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    started = datetime(2026, 1, 1, 0, 0, 0)  # naive values are treated as UTC

    result = await _prior_duration_seconds(
        redis,
        _room(total_duration_sec=None, started_at=started),
        now=datetime(2026, 1, 1, 0, 2, 0, tzinfo=UTC).timestamp(),
    )

    assert result == 120


async def test_prior_duration_ignores_unparseable_marker_and_never_goes_negative() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    await redis.hset("room:room-1:state", "segmentStartedAt", "not-a-number")
    started = datetime(2026, 1, 1, tzinfo=UTC)

    result = await _prior_duration_seconds(
        redis,
        _room(total_duration_sec=15, started_at=started),
        now=started.timestamp() - 5,
    )

    assert result == 15


async def test_prior_duration_without_any_segment_start_returns_stored_total() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)

    assert await _prior_duration_seconds(redis, _room(total_duration_sec=42), now=1e9) == 42


@pytest.mark.parametrize(
    ("preferred", "requested", "expected"),
    [
        (None, None, "en"),
        ("ja", None, "ja"),
        ("ja", "en", "en"),
        ("fr", None, "en"),
        (None, "fr", "en"),
    ],
)
def test_resolve_subscribe_lang_prefers_valid_request_then_token_then_first_target(
    preferred: str | None, requested: str | None, expected: str
) -> None:
    lang, allowed = _resolve_subscribe_lang("vi", ["en", "ja"], preferred, requested)

    assert lang == expected
    assert allowed == {"en", "ja"}


def test_resolve_subscribe_lang_uses_source_language_when_room_has_no_targets() -> None:
    assert _resolve_subscribe_lang("vi", [], None, "en") == ("vi", {"vi"})


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ('{"type": "ping"}', {"type": "ping"}),
        (None, None),
        ("", None),
        ("not json", None),
        ("[1, 2]", None),
    ],
)
def test_parse_client_message_returns_only_json_objects(
    raw: str | None, expected: dict[str, Any] | None
) -> None:
    assert _parse_client_message(raw) == expected
