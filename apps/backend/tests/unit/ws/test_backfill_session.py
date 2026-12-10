"""Unit tests for BackfillSession (app.ws.backfill_session, spec 03 §2.6.4)."""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator
from typing import Any

import fakeredis.aioredis
from fastapi import WebSocket

from app.integrations.transcribe import (
    TranscribeClient,
    TranscribeStreamSession,
    TranscriptSegmentEvent,
)
from app.integrations.translate import TranslateClient
from app.schemas.ws_protocol import (
    CODEC_PCM_16KHZ,
    FLAG_BACKFILL,
    FLAG_VAD_SPEECH,
    BinaryAudioFrame,
)
from app.services.transcript_log import TranscriptLog
from app.ws.backfill_gaps import room_state_key
from app.ws.backfill_session import BackfillSession, room_meta_hash_key
from app.ws.session_clock import SessionClock
from app.ws.subtitle_bus import LocalSubtitlePublisher
from app.ws.subtitle_hub import RoomSubtitleHub


class _FakeWs:
    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    async def send_json(self, payload: dict[str, Any]) -> None:
        self.sent.append(payload)


class _FakeSttStream(TranscribeStreamSession):
    def __init__(self, segments: list[TranscriptSegmentEvent]) -> None:
        self.received: list[tuple[int, int]] = []
        self._queue: asyncio.Queue[TranscriptSegmentEvent | None] = asyncio.Queue()
        self._segments = list(segments)
        self.closed = False
        self.flushed = False

    async def send_audio(self, pcm_chunk: bytes, *, seq_id: int, timestamp_ms: int) -> None:
        self.received.append((seq_id, timestamp_ms))
        while self._segments and self._segments[0].seq_end <= seq_id:
            self._queue.put_nowait(self._segments.pop(0))

    async def flush_utterance(self) -> None:
        self.flushed = True
        while self._segments:
            self._queue.put_nowait(self._segments.pop(0))

    async def close(self) -> None:
        if not self.closed:
            self.closed = True
            self._queue.put_nowait(None)

    async def events(self) -> AsyncIterator[TranscriptSegmentEvent]:
        while True:
            item = await self._queue.get()
            if item is None:
                return
            yield item


class _FakeTranscribeClient(TranscribeClient):
    def __init__(self, streams: list[_FakeSttStream]) -> None:
        self._streams = list(streams)
        self.started_count = 0

    async def start_stream(self, *, room_id: str, language_code: str) -> TranscribeStreamSession:
        self.started_count += 1
        return self._streams.pop(0)


class _FakeTranslateClient(TranslateClient):
    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    async def translate_text(
        self,
        *,
        text: str,
        source_lang: str,
        target_lang: str,
        terminology_names: list[str] | None = None,
    ) -> str:
        self.calls.append((text, target_lang))
        return f"[{target_lang}] {text}"


async def _open_gap(session: BackfillSession, from_seq: int) -> None:
    """Emulate the handshake of a reconnect after a 5-minute outage ending at `from_seq - 1`."""
    await session.open_gap(
        last_received_seq=from_seq - 1,
        last_frame_at_ms=int(time.time() * 1000) - 300_000,
    )


def _frame(
    seq_id: int, *, is_speech: bool = True, timestamp_ms: int | None = None
) -> BinaryAudioFrame:
    flags = FLAG_BACKFILL | (FLAG_VAD_SPEECH if is_speech else 0)
    return BinaryAudioFrame(
        seq_id=seq_id,
        timestamp_ms=timestamp_ms if timestamp_ms is not None else 1_000_000 + seq_id * 100,
        codec=CODEC_PCM_16KHZ,
        flags=flags,
        audio_payload=b"\x01\x02" * 100,
    )


