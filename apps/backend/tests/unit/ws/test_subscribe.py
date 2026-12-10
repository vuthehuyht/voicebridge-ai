"""Unit tests for subtitle subscribe endpoint helpers (app.ws.v1.subscribe)."""

import asyncio
from typing import Any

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

# Fields every SUBSCRIBED carries (spec 03 §2.6.5); fakeredis rooms have no live status.
_SPEAKER = {"speakerStatus": "ONLINE", "backfillVersion": 0}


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
        await asyncio.sleep(0)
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

    assert ws.sent == [
        {"event": "SUBSCRIBED", "roomId": "rm", "lang": "en", "lastSeq": 0, **_SPEAKER},
        last_final,
    ]
    assert ws.closed == (4409, "Room has ended")
    await redis.aclose()


def _make_record(seq_start: int, text: str = "hello", lang: str = "en") -> object:
    from app.services.transcript_log import TranscriptRecord

    return TranscriptRecord(
        segment_id=f"seg-{seq_start}",
        seq_start=seq_start,
        seq_end=seq_start + 1,
        source_lang="vi",
        source_text=f"src-{seq_start}",
        translations={lang: text},
        ts=1000 + seq_start,
    )


async def test_subscribe_with_after_seq_replays_missed_finals_in_order() -> None:
    import fakeredis.aioredis

    from app.services.transcript_log import TranscriptLog
    from app.ws.subtitle_hub import RoomSubtitleHub
    from app.ws.v1.subscribe import _serve_subtitle_subscriber

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    log = TranscriptLog(redis)
    for seq in (1, 2, 3):
        await log.upsert("rm", _make_record(seq, f"t-{seq}"))  # type: ignore[arg-type]

    hub = RoomSubtitleHub()
    subscriber = hub.subscribe("rm", "en")
    hub.close_room("rm", 4409, "Room has ended")
    ws = _StubSubscriberSocket()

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
            after_seq=1,
        ),
        timeout=3.0,
    )

    assert [m.get("seqStart") for m in ws.sent[:2]] == [2, 3]
    assert all(m.get("replay") is True for m in ws.sent[:2])
    assert ws.sent[2] == {
        "event": "SUBSCRIBED",
        "roomId": "rm",
        "lang": "en",
        "lastSeq": 3,
        "catchUpCount": 2,
        **_SPEAKER,
    }
    await redis.aclose()


async def test_subscribe_catch_up_truncates_at_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    import fakeredis.aioredis

    from app.services.transcript_log import TranscriptLog
    from app.ws.subtitle_hub import RoomSubtitleHub
    from app.ws.v1 import subscribe as sub_mod

    monkeypatch.setattr(sub_mod, "SUBSCRIBE_CATCHUP_LIMIT", 2)
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    log = TranscriptLog(redis)
    for seq in (1, 2, 3):
        await log.upsert("rm", _make_record(seq, f"t-{seq}"))  # type: ignore[arg-type]

    hub = RoomSubtitleHub()
    subscriber = hub.subscribe("rm", "en")
    hub.close_room("rm", 4409, "Room has ended")
    ws = _StubSubscriberSocket()

    await asyncio.wait_for(
        sub_mod._serve_subtitle_subscriber(
            ws,  # type: ignore[arg-type]
            hub,
            subscriber,
            "rm",
            "en",
            {"en"},
            redis_client=redis,
            listener_id=None,
            after_seq=0,
        ),
        timeout=3.0,
    )

    assert [m.get("seqStart") for m in ws.sent[:2]] == [1, 2]
    assert ws.sent[2] == {"event": "CATCHUP_TRUNCATED", "nextAfterSeq": 2}
    assert ws.sent[3] == {
        "event": "SUBSCRIBED",
        "roomId": "rm",
        "lang": "en",
        "lastSeq": 2,
        "catchUpCount": 2,
        **_SPEAKER,
    }
    await redis.aclose()


