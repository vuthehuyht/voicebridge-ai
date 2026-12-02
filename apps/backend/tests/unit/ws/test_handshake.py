"""Unit tests for shared WebSocket handshake steps (app.ws.handshake)."""

from unittest import mock

from starlette.datastructures import Headers

import app.ws.handshake as handshake_module
from app.ws.handshake import extract_bearer_token, get_ws_session_factory, reject_with_close_code


def _fake_websocket(headers: dict[str, str] | None = None) -> mock.Mock:
    websocket = mock.Mock()
    websocket.headers = Headers(headers=headers or {})
    return websocket


def test_extract_bearer_token_prefers_query_token() -> None:
    websocket = _fake_websocket(headers={"authorization": "Bearer header-token"})
    token = extract_bearer_token(websocket, "  query-token  ")
    assert token == "query-token"


def test_extract_bearer_token_falls_back_to_authorization_header() -> None:
    websocket = _fake_websocket(headers={"authorization": "Bearer header-token"})
    token = extract_bearer_token(websocket, None)
    assert token == "header-token"


def test_extract_bearer_token_ignores_blank_query_token() -> None:
    websocket = _fake_websocket(headers={"authorization": "Bearer header-token"})
    token = extract_bearer_token(websocket, "   ")
    assert token == "header-token"


def test_extract_bearer_token_returns_none_when_header_not_bearer_scheme() -> None:
    websocket = _fake_websocket(headers={"authorization": "Basic abc123"})
    token = extract_bearer_token(websocket, None)
    assert token is None


def test_extract_bearer_token_returns_none_when_no_token_anywhere() -> None:
    websocket = _fake_websocket()
    token = extract_bearer_token(websocket, None)
    assert token is None


async def test_reject_with_close_code_accepts_then_closes_with_code_and_reason() -> None:
    websocket = mock.AsyncMock()

    await reject_with_close_code(websocket, 4401, "Unauthorized")

    websocket.accept.assert_awaited_once()
    websocket.close.assert_awaited_once_with(code=4401, reason="Unauthorized")


def test_get_ws_session_factory_returns_core_session_factory() -> None:
    fake_factory = mock.Mock()
    with mock.patch.object(handshake_module, "get_session_factory", return_value=fake_factory):
        result = get_ws_session_factory()

    assert result is fake_factory