async def test_backfill_full_lifecycle_upserts_log_publishes_and_bumps_version() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    hub = RoomSubtitleHub()
    bus_events: list[dict[str, Any]] = []

    class _SpyPublisher(LocalSubtitlePublisher):
        async def publish_room_event(self, room_id: str, payload: dict[str, object]) -> None:
            bus_events.append(dict(payload))
            await super().publish_room_event(room_id, payload)

    stt_stream = _FakeSttStream(
        [
            TranscriptSegmentEvent(
                segment_id="bf-seg-1",
                text="Partial ignored",
                is_final=False,
                language_code="vi-VN",
                seq_start=11,
                seq_end=12,
                timestamp_ms=2000,
            ),
            TranscriptSegmentEvent(
                segment_id="bf-seg-1",
                text="Xin chao",
                is_final=True,
                language_code="vi-VN",
                seq_start=11,
                seq_end=15,
                timestamp_ms=2500,
            ),
        ]
    )
    stt_client = _FakeTranscribeClient([stt_stream])
    mt_client = _FakeTranslateClient()
    ws = _FakeWs()
    clock = SessionClock(None)
    clock.observe_frame(seq_id=11, host_ts_ms=2000, server_received_ms=2000)

    session = BackfillSession(
        room_id="rm-bf-1",
        source_lang="vi-VN",
        target_langs=["en-US", "ja-JP"],
        redis_client=redis,
        transcribe_client=stt_client,
        translate_client=mt_client,
        subtitle_publisher=_SpyPublisher(hub),
        clock=clock,
        send_json=lambda _w, p: ws.sent.append(p) or asyncio.sleep(0),  # type: ignore[arg-type, return-value]
        ack_interval_seconds=0.05,
        drain_timeout_seconds=1.0,
    )

    await _open_gap(session, 11)
    ok, code, _ = await session.start(
        ws,  # type: ignore[arg-type]
        backfill_id="bf-1",
        from_seq=11,
        to_seq=15,
        frame_count=5,
    )
    assert ok is True and code is None
    assert session.is_active is True

    # Out-of-range frame is rejected
    bad_ok, bad_code, _ = await session.feed_frame(_frame(99))
    assert (bad_ok, bad_code) == (False, "BACKFILL_OUT_OF_RANGE")

    # Concurrent BACKFILL_START is rejected
    dup_ok, dup_code, _ = await session.start(
        ws,  # type: ignore[arg-type]
        backfill_id="bf-2",
        from_seq=16,
        to_seq=20,
        frame_count=5,
    )
    assert (dup_ok, dup_code) == (False, "BACKFILL_ALREADY_ACTIVE")

    for seq in range(11, 16):
        f_ok, _, _ = await session.feed_frame(_frame(seq))
        assert f_ok is True

    await asyncio.sleep(0.08)
    done_ok, _, _ = await session.finish(ws, backfill_id="bf-1")  # type: ignore[arg-type]
    assert done_ok is True
    await session.wait_finished()
    assert session.is_active is False

    # TranscriptLog holds the backfilled record and meta hash has TTL
    records = await TranscriptLog(redis).list_records("rm-bf-1", after_seq=0, limit=10)
    assert len(records) == 1
    assert records[0].segment_id == "bf-seg-1"
    # Backfilled sentences carry the "added later" flag into REST/master.json.
    assert records[0].backfill is True
    assert records[0].translations == {"en-US": "[en-US] Xin chao", "ja-JP": "[ja-JP] Xin chao"}
    assert await redis.ttl(room_meta_hash_key("rm-bf-1")) > 0

    # Host received SUBTITLE_SEGMENT(backfill=True, ttsAudioUrl=None), BACKFILL_ACK & DONE
    segments = [m for m in ws.sent if m.get("event") == "SUBTITLE_SEGMENT"]
    assert len(segments) == 2
    assert all(m["backfill"] is True and m["ttsAudioUrl"] is None for m in segments)
    acks = [m for m in ws.sent if m.get("event") == "BACKFILL_ACK"]
    assert acks and acks[-1]["committedSeq"] == 15
    done_msgs = [m for m in ws.sent if m.get("event") == "BACKFILL_DONE"]
    assert done_msgs[0]["segmentCount"] == 1
    assert done_msgs[0]["backfillVersion"] == 1
    assert await redis.hget(room_meta_hash_key("rm-bf-1"), "backfill_version") == "1"
    assert bus_events == [{"event": "BACKFILL_COMPLETED", "backfillVersion": 1}]
    await redis.aclose()