async def test_subscribe_without_after_seq_skips_catch_up() -> None:
    import fakeredis.aioredis

    from app.services.transcript_log import TranscriptLog
    from app.ws.subtitle_hub import RoomSubtitleHub
    from app.ws.v1.subscribe import _serve_subtitle_subscriber

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    await TranscriptLog(redis).upsert("rm", _make_record(1, "t-1"))  # type: ignore[arg-type]
    hub = RoomSubtitleHub()
    subscriber = hub.subscribe("rm", "en")
    hub.close_room("rm", 4409, "Room has ended")
    ws = _StubSubscriberSocket()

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
            after_seq=None,
        ),
        timeout=3.0,
    )

    assert ws.sent == [
        {"event": "SUBSCRIBED", "roomId": "rm", "lang": "en", "lastSeq": 0, **_SPEAKER}
    ]
    await redis.aclose()


def test_parse_after_seq_ignores_malformed_and_negative_values() -> None:
    from app.ws.v1.subscribe import _parse_after_seq

    assert _parse_after_seq(None) is None
    assert _parse_after_seq("") is None
    assert _parse_after_seq("abc") is None
    assert _parse_after_seq("-5") is None
    assert _parse_after_seq("0") == 0
    assert _parse_after_seq("999999") == 999999


async def test_subscribe_catch_up_failure_still_subscribes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import fakeredis.aioredis
    from redis.exceptions import RedisError

    from app.services.transcript_log import TranscriptLog
    from app.ws.subtitle_hub import RoomSubtitleHub
    from app.ws.v1.subscribe import _serve_subtitle_subscriber

    async def broken_list(*_args: object, **_kwargs: object) -> list[object]:
        raise RedisError("redis down")

    monkeypatch.setattr(TranscriptLog, "list_records", broken_list)
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    hub = RoomSubtitleHub()
    subscriber = hub.subscribe("rm", "en")
    live_seg = {"event": "SUBTITLE_SEGMENT", "isFinal": True, "seqStart": 5, "translatedText": "ok"}
    await hub.publish("rm", "en", live_seg)
    hub.close_room("rm", 4409, "Room has ended")
    ws = _StubSubscriberSocket()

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
            after_seq=1,
        ),
        timeout=3.0,
    )

    assert ws.sent[0] == {
        "event": "SUBSCRIBED",
        "roomId": "rm",
        "lang": "en",
        "lastSeq": 1,
        **_SPEAKER,
    }
    assert "catchUpCount" not in ws.sent[0]
    assert ws.sent[1] == live_seg
    await redis.aclose()


async def test_realtime_final_already_replayed_is_not_sent_twice_and_tts_followup_delivers() -> (
    None
):
    import fakeredis.aioredis

    from app.services.transcript_log import TranscriptLog
    from app.ws.subtitle_hub import RoomSubtitleHub
    from app.ws.v1.subscribe import _serve_subtitle_subscriber

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    await TranscriptLog(redis).upsert("rm", _make_record(3, "three"))  # type: ignore[arg-type]
    hub = RoomSubtitleHub()
    subscriber = hub.subscribe("rm", "en")
    dup_final = {
        "event": "SUBTITLE_SEGMENT",
        "isFinal": True,
        "seqStart": 3,
        "translatedText": "three",
        "ttsAudioUrl": None,
    }
    tts_followup = {
        "event": "SUBTITLE_SEGMENT",
        "isFinal": True,
        "seqStart": 3,
        "translatedText": "three",
        "ttsAudioUrl": "https://cdn.example/3.mp3",
    }
    await hub.publish("rm", "en", dup_final)
    await hub.publish("rm", "en", tts_followup)
    hub.close_room("rm", 4409, "Room has ended")
    ws = _StubSubscriberSocket()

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
            after_seq=0,
        ),
        timeout=3.0,
    )

    finals = [m for m in ws.sent if m.get("event") == "SUBTITLE_SEGMENT"]
    assert len(finals) == 2
    assert finals[0].get("replay") is True
    assert finals[1].get("ttsAudioUrl") == "https://cdn.example/3.mp3"
    await redis.aclose()


