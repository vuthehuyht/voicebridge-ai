"""Unit tests for subtitle subscribe endpoint helpers (app.ws.v1.subscribe)."""

import asyncio

import pytest

from app.ws.v1.subscribe import _parse_json_object, _resolve_subscribe_lang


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
    ("raw_text", "expected"),
    [
        ('{"event": "CHANGE_LANG", "lang": "en-US"}', {"event": "CHANGE_LANG", "lang": "en-US"}),
        (None, None),
        ("", None),
        ("not json", None),
        ("[1, 2]", None),
        ('"PING"', None),
    ],
)
def test_parse_json_object_only_accepts_json_objects(
    raw_text: str | None, expected: dict[str, str] | None
) -> None:
    assert _parse_json_object(raw_text) == expected


class _StubSubscriberSocket:
    """Records frames and the close code; receive() blocks like an idle client."""

    def __init__(self) -> None:
        self.sent: list[dict[str, object]] = []
        self.closed: tuple[int, str] | None = None
        self._idle = asyncio.Event()

    async def send_json(self, payload: dict[str, object]) -> None:
        self.sent.append(payload)

    async def receive(self) -> dict[str, object]:
        await self._idle.wait()
        return {"type": "websocket.disconnect"}

    async def close(self, code: int = 1000, reason: str = "") -> None:
        self.closed = (code, reason)
        self._idle.set()


async def test_bus_requested_close_flushes_queued_subtitles_first() -> None:
    import fakeredis.aioredis

    from app.ws.subtitle_hub import RoomSubtitleHub
    from app.ws.v1.subscribe import _serve_subtitle_subscriber

    hub = RoomSubtitleHub()
    subscriber = hub.subscribe("rm", "en")
    last_final = {"event": "SUBTITLE_SEGMENT", "isFinal": True, "translatedText": "bye"}
    await hub.publish("rm", "en", last_final)
    hub.close_room("rm", 4409, "Room has ended")
    ws = _StubSubscriberSocket()
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)

    await asyncio.wait_for(
        _serve_subtitle_subscriber(
            ws,  # type: ignore[arg-type]
            hub,
            subscriber,
            "rm",
            "en",
            {"en"},
            redis_client=redis,
            listener_id=None,
        ),
        timeout=3.0,
    )

    assert ws.sent == [{"event": "SUBSCRIBED", "roomId": "rm", "lang": "en"}, last_final]
    assert ws.closed == (4409, "Room has ended")
    await redis.aclose()


async def test_bus_requested_close_waits_for_the_resync_delay() -> None:
    import fakeredis.aioredis

    from app.ws.subtitle_hub import RoomSubtitleHub
    from app.ws.v1.subscribe import _serve_subtitle_subscriber

    hub = RoomSubtitleHub()
    subscriber = hub.subscribe("rm", "en")
    hub.close_all(1012, "Subtitle bus reconnected", spread_seconds=0.0)
    subscriber.close_delay_seconds = 0.2
    ws = _StubSubscriberSocket()
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    loop = asyncio.get_running_loop()
    started = loop.time()

    await asyncio.wait_for(
        _serve_subtitle_subscriber(
            ws,  # type: ignore[arg-type]
            hub,
            subscriber,
            "rm",
            "en",
            {"en"},
            redis_client=redis,
            listener_id=None,
        ),
        timeout=3.0,
    )

    assert loop.time() - started >= 0.2
    assert ws.closed == (1012, "Subtitle bus reconnected")
    await redis.aclose()