async def test_backfill_abort_and_resume_from_committed_seq_without_duplicates() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    hub = RoomSubtitleHub()
    s1 = _FakeSttStream(
        [
            TranscriptSegmentEvent(
                segment_id="bf-seg-1",
                text="First",
                is_final=True,
                language_code="vi-VN",
                seq_start=11,
                seq_end=15,
                timestamp_ms=1000,
            )
        ]
    )
    s2 = _FakeSttStream(
        [
            TranscriptSegmentEvent(
                segment_id="bf-seg-2",
                text="Second",
                is_final=True,
                language_code="vi-VN",
                seq_start=16,
                seq_end=20,
                timestamp_ms=2000,
            )
        ]
    )
    ws = _FakeWs()

    async def _send(_w: WebSocket, p: dict[str, object]) -> None:
        ws.sent.append(p)

    session = BackfillSession(
        room_id="rm-bf-resume",
        source_lang="vi-VN",
        target_langs=["en-US"],
        redis_client=redis,
        transcribe_client=_FakeTranscribeClient([s1, s2]),
        translate_client=_FakeTranslateClient(),
        subtitle_publisher=LocalSubtitlePublisher(hub),
        clock=SessionClock(None),
        send_json=_send,
        ack_interval_seconds=0.05,
    )

    await _open_gap(session, 11)
    await session.start(
        ws,  # type: ignore[arg-type]
        backfill_id="bf-a",
        from_seq=11,
        to_seq=20,
        frame_count=10,
    )
    for seq in range(11, 16):
        await session.feed_frame(_frame(seq))
    await asyncio.sleep(0.05)
    # Drop mid-backfill
    await session.abort()
    assert s1.closed is True

    # Resume from committedSeq + 1 = 16
    await session.start(
        ws,  # type: ignore[arg-type]
        backfill_id="bf-b",
        from_seq=16,
        to_seq=20,
        frame_count=5,
    )
    for seq in range(16, 21):
        await session.feed_frame(_frame(seq))
    await session.finish(ws, backfill_id="bf-b")  # type: ignore[arg-type]
    await session.wait_finished()

    records = await TranscriptLog(redis).list_records("rm-bf-resume", after_seq=0, limit=10)
    assert [r.segment_id for r in records] == ["bf-seg-1", "bf-seg-2"]
    await redis.aclose()


async def test_backfill_timestamps_survive_live_clock_forget_through() -> None:
    from datetime import UTC, datetime

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    hub = RoomSubtitleHub()
    started_at = datetime(2026, 12, 9, 10, 0, 0, tzinfo=UTC)
    clock = SessionClock(started_at)
    # Establish skew = 0 using live frame 100
    base_ms = int(started_at.timestamp() * 1000)
    clock.observe_frame(
        seq_id=100, host_ts_ms=base_ms + 50_000, server_received_ms=base_ms + 50_000
    )

    stt_stream = _FakeSttStream(
        [
            TranscriptSegmentEvent(
                segment_id="bf-seg-ts",
                text="Old speech",
                is_final=True,
                language_code="vi-VN",
                seq_start=11,
                seq_end=15,
                timestamp_ms=base_ms + 12_000,
            )
        ]
    )
    ws = _FakeWs()

    async def _send(_w: WebSocket, p: dict[str, object]) -> None:
        ws.sent.append(p)

    session = BackfillSession(
        room_id="rm-bf-ts",
        source_lang="vi-VN",
        target_langs=["en-US"],
        redis_client=redis,
        transcribe_client=_FakeTranscribeClient([stt_stream]),
        translate_client=_FakeTranslateClient(),
        subtitle_publisher=LocalSubtitlePublisher(hub),
        clock=clock,
        send_json=_send,
    )
    await _open_gap(session, 11)
    await session.start(
        ws,  # type: ignore[arg-type]
        backfill_id="bf-ts",
        from_seq=11,
        to_seq=15,
        frame_count=5,
    )
    for idx, seq in enumerate(range(11, 16)):
        await session.feed_frame(_frame(seq, timestamp_ms=base_ms + 10_000 + idx * 500))

    # Concurrent live Final prunes live clock far past backfill seqs
    clock.forget_through(100)
    await asyncio.sleep(0.05)
    await session.finish(ws, backfill_id="bf-ts")  # type: ignore[arg-type]
    await session.wait_finished()

    records = await TranscriptLog(redis).list_records("rm-bf-ts", after_seq=0, limit=10)
    assert len(records) == 1
    assert records[0].start_time_ms == 10_000
    assert records[0].end_time_ms == 12_100
    await redis.aclose()