async def test_resync_request_replays_from_the_subscriber_cursor() -> None:
    import fakeredis.aioredis

    from app.services.transcript_log import TranscriptLog
    from app.ws.subtitle_hub import RoomSubtitleHub
    from app.ws.v1.subscribe import _serve_subtitle_subscriber

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    log = TranscriptLog(redis)
    await log.upsert("rm", _make_record(3, "three"))  # type: ignore[arg-type]
    hub = RoomSubtitleHub()
    subscriber = hub.subscribe("rm", "en")
    ws = _StubSubscriberSocket()

    async def drive() -> None:
        await asyncio.sleep(0.02)
        await log.upsert("rm", _make_record(4, "four"))  # type: ignore[arg-type]
        await log.upsert("rm", _make_record(5, "five"))  # type: ignore[arg-type]
        hub.request_resync("rm")
        await asyncio.sleep(0.05)
        hub.close_room("rm", 4409, "Room has ended")

    driver = asyncio.create_task(drive())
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
            after_seq=2,
        ),
        timeout=3.0,
    )
    await driver

    replayed_seqs = [m.get("seqStart") for m in ws.sent if m.get("replay") is True]
    assert replayed_seqs == [3, 4, 5]
    await redis.aclose()


async def test_resync_read_failure_closes_with_1012(monkeypatch: pytest.MonkeyPatch) -> None:
    import fakeredis.aioredis
    from redis.exceptions import RedisError

    from app.services.transcript_log import TranscriptLog
    from app.ws.subtitle_hub import RoomSubtitleHub
    from app.ws.v1.subscribe import _serve_subtitle_subscriber

    async def broken_list(*_args: object, **_kwargs: object) -> list[object]:
        raise RedisError("redis down")

    monkeypatch.setattr(TranscriptLog, "list_records", broken_list)
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    hub = RoomSubtitleHub()
    subscriber = hub.subscribe("rm", "en")
    await hub.publish("rm", "en", {"event": "SUBTITLE_SEGMENT", "isFinal": True, "seqStart": 1})
    hub.request_resync("rm")
    ws = _StubSubscriberSocket()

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
            after_seq=None,
        ),
        timeout=3.0,
    )

    assert ws.closed is not None
    assert ws.closed[0] == 1012
    await redis.aclose()


async def test_close_1013_skips_queue_drain() -> None:
    import fakeredis.aioredis

    from app.ws.subtitle_hub import WS_CLOSE_TRY_AGAIN_LATER, RoomSubtitleHub
    from app.ws.v1.subscribe import _serve_subtitle_subscriber

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    hub = RoomSubtitleHub()
    subscriber = hub.subscribe("rm", "en")
    subscriber.request_close(WS_CLOSE_TRY_AGAIN_LATER, "Subscriber too slow")
    ws = _StubSubscriberSocket()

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
        timeout=1.0,
    )

    assert ws.closed == (1013, "Subscriber too slow")
    await redis.aclose()


async def test_subscribed_reports_reconnecting_speaker_and_backfill_version() -> None:
    import fakeredis.aioredis

    from app.ws.backfill_gaps import room_state_key
    from app.ws.backfill_session import room_meta_hash_key
    from app.ws.v1.subscribe import _read_speaker_fields

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    await redis.hset(room_state_key("rm"), "status", "ACTIVE")
    await redis.hset(room_meta_hash_key("rm"), "backfill_version", "3")

    assert await _read_speaker_fields(redis, "rm") == {
        "speakerStatus": "RECONNECTING",
        "backfillVersion": 3,
        "roomStatus": "ACTIVE",
    }
    await redis.aclose()


