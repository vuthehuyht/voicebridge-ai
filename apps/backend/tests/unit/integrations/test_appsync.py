"""Unit tests for AWS AppSync Events Subtitle Fan-out Integration (app.integrations.appsync)."""

from __future__ import annotations

import inspect
import json
import logging
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from botocore.credentials import Credentials

import app.integrations.appsync as appsync_mod
from app.integrations.appsync import (
    AppSyncClient,
    AwsAppSyncEventsClient,
    MockAppSyncClient,
    NoOpAppSyncClient,
    build_appsync_channel,
    close_appsync_client,
    get_appsync_client,
    normalize_publish_url,
    set_appsync_client,
)


async def test_appsync_subtitle_event_fanout() -> None:
    set_appsync_client(None)
    try:
        appsync = get_appsync_client()
        room_id = "test-fanout-room-99"

        payload = {
            "sequence": 1,
            "isFinal": True,
            "translatedText": "Xin chào thế giới",
            "audioUrl": "https://cdn.example.com/tts/test.mp3",
        }

        success = await appsync.publish_subtitle_event(
            room_id=room_id,
            target_lang="vi",
            event_type="SUBTITLE_FINAL",
            payload=payload,
        )
        assert success is True
    finally:
        set_appsync_client(None)


def test_appsyncclient_is_abstract_and_implemented_by_every_client() -> None:
    # The ABC contract makes a missing method fail at instantiation instead of mid-request.
    with pytest.raises(TypeError):
        AppSyncClient()  # type: ignore[abstract]
    for impl in (MockAppSyncClient, NoOpAppSyncClient, AwsAppSyncEventsClient):
        assert issubclass(impl, AppSyncClient)
        assert not inspect.isabstract(impl)


def test_build_appsync_channel_and_normalize_publish_url() -> None:
    assert build_appsync_channel("rm_1", "vi-VN") == "/rooms/rm_1/lang/vi-VN"
    assert build_appsync_channel("rm_1", "*") == "/rooms/rm_1/control"
    assert build_appsync_channel("rm_1", "vi-VN", channel_secret="sec123") == (
        "/rooms/rm_1/sec123/lang/vi-VN"
    )
    assert build_appsync_channel("rm_1", "*", channel_secret="sec123") == (
        "/rooms/rm_1/sec123/control"
    )
    assert normalize_publish_url("https://abc.appsync-api.ap-southeast-1.amazonaws.com") == (
        "https://abc.appsync-api.ap-southeast-1.amazonaws.com/event"
    )
    assert normalize_publish_url("https://abc.example.com/event/") == (
        "https://abc.example.com/event"
    )
    for bad_url in ("wss://events.example.com", "   ", "/event"):
        with pytest.raises(ValueError, match="http\\(s\\)"):
            normalize_publish_url(bad_url)


async def test_get_or_create_room_channel_secret_is_idempotent() -> None:
    import fakeredis.aioredis

    from app.integrations.appsync import get_or_create_room_channel_secret

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    first = await get_or_create_room_channel_secret(redis, "rm_sec")
    second = await get_or_create_room_channel_secret(redis, "rm_sec")
    assert len(first) >= 16
    assert first == second
    assert await redis.hget("room:{rm_sec}:meta", "channel_secret") == first
    assert (await redis.ttl("room:{rm_sec}:meta")) > 0
    await redis.aclose()


async def test_noop_appsync_client_is_stateless_and_returns_true() -> None:
    client = NoOpAppSyncClient()
    assert not hasattr(client, "published_events")
    ok = await client.publish_subtitle_event(
        room_id="rm_noop",
        target_lang="en-US",
        event_type="SUBTITLE_SEGMENT",
        payload={"translatedText": "Hello"},
    )
    assert ok is True