async def test_backfill_upsert_redis_error_does_not_advance_committed_seq() -> None:
    from unittest.mock import AsyncMock

    from redis.exceptions import RedisError

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    hub = RoomSubtitleHub()
    stt_stream = _FakeSttStream(
        [
            TranscriptSegmentEvent(
                segment_id="bf-seg-err",
                text="Should not commit",
                is_final=True,
                language_code="vi-VN",
                seq_start=11,
                seq_end=15,
                timestamp_ms=1000,
            )
        ]
    )
    ws = _FakeWs()

    async def _send(_w: WebSocket, p: dict[str, object]) -> None:
        ws.sent.append(p)

    session = BackfillSession(
        room_id="rm-bf-err",
        source_lang="vi-VN",
        target_langs=["en-US"],
        redis_client=redis,
        transcribe_client=_FakeTranscribeClient([stt_stream]),
        translate_client=_FakeTranslateClient(),
        subtitle_publisher=LocalSubtitlePublisher(hub),
        clock=SessionClock(None),
        send_json=_send,
        ack_interval_seconds=0.05,
    )
    session._transcript_log.upsert = AsyncMock(side_effect=RedisError("Redis down"))  # type: ignore[method-assign]

    await _open_gap(session, 11)
    await session.start(
        ws,  # type: ignore[arg-type]
        backfill_id="bf-err",
        from_seq=11,
        to_seq=15,
        frame_count=5,
    )
    for seq in range(11, 16):
        await session.feed_frame(_frame(seq))
    await asyncio.sleep(0.08)
    await session.finish(ws, backfill_id="bf-err")  # type: ignore[arg-type]
    await session.wait_finished()

    acks = [m for m in ws.sent if m.get("event") == "BACKFILL_ACK"]
    assert all(m["committedSeq"] == 10 for m in acks)
    done_msgs = [m for m in ws.sent if m.get("event") == "BACKFILL_DONE"]
    assert done_msgs[0]["segmentCount"] == 0
    await redis.aclose()


async def test_backfill_finish_is_non_blocking_rejects_overlap_and_abort_cancels() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    hub = RoomSubtitleHub()
    slow_stream = _FakeSttStream([])
    ws = _FakeWs()

    async def _send(_w: WebSocket, p: dict[str, object]) -> None:
        ws.sent.append(p)

    # Make events() hang until cancelled so drain takes time
    async def _hanging_events():
        await asyncio.sleep(5)
        if False:
            yield  # pragma: no cover

    slow_stream.events = _hanging_events  # type: ignore[method-assign]

    session = BackfillSession(
        room_id="rm-bf-nonblock",
        source_lang="vi-VN",
        target_langs=["en-US"],
        redis_client=redis,
        transcribe_client=_FakeTranscribeClient([slow_stream]),
        translate_client=_FakeTranslateClient(),
        subtitle_publisher=LocalSubtitlePublisher(hub),
        clock=SessionClock(None),
        send_json=_send,
        drain_timeout_seconds=2.0,
    )
    await _open_gap(session, 11)
    await session.start(
        ws,  # type: ignore[arg-type]
        backfill_id="bf-nb",
        from_seq=11,
        to_seq=15,
        frame_count=5,
    )

    ok, _, _ = await asyncio.wait_for(session.finish(ws, backfill_id="bf-nb"), timeout=0.2)  # type: ignore[arg-type]
    assert ok is True
    assert session.is_active is True

    # Overlapping start while draining is rejected
    dup_ok, dup_code, _ = await session.start(
        ws,  # type: ignore[arg-type]
        backfill_id="bf-nb-2",
        from_seq=16,
        to_seq=20,
        frame_count=5,
    )
    assert (dup_ok, dup_code) == (False, "BACKFILL_ALREADY_ACTIVE")

    await session.abort()
    assert session.is_active is False
    await redis.aclose()