async def test_subscribed_omits_speaker_fields_when_redis_fails() -> None:
    from unittest.mock import AsyncMock

    from redis.exceptions import RedisError

    from app.ws.v1.subscribe import _read_speaker_fields

    redis: Any = AsyncMock()
    redis.hget = AsyncMock(side_effect=RedisError("down"))
    pipe = AsyncMock()
    pipe.exists = lambda *_: None
    pipe.hget = lambda *_: None
    pipe.execute = AsyncMock(side_effect=RedisError("down"))
    redis.pipeline = lambda **_: pipe

    assert await _read_speaker_fields(redis, "rm") == {}


async def test_subscribe_rejects_new_connections_with_1012_when_draining() -> None:
    from unittest.mock import AsyncMock, MagicMock

    from app.core.lifecycle import get_drain_coordinator, reset_drain_coordinator
    from app.ws.handshake import WS_CLOSE_SERVICE_RESTART
    from app.ws.v1.subscribe import websocket_subtitle_subscribe

    reset_drain_coordinator()
    ws = MagicMock()
    ws.accept = AsyncMock()
    ws.close = AsyncMock()
    try:
        get_drain_coordinator().begin_drain("TASK_DRAINING")
        await websocket_subtitle_subscribe(
            ws,
            "rm_drain",
            redis_client=MagicMock(),
            session_factory=MagicMock(),
        )
        ws.accept.assert_awaited_once()
        ws.close.assert_awaited_once_with(
            code=WS_CLOSE_SERVICE_RESTART, reason="Server shutting down"
        )
    finally:
        reset_drain_coordinator()


async def test_subscribe_toctou_drain_after_admit_rejects_and_unsubscribes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, MagicMock

    from app.core.lifecycle import get_drain_coordinator, reset_drain_coordinator
    from app.ws.handshake import WS_CLOSE_SERVICE_RESTART
    from app.ws.subtitle_hub import RoomSubtitleHub
    from app.ws.v1 import subscribe as sub_mod

    reset_drain_coordinator()
    hub = RoomSubtitleHub()
    ws = MagicMock()
    ws.headers = {}
    ws.accept = AsyncMock()
    ws.close = AsyncMock()

    relay = SimpleNamespace(acquire_room=AsyncMock(), release_room=AsyncMock())
    monkeypatch.setattr(sub_mod, "extract_bearer_token", lambda *_a: "host-tok")
    monkeypatch.setattr(sub_mod, "get_subtitle_hub", lambda: hub)
    monkeypatch.setattr(sub_mod, "get_subtitle_relay", lambda: relay)
    monkeypatch.setattr(
        sub_mod,
        "authenticate_host_or_reject",
        AsyncMock(return_value=SimpleNamespace(id="h1")),
    )
    monkeypatch.setattr(
        sub_mod,
        "load_room_or_reject",
        AsyncMock(
            return_value=SimpleNamespace(
                status="ACTIVE", source_language="vi-VN", target_languages=["en-US"]
            )
        ),
    )

    class _SessionCtx:
        async def __aenter__(self) -> object:
            return object()

        async def __aexit__(self, *_a: object) -> None:
            return None

    async def _admit_and_trigger_drain(**kwargs: object) -> object:
        sub = hub.subscribe(str(kwargs["room_id"]), str(kwargs["lang"]))
        get_drain_coordinator().begin_drain("TASK_DRAINING")
        return sub

    monkeypatch.setattr(sub_mod, "_admit_subscriber_or_reject", _admit_and_trigger_drain)
    try:
        await sub_mod.websocket_subtitle_subscribe(
            ws,
            "rm_toctou",
            redis_client=MagicMock(),
            session_factory=lambda: _SessionCtx(),  # type: ignore[arg-type]
        )
        ws.close.assert_awaited_once_with(
            code=WS_CLOSE_SERVICE_RESTART, reason="Server shutting down"
        )
        relay.acquire_room.assert_not_awaited()
        relay.release_room.assert_not_awaited()
        assert "rm_toctou" not in hub._rooms
    finally:
        reset_drain_coordinator()