async def test_get_appsync_client_selects_mock_noop_or_live_by_env_and_config(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    try:
        # Offline guardrail: test env always uses MockAppSyncClient even if live endpoint is set.
        for ep, key in ((None, None), ("https://events.example.com", "da2-secret")):
            set_appsync_client(None)
            monkeypatch.setattr(
                appsync_mod,
                "get_settings",
                lambda u=ep, k=key: SimpleNamespace(
                    env="test",
                    aws_region="ap-southeast-1",
                    appsync=SimpleNamespace(endpoint_url=u, api_key=k),
                ),
            )
            assert isinstance(get_appsync_client(), MockAppSyncClient)

        for env_name, ep in (
            ("local", None),
            ("production", None),
            ("production", "   "),
        ):
            set_appsync_client(None)
            monkeypatch.setattr(
                appsync_mod,
                "get_settings",
                lambda e=env_name, u=ep: SimpleNamespace(
                    env=e,
                    aws_region="ap-southeast-1",
                    appsync=SimpleNamespace(endpoint_url=u, api_key=None),
                ),
            )
            assert isinstance(get_appsync_client(), NoOpAppSyncClient)

        set_appsync_client(None)
        monkeypatch.setattr(
            appsync_mod,
            "get_settings",
            lambda: SimpleNamespace(
                env="production",
                aws_region="ap-southeast-1",
                appsync=SimpleNamespace(
                    endpoint_url="wss://events.example.com",
                    api_key="da2-secret-never-logged",
                ),
            ),
        )
        with caplog.at_level(logging.WARNING):
            assert isinstance(get_appsync_client(), NoOpAppSyncClient)
        assert "Invalid AppSync config" in caplog.text
        assert "da2-secret-never-logged" not in caplog.text

        set_appsync_client(None)
        monkeypatch.setattr(
            appsync_mod,
            "get_settings",
            lambda: SimpleNamespace(
                env="production",
                aws_region="ap-southeast-1",
                appsync=SimpleNamespace(
                    endpoint_url="https://events.example.com",
                    api_key=None,
                ),
            ),
        )
        live = get_appsync_client()
        assert isinstance(live, AwsAppSyncEventsClient)
        await close_appsync_client()
    finally:
        set_appsync_client(None)


def _static_creds() -> Credentials:
    return Credentials(
        "AKIAIOSFODNN7EXAMPLE",
        "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY",
        "tok-123",
    )


async def test_aws_appsync_events_client_publishes_sigv4_signed_http_request() -> None:
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200, json={"successful": [{"index": 0}], "failed": []})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        client = AwsAppSyncEventsClient(
            endpoint_url="https://events.example.com/",
            region="ap-southeast-1",
            http_client=http_client,
            credentials_provider=_static_creds,
        )
        ok_lang = await client.publish_subtitle_event(
            room_id="rm_42",
            target_lang="vi-VN",
            event_type="SUBTITLE_SEGMENT",
            payload={"translatedText": "Xin chào"},
            channel_secret="sec42",
        )
        ok_ctrl = await client.publish_subtitle_event(
            room_id="rm_42",
            target_lang="*",
            event_type="ROOM_ENDED",
            payload={"status": "ENDED"},
            channel_secret="sec42",
        )

    assert ok_lang is True
    assert ok_ctrl is True
    assert len(captured) == 2

    req0 = captured[0]
    assert str(req0.url) == "https://events.example.com/event"
    assert "x-api-key" not in req0.headers
    auth_header = req0.headers.get("authorization", "")
    assert auth_header.startswith("AWS4-HMAC-SHA256 ")
    assert "ap-southeast-1/appsync/aws4_request" in auth_header
    assert "x-amz-date" in req0.headers
    assert req0.headers.get("x-amz-security-token") == "tok-123"
    body0 = json.loads(req0.content)
    assert body0["channel"] == "/rooms/rm_42/sec42/lang/vi-VN"
    assert len(body0["events"]) == 1
    assert json.loads(body0["events"][0]) == {
        "roomId": "rm_42",
        "targetLang": "vi-VN",
        "eventType": "SUBTITLE_SEGMENT",
        "payload": {"translatedText": "Xin chào"},
    }

    body1 = json.loads(captured[1].content)
    assert body1["channel"] == "/rooms/rm_42/sec42/control"