def _make_session(
    redis: fakeredis.aioredis.FakeRedis,
    ws: _FakeWs,
    *,
    room_id: str = "rm-bf-guard",
    transcribe_client: TranscribeClient | None = None,
    subtitle_publisher: LocalSubtitlePublisher | None = None,
) -> BackfillSession:
    async def _send(_w: WebSocket, p: dict[str, object]) -> None:
        ws.sent.append(p)

    return BackfillSession(
        room_id=room_id,
        source_lang="vi-VN",
        target_langs=["en-US"],
        redis_client=redis,
        transcribe_client=transcribe_client,
        translate_client=_FakeTranslateClient(),
        subtitle_publisher=subtitle_publisher,
        clock=SessionClock(None),
        send_json=_send,
        ack_interval_seconds=0.05,
    )


async def _start(
    session: BackfillSession, ws: _FakeWs, bid: str, from_seq: int, to_seq: int, count: int
) -> tuple[bool, str | None, str | None]:
    return await session.start(
        ws,  # type: ignore[arg-type]
        backfill_id=bid,
        from_seq=from_seq,
        to_seq=to_seq,
        frame_count=count,
    )


async def test_backfill_start_without_an_offline_gap_is_rejected() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    ws = _FakeWs()
    session = _make_session(redis, ws)

    # A whole meeting declared as "backlog" with no reconnect behind it: free STT/MT.
    result = await _start(session, ws, "bf-x", 1, 4_294_967_295, 1)

    assert result[:2] == (False, "BACKFILL_OUT_OF_RANGE")
    await redis.aclose()


async def test_backfill_range_beyond_offline_wall_time_is_rejected() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    ws = _FakeWs()
    session = _make_session(redis, ws)
    # Offline for 10s: seqs 11..(10 + 100 + slack) at most.
    await session.open_gap(last_received_seq=10, last_frame_at_ms=int(time.time() * 1000) - 10_000)

    too_wide = await _start(session, ws, "bf-wide", 11, 5_000, 100)
    before_gap = await _start(session, ws, "bf-old", 5, 20, 10)
    ok = await _start(session, ws, "bf-ok", 11, 100, 90)

    assert too_wide[:2] == (False, "BACKFILL_OUT_OF_RANGE")
    assert before_gap[:2] == (False, "BACKFILL_OUT_OF_RANGE")
    assert ok == (True, None, None)
    await session.abort()
    await redis.aclose()


async def test_backfill_range_stops_at_a_pause_issued_while_offline() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    ws = _FakeWs()
    session = _make_session(redis, ws)
    now_ms = int(time.time() * 1000)
    # Offline 60s, but the room was PAUSED 10s in: audio after that was never billable.
    await redis.hset(room_state_key("rm-bf-guard"), "pausedAtMs", str(now_ms - 50_000))
    await session.open_gap(last_received_seq=10, last_frame_at_ms=now_ms - 60_000)

    paused_audio = await _start(session, ws, "bf-paused", 11, 300, 290)
    ok = await _start(session, ws, "bf-ok", 11, 100, 90)

    assert paused_audio[:2] == (False, "BACKFILL_OUT_OF_RANGE")
    assert ok == (True, None, None)
    await session.abort()
    await redis.aclose()


async def test_backfill_rejects_frames_beyond_declared_frame_count() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    ws = _FakeWs()
    session = _make_session(redis, ws)
    await _open_gap(session, 11)
    await _start(session, ws, "bf-1", 11, 20, 2)

    assert (await session.feed_frame(_frame(11)))[0] is True
    assert (await session.feed_frame(_frame(12)))[0] is True
    third = await session.feed_frame(_frame(13))

    assert third[:2] == (False, "BACKFILL_FRAME_LIMIT")
    await session.abort()
    await redis.aclose()


async def test_backfill_budget_persists_across_reconnects() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    ws = _FakeWs()
    offline_since = int(time.time() * 1000) - 600_000
    first = _make_session(redis, ws)
    await first.open_gap(last_received_seq=10, last_frame_at_ms=offline_since)
    await _start(first, ws, "bf-1", 11, 1_810, 1_800)
    for seq in range(11, 1_811):
        await first.feed_frame(_frame(seq, is_speech=False))
    await first.abort()

    # Reconnect without any live frame in between: same gap, same (persisted) budget.
    second = _make_session(redis, ws)
    await second.open_gap(last_received_seq=10, last_frame_at_ms=offline_since)
    await _start(second, ws, "bf-2", 11, 1_810, 1_800)
    results = [await second.feed_frame(_frame(seq, is_speech=False)) for seq in range(11, 1_811)]
    accepted = sum(1 for ok, _, _ in results if ok)

    assert accepted == 300  # RESEND_SLACK_FRAMES
    assert results[-1][:2] == (False, "BACKFILL_BUDGET_EXHAUSTED")
    await second.abort()

    third = _make_session(redis, ws)
    await third.open_gap(last_received_seq=10, last_frame_at_ms=offline_since)
    assert (await _start(third, ws, "bf-3", 11, 1_810, 1_800))[:2] == (
        False,
        "BACKFILL_BUDGET_EXHAUSTED",
    )
    await redis.aclose()


async def test_backfill_resume_on_new_connection_skips_already_finalized_audio() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    ws = _FakeWs()
    offline_since = int(time.time() * 1000) - 60_000
    s1 = _FakeSttStream(
        [
            TranscriptSegmentEvent(
                segment_id="bf-seg-1",
                text="First",
                is_final=True,
                language_code="vi-VN",
                seq_start=11,
                seq_end=15,
                timestamp_ms=1000,
            )
        ]
    )
    first = _make_session(redis, ws, transcribe_client=_FakeTranscribeClient([s1]))
    await first.open_gap(last_received_seq=10, last_frame_at_ms=offline_since)
    await _start(first, ws, "bf-a", 11, 20, 10)
    for seq in range(11, 18):
        await first.feed_frame(_frame(seq))
    await asyncio.sleep(0.02)
    # The socket drops before the client saw a BACKFILL_ACK for seq 15.
    await first.abort()

    s2 = _FakeSttStream([])
    second = _make_session(redis, ws, transcribe_client=_FakeTranscribeClient([s2]))
    await second.open_gap(last_received_seq=10, last_frame_at_ms=offline_since)
    await _start(second, ws, "bf-b", 11, 20, 10)
    for seq in range(11, 21):
        await second.feed_frame(_frame(seq))

    assert [seq for seq, _ in s2.received] == list(range(16, 21))
    await second.abort()
    await redis.aclose()


async def test_live_frame_closes_the_gap_so_later_seqs_cannot_be_backfilled() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    ws = _FakeWs()
    session = _make_session(redis, ws)
    await _open_gap(session, 11)

    await session.observe_live_frame(31)
    await session.observe_live_frame(32)  # only the first live frame closes the gap

    assert (await _start(session, ws, "bf-live", 25, 35, 10))[:2] == (
        False,
        "BACKFILL_OUT_OF_RANGE",
    )
    assert await _start(session, ws, "bf-ok", 11, 30, 20) == (True, None, None)
    await session.abort()
    await redis.aclose()