async def test_aws_appsync_events_client_returns_false_when_credentials_missing(
    caplog: pytest.LogCaptureFixture,
) -> None:
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _req: httpx.Response(200))
    ) as http_client:
        client = AwsAppSyncEventsClient(
            endpoint_url="https://events.example.com",
            http_client=http_client,
            credentials_provider=lambda: None,
        )
        with caplog.at_level(logging.WARNING):
            ok = await client.publish_subtitle_event(
                room_id="rm_nocreds",
                target_lang="en-US",
                event_type="SUBTITLE_SEGMENT",
                payload={"translatedText": "Hi"},
                channel_secret="super-secret-chan-token",
            )
    assert ok is False
    assert "SigV4 signing failed" in caplog.text
    assert "super-secret-chan-token" not in caplog.text


async def test_aws_appsync_events_client_handles_partial_http_and_network_failures(
    caplog: pytest.LogCaptureFixture,
) -> None:
    secret_aws_key = "wJalrXUtnFEMI/K7MDENG/bPxRfiCYNEVERLOG"
    secret_chan_token = "super-secret-chan-token"

    async def assert_failure(transport: httpx.AsyncBaseTransport, expected_log: str) -> None:
        async with httpx.AsyncClient(transport=transport) as http_client:
            client = AwsAppSyncEventsClient(
                endpoint_url="https://events.example.com",
                http_client=http_client,
                credentials_provider=lambda: Credentials("AKIATEST", secret_aws_key, "tok"),
            )
            caplog.clear()
            with caplog.at_level(logging.WARNING):
                ok = await client.publish_subtitle_event(
                    room_id="rm_err",
                    target_lang="en-US",
                    event_type="SUBTITLE_SEGMENT",
                    payload={"translatedText": "Hi"},
                    channel_secret=secret_chan_token,
                )
            assert ok is False
            assert expected_log in caplog.text
            assert secret_aws_key not in caplog.text
            assert secret_chan_token not in caplog.text

    await assert_failure(
        httpx.MockTransport(
            lambda _req: httpx.Response(
                200,
                json={"successful": [], "failed": [{"index": 0, "errorCode": "400"}]},
            )
        ),
        "partial failure",
    )
    await assert_failure(
        httpx.MockTransport(lambda _req: httpx.Response(200, text="<html>proxy</html>")),
        "unexpected response",
    )
    await assert_failure(
        httpx.MockTransport(lambda _req: httpx.Response(500, text="internal error")),
        "status=500",
    )

    def raise_connect(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("dns failure", request=request)

    await assert_failure(httpx.MockTransport(raise_connect), "ConnectError")


async def test_close_appsync_client_closes_owned_client_and_resets_singleton() -> None:
    fake_client = AsyncMock(spec=AppSyncClient)
    set_appsync_client(fake_client)
    try:
        await close_appsync_client()
        fake_client.aclose.assert_awaited_once()
        assert appsync_mod._appsync_instance is None
    finally:
        set_appsync_client(None)


async def test_aws_appsync_events_client_aclose_respects_http_client_ownership() -> None:
    owned = AwsAppSyncEventsClient(
        endpoint_url="https://events.example.com",
        credentials_provider=_static_creds,
    )
    assert owned._client.is_closed is False
    await owned.aclose()
    assert owned._client.is_closed is True

    external = httpx.AsyncClient()
    try:
        borrowed = AwsAppSyncEventsClient(
            endpoint_url="https://events.example.com",
            http_client=external,
            credentials_provider=_static_creds,
        )
        await borrowed.aclose()
        assert external.is_closed is False
    finally:
        await external.aclose()