async def test_backfill_stt_failure_reports_error_instead_of_done() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    ws = _FakeWs()
    stream = _FakeSttStream([])

    async def _broken_send(pcm_chunk: bytes, *, seq_id: int, timestamp_ms: int) -> None:
        raise RuntimeError("stream closed")

    stream.send_audio = _broken_send  # type: ignore[method-assign]
    session = _make_session(redis, ws, transcribe_client=_FakeTranscribeClient([stream]))
    await _open_gap(session, 11)
    await _start(session, ws, "bf-fail", 11, 15, 5)
    for seq in range(11, 16):
        await session.feed_frame(_frame(seq))

    await session.finish(ws, backfill_id="bf-fail")  # type: ignore[arg-type]
    await session.wait_finished()

    events = [m.get("event") for m in ws.sent]
    assert "BACKFILL_DONE" not in events
    error = next(m for m in ws.sent if m.get("event") == "ERROR")
    assert error["code"] == "STT_STREAM_ERROR"
    assert error["backfillId"] == "bf-fail"
    assert error["committedSeq"] == 10
    await redis.aclose()


async def test_backfill_stt_start_failure_returns_stt_stream_error() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    ws = _FakeWs()

    class _FailingTranscribe(_FakeTranscribeClient):
        async def start_stream(
            self, *, room_id: str, language_code: str
        ) -> TranscribeStreamSession:
            raise RuntimeError("throttled")

    session = _make_session(redis, ws, transcribe_client=_FailingTranscribe([]))
    await _open_gap(session, 11)

    assert (await _start(session, ws, "bf-1", 11, 15, 5))[:2] == (False, "STT_STREAM_ERROR")
    assert session.is_active is False
    await redis.aclose()


async def test_backfill_control_errors_for_bad_input() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    ws = _FakeWs()
    session = _make_session(redis, ws)
    await _open_gap(session, 11)

    assert (await _start(session, ws, "", 11, 15, 5))[1] == "INVALID_BACKFILL_START"
    assert (await _start(session, ws, "bf", 15, 11, 5))[1] == "INVALID_BACKFILL_START"
    assert (await _start(session, ws, "bf", 11, 15, 0))[1] == "INVALID_BACKFILL_START"
    assert (await _start(session, ws, "bf", 11, 15, 1_801))[1] == "INVALID_BACKFILL_START"
    assert (await session.feed_frame(_frame(11)))[1] == "BACKFILL_NOT_ACTIVE"
    assert (await session.finish(ws, backfill_id="bf"))[1] == "BACKFILL_NOT_ACTIVE"  # type: ignore[arg-type]

    await _start(session, ws, "bf", 11, 15, 5)
    assert (await session.feed_frame(_frame(16)))[1] == "BACKFILL_OUT_OF_RANGE"
    assert (await session.finish(ws, backfill_id="other"))[1] == "BACKFILL_ID_MISMATCH"  # type: ignore[arg-type]
    await session.abort()
    await redis.aclose()


async def test_backfill_without_publisher_still_logs_and_completes() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    ws = _FakeWs()
    stream = _FakeSttStream(
        [
            TranscriptSegmentEvent(
                segment_id="bf-seg-np",
                text="Hello",
                is_final=True,
                language_code="vi-VN",
                seq_start=11,
                seq_end=12,
                timestamp_ms=1000,
            )
        ]
    )
    session = _make_session(redis, ws, transcribe_client=_FakeTranscribeClient([stream]))
    await _open_gap(session, 11)
    await _start(session, ws, "bf-np", 11, 12, 2)
    for seq in (11, 12):
        await session.feed_frame(_frame(seq))
    await session.finish(ws, backfill_id="bf-np")  # type: ignore[arg-type]
    await session.wait_finished()

    assert any(m.get("event") == "BACKFILL_DONE" for m in ws.sent)
    records = await TranscriptLog(redis).list_records("rm-bf-guard", after_seq=0, limit=10)
    assert [r.segment_id for r in records] == ["bf-seg-np"]
    # Backfill never appends to the seq-ordered legacy List.
    assert await redis.llen("room:{rm-bf-guard}:live_transcripts") == 0
    await redis.aclose()
