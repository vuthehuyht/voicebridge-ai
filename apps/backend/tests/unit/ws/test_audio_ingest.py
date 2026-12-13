"""Unit tests for AudioIngestService and AudioIngestSession (EP05-S3 / FR-302)."""

import asyncio
import json
import time
from typing import Any
from unittest.mock import AsyncMock

import fakeredis.aioredis
import pytest
from fastapi import WebSocketDisconnect
from redis.exceptions import ConnectionError as RedisConnectionError

from app.integrations.transcribe import TranscriptSegmentEvent
from app.schemas.ws_protocol import CODEC_PCM_16KHZ, FLAG_VAD_SPEECH, BinaryAudioFrame
from app.ws.audio_ingest import (
    WS_CLOSE_ROOM_NOT_ACTIVE,
    WS_CLOSE_SERVICE_UNAVAILABLE,
    WS_CLOSE_SILENCE_TIMEOUT,
    WS_CLOSE_SUPERSEDED,
    AudioIngestService,
    AudioIngestSession,
    IngestStateSnapshot,
    _subtitle_payload,
    audio_buffer_stream_key,
    ingest_state_hash_key,
    room_config_hash_key,
)
from app.ws.subtitle_bus import LocalSubtitlePublisher


class _StubWebSocket:
    """Minimal async WebSocket test double for driving AudioIngestSession."""

    def __init__(self, incoming: list[dict[str, Any]]) -> None:
        self._incoming: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        for item in incoming:
            self._incoming.put_nowait(item)
        self.sent: list[dict[str, Any]] = []
        self.closed_code: int | None = None
        self.closed_reason: str | None = None

    async def receive(self) -> dict[str, Any]:
        return await self._incoming.get()

    async def send_json(self, data: dict[str, Any]) -> None:
        self.sent.append(data)

    async def close(self, code: int = 1000, reason: str | None = None) -> None:
        self.closed_code = code
        self.closed_reason = reason
        self._incoming.put_nowait({"type": "websocket.disconnect", "code": code})


def _make_pcm_frame(seq_id: int, *, is_speech: bool = True) -> BinaryAudioFrame:
    return BinaryAudioFrame(
        seq_id=seq_id,
        timestamp_ms=1764325200000 + seq_id * 100,
        codec=CODEC_PCM_16KHZ,
        flags=FLAG_VAD_SPEECH if is_speech else 0,
        audio_payload=b"\x01\x02" * 1600,
    )


async def test_ingest_frame_buffers_in_redis_stream_preserves_committed_seq_and_deduplicates() -> (
    None
):
    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(
        redis_client=text_redis,
        binary_redis_client=bin_redis,
        stream_maxlen=10,
    )

    # Simulate EPIC-06 AI pipeline advancing last_committed_seq in Redis.
    await text_redis.hset(ingest_state_hash_key("rm_1"), "last_committed_seq", "50")

    seq, accepted = await service.ingest_frame(
        "rm_1",
        _make_pcm_frame(51, is_speech=True),
        last_received_seq=50,
    )
    assert seq == 51
    assert accepted is True

    # Replaying seq 51 must be ignored idempotently.
    seq_dup, accepted_dup = await service.ingest_frame(
        "rm_1",
        _make_pcm_frame(51, is_speech=True),
        last_received_seq=seq,
    )
    assert seq_dup == 51
    assert accepted_dup is False

    entries = await bin_redis.xrange(audio_buffer_stream_key("rm_1"))
    assert len(entries) == 1
    _, fields = entries[0]
    assert fields[b"seq"] == b"51"
    assert fields[b"vad"] == b"1"
    assert len(fields[b"data"]) == 3200

    # Per-frame writes must NOT clobber last_committed_seq advanced by AI pipeline.
    state = await text_redis.hgetall(ingest_state_hash_key("rm_1"))
    assert state["last_received_seq"] == "51"
    assert state["last_committed_seq"] == "50"
    assert "last_speech_at_ms" in state

    await text_redis.aclose()
    await bin_redis.aclose()


async def test_read_uncommitted_frames_returns_buffered_frames_between_watermarks() -> None:
    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)

    last_seq = 0
    for seq in range(1, 6):
        last_seq, _ = await service.ingest_frame(
            "rm_replay_read",
            _make_pcm_frame(seq, is_speech=seq != 4),
            last_received_seq=last_seq,
        )

    frames = await service.read_uncommitted_frames("rm_replay_read", after_seq=2, through_seq=4)

    assert [(f.frame.seq_id, f.frame.is_speech) for f in frames] == [(3, True), (4, False)]
    assert frames[0].frame.timestamp_ms == _make_pcm_frame(3).timestamp_ms
    assert frames[0].frame.audio_payload == _make_pcm_frame(3).audio_payload
    assert frames[0].received_at_ms is not None

    await text_redis.aclose()
    await bin_redis.aclose()


async def _buffered_seqs(bin_redis: fakeredis.aioredis.FakeRedis, room_id: str) -> list[int]:
    entries = await bin_redis.xrange(audio_buffer_stream_key(room_id))
    return [int(fields[b"seq"]) for _entry_id, fields in entries]


async def test_commit_segment_trims_committed_frames_from_audio_buffer() -> None:
    from app.services.transcript_log import TranscriptRecord

    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)

    last_seq = 0
    for seq in range(1, 7):
        last_seq, _ = await service.ingest_frame(
            "rm_trim", _make_pcm_frame(seq), last_received_seq=last_seq
        )

    def _rec(seq_end: int) -> TranscriptRecord:
        return TranscriptRecord(
            segment_id=f"seg-{seq_end}",
            seq_start=1,
            seq_end=seq_end,
            source_lang="en",
            source_text=f"text-{seq_end}",
            translations={},
            ts=1000,
        )

    assert await service.commit_final_segment("rm_trim", _rec(3)) == 3
    # Frames a Final already covers are dropped; uncommitted ones stay for replay.
    assert await _buffered_seqs(bin_redis, "rm_trim") == [4, 5, 6]

    # A stale (lower) commit never trims frames that are still uncommitted.
    assert await service.commit_final_segment("rm_trim", _rec(2)) == 3
    assert await _buffered_seqs(bin_redis, "rm_trim") == [4, 5, 6]

    assert await service.commit_final_segment("rm_trim", _rec(6)) == 6
    assert await _buffered_seqs(bin_redis, "rm_trim") == []

    await text_redis.aclose()
    await bin_redis.aclose()


async def test_commit_segment_survives_audio_buffer_trim_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from redis.exceptions import RedisError as _RedisError

    from app.services.transcript_log import TranscriptRecord

    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)
    await service.ingest_frame("rm_trim_err", _make_pcm_frame(1), last_received_seq=0)

    async def broken_eval(*_args: object, **_kwargs: object) -> None:
        raise _RedisError("connection reset")

    monkeypatch.setattr(bin_redis, "eval", broken_eval)

    rec = TranscriptRecord(
        segment_id="seg-1",
        seq_start=1,
        seq_end=1,
        source_lang="en",
        source_text="hello",
        translations={},
        ts=1000,
    )
    # Trimming is best-effort: the committed watermark still advances.
    assert await service.commit_final_segment("rm_trim_err", rec) == 1
    assert await _buffered_seqs(bin_redis, "rm_trim_err") == [1]

    await text_redis.aclose()
    await bin_redis.aclose()


async def test_read_uncommitted_frames_is_empty_when_nothing_pending_or_redis_fails() -> None:
    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)

    assert await service.read_uncommitted_frames("rm_none", after_seq=5, through_seq=5) == []

    # Entries missing fields (or written before `rx` existed) are skipped / still decoded.
    await bin_redis.xadd(audio_buffer_stream_key("rm_none"), {b"seq": b"1"})
    legacy = _make_pcm_frame(2)
    await bin_redis.xadd(
        audio_buffer_stream_key("rm_none"),
        {
            b"seq": b"2",
            b"ts": str(legacy.timestamp_ms).encode(),
            b"codec": str(legacy.codec).encode(),
            b"flags": str(legacy.flags).encode(),
            b"data": legacy.audio_payload,
        },
    )
    frames = await service.read_uncommitted_frames("rm_none", after_seq=0, through_seq=9)
    assert [(f.frame.seq_id, f.received_at_ms) for f in frames] == [(2, None)]

    async def fail_xrange(*_args: Any, **_kwargs: Any) -> Any:
        raise RedisConnectionError("ElastiCache timeout")

    bin_redis.xrange = fail_xrange  # type: ignore[method-assign]
    assert await service.read_uncommitted_frames("rm_none", after_seq=0, through_seq=9) == []

    await text_redis.aclose()
    await bin_redis.aclose()


async def test_owner_lock_newest_connection_takes_over_and_releases_cleanly() -> None:
    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)

    assert await service.claim_owner_lock("rm_lock", "owner-1") is None
    assert await service.refresh_owner_lock("rm_lock", "owner-1") is True
    # A reconnecting Host takes over instead of waiting for the dead socket to time out.
    assert await service.claim_owner_lock("rm_lock", "owner-2") == "owner-1"
    assert await service.refresh_owner_lock("rm_lock", "owner-1") is False
    assert await service.refresh_owner_lock("rm_lock", "owner-2") is True

    # The superseded owner cannot release the new owner's lock.
    await service.release_owner_lock("rm_lock", "owner-1")
    assert await text_redis.get("room:{rm_lock}:ingest_owner") == "owner-2"
    await service.release_owner_lock("rm_lock", "owner-2")
    assert await text_redis.get("room:{rm_lock}:ingest_owner") is None

    await text_redis.aclose()
    await bin_redis.aclose()


async def test_refresh_owner_lock_retakes_expired_lock_and_survives_redis_errors() -> None:
    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)

    # Lock expired while this session was stalled and nobody else took it.
    assert await service.refresh_owner_lock("rm_exp", "owner-1") is True
    assert await text_redis.get("room:{rm_exp}:ingest_owner") == "owner-1"

    async def fail_eval(*_args: Any, **_kwargs: Any) -> Any:
        raise RedisConnectionError("ElastiCache timeout")

    text_redis.eval = fail_eval  # type: ignore[method-assign]
    assert await service.refresh_owner_lock("rm_exp", "owner-1") is True

    await bin_redis.aclose()


async def test_owner_lock_refresh_and_release_compare_and_act_in_one_redis_step() -> None:
    # A separate GET then DEL/EXPIRE leaves a window where a newer connection claims the
    # lock and the old session deletes (or extends) it; each must be one atomic command.
    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)
    await service.claim_owner_lock("rm_atomic", "conn-1")

    split_calls: list[str] = []
    for name in ("get", "delete", "expire"):
        original = getattr(text_redis, name)

        async def spy(*args: Any, _name: str = name, _orig: Any = original, **kwargs: Any) -> Any:
            split_calls.append(_name)
            return await _orig(*args, **kwargs)

        setattr(text_redis, name, spy)

    assert await service.refresh_owner_lock("rm_atomic", "conn-1") is True
    await service.release_owner_lock("rm_atomic", "conn-1")

    assert split_calls == []
    assert await text_redis.exists("room:{rm_atomic}:ingest_owner") == 0

    await text_redis.aclose()
    await bin_redis.aclose()


async def test_session_closes_with_4410_when_a_newer_connection_takes_over() -> None:
    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)
    await service.claim_owner_lock("rm_takeover", "old-conn")

    ws = _StubWebSocket([])
    session = AudioIngestSession(
        room_id="rm_takeover",
        ingest_service=service,
        owner_id="old-conn",
        ack_interval_seconds=0.05,
        silence_timeout_seconds=60.0,
    )
    run_task = asyncio.create_task(session.run(ws))  # type: ignore[arg-type]
    await asyncio.sleep(0.08)
    await service.claim_owner_lock("rm_takeover", "new-conn")
    await asyncio.wait_for(run_task, timeout=2.0)

    assert ws.closed_code == WS_CLOSE_SUPERSEDED
    # Shutting down the superseded session must leave the new owner's lock in place.
    assert await text_redis.get("room:{rm_takeover}:ingest_owner") == "new-conn"

    await text_redis.aclose()
    await bin_redis.aclose()


async def test_ingest_frame_rejects_unknown_codec_and_empty_payload() -> None:
    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)

    bad_codec = BinaryAudioFrame(
        seq_id=1,
        timestamp_ms=1000,
        codec=0x99,
        flags=0,
        audio_payload=b"\x01\x02",
    )
    with pytest.raises(ValueError, match="Unsupported audio codec"):
        await service.ingest_frame("rm_1", bad_codec, last_received_seq=0)

    opus_frame = BinaryAudioFrame(
        seq_id=1,
        timestamp_ms=1000,
        codec=0x02,
        flags=1,
        audio_payload=b"\x01\x02",
    )
    with pytest.raises(ValueError, match="Unsupported audio codec"):
        await service.ingest_frame("rm_1", opus_frame, last_received_seq=0)

    empty_payload = BinaryAudioFrame(
        seq_id=1,
        timestamp_ms=1000,
        codec=CODEC_PCM_16KHZ,
        flags=0,
        audio_payload=b"",
    )
    with pytest.raises(ValueError, match="cannot be empty"):
        await service.ingest_frame("rm_1", empty_payload, last_received_seq=0)

    await text_redis.aclose()
    await bin_redis.aclose()


async def test_session_sends_initial_and_periodic_ack_and_handles_ping_and_end_of_speech() -> None:
    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)

    ws = _StubWebSocket(
        [
            {"type": "websocket.receive", "bytes": _make_pcm_frame(11, is_speech=True).to_bytes()},
            {"type": "websocket.receive", "text": '{"type": "PING"}'},
            {"type": "websocket.receive", "text": '{"type": "END_OF_SPEECH"}'},
        ]
    )
    session = AudioIngestSession(
        room_id="rm_ack",
        ingest_service=service,
        ack_interval_seconds=0.05,
        silence_timeout_seconds=60.0,
        initial_last_received_seq=10,
        initial_last_committed_seq=8,
    )

    async def disconnect_later() -> None:
        await asyncio.sleep(0.12)
        ws._incoming.put_nowait({"type": "websocket.disconnect", "code": 1000})

    killer = asyncio.create_task(disconnect_later())
    await session.run(ws)  # type: ignore[arg-type]
    await killer

    # First message must be the immediate handshake STREAM_ACK with server watermarks.
    assert ws.sent[0] == {
        "event": "STREAM_ACK",
        "lastReceivedSeq": 10,
        "lastCommittedSeq": 8,
    }
    events = [item["event"] for item in ws.sent]
    assert "PONG" in events
    acks = [item for item in ws.sent if item["event"] == "STREAM_ACK"]
    assert len(acks) >= 3
    assert acks[-1]["lastReceivedSeq"] == 11
    assert session.end_of_speech_count == 1

    await text_redis.aclose()
    await bin_redis.aclose()


async def test_session_closes_gracefully_with_4503_on_redis_error() -> None:
    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)

    async def fail_ingest(*_args: Any, **_kwargs: Any) -> tuple[int, bool]:
        raise RedisConnectionError("ElastiCache timeout")

    service.ingest_frame = fail_ingest  # type: ignore[method-assign]

    ws = _StubWebSocket(
        [
            {"type": "websocket.receive", "bytes": _make_pcm_frame(1, is_speech=True).to_bytes()},
            {"type": "websocket.disconnect"},
        ]
    )
    session = AudioIngestSession(
        room_id="rm_redis_err",
        ingest_service=service,
        ack_interval_seconds=5.0,
        silence_timeout_seconds=60.0,
    )
    await session.run(ws)  # type: ignore[arg-type]

    assert ws.closed_code == WS_CLOSE_SERVICE_UNAVAILABLE
    error_events = [item for item in ws.sent if item["event"] == "ERROR"]
    assert error_events and error_events[0]["code"] == "AUDIO_BUFFER_UNAVAILABLE"

    await text_redis.aclose()
    await bin_redis.aclose()


async def test_session_closes_when_room_status_changes_externally_in_redis() -> None:
    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)

    await text_redis.hset(room_config_hash_key("rm_ext_pause"), "status", "PAUSED")

    ws = _StubWebSocket([])
    session = AudioIngestSession(
        room_id="rm_ext_pause",
        ingest_service=service,
        ack_interval_seconds=5.0,
        silence_timeout_seconds=0.2,
    )
    await session.run(ws)  # type: ignore[arg-type]

    assert ws.closed_code == WS_CLOSE_ROOM_NOT_ACTIVE

    await text_redis.aclose()
    await bin_redis.aclose()


async def test_session_auto_pauses_after_continuous_silence() -> None:
    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)

    paused = False

    async def on_timeout() -> None:
        nonlocal paused
        paused = True

    ws = _StubWebSocket(
        [
            {"type": "websocket.receive", "bytes": _make_pcm_frame(1, is_speech=False).to_bytes()},
        ]
    )
    session = AudioIngestSession(
        room_id="rm_silent",
        ingest_service=service,
        ack_interval_seconds=5.0,
        silence_timeout_seconds=0.15,
        on_silence_timeout=on_timeout,
    )

    try:
        await session.run(ws)  # type: ignore[arg-type]
    except WebSocketDisconnect:
        pass

    assert paused is True
    assert ws.closed_code == WS_CLOSE_SILENCE_TIMEOUT
    auto_pause_events = [item for item in ws.sent if item["event"] == "ROOM_AUTO_PAUSED"]
    assert len(auto_pause_events) == 1
    assert auto_pause_events[0]["reason"] == "SILENCE_TIMEOUT"

    await text_redis.aclose()
    await bin_redis.aclose()


async def test_session_streams_speech_to_transcribe_and_emits_source_transcript() -> None:
    from app.integrations.transcribe import MockTranscribeClient

    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)
    transcribe = MockTranscribeClient()

    ws = _StubWebSocket(
        [
            {"type": "websocket.receive", "bytes": _make_pcm_frame(1, is_speech=False).to_bytes()},
            {"type": "websocket.receive", "bytes": _make_pcm_frame(2, is_speech=True).to_bytes()},
            {
                "type": "websocket.receive",
                "text": json.dumps({"type": "END_OF_SPEECH"}),
            },
            {"type": "websocket.disconnect"},
        ]
    )
    session = AudioIngestSession(
        room_id="rm_stt_live",
        ingest_service=service,
        ack_interval_seconds=5.0,
        silence_timeout_seconds=60.0,
        source_lang="vi",
        transcribe_client=transcribe,
    )
    await session.run(ws)  # type: ignore[arg-type]

    assert len(transcribe.sessions) == 1
    stt_sess = transcribe.sessions[0]
    assert stt_sess.language_code == "vi-VN"
    # Only speech frame (seq=2) should be forwarded to Transcribe, not silence frame (seq=1).
    assert len(stt_sess.sent_chunks) == 1
    assert stt_sess.sent_chunks[0][0] == 2
    assert stt_sess.flushed_count == 1
    assert stt_sess.closed is True

    transcript_events = [item for item in ws.sent if item.get("event") == "SOURCE_TRANSCRIPT"]
    assert len(transcript_events) == 2
    assert transcript_events[0]["isFinal"] is False
    assert transcript_events[0]["sourceLang"] == "vi"
    assert transcript_events[1]["isFinal"] is True
    assert transcript_events[1]["seqEnd"] == 2
    assert session.last_committed_seq == 2
    assert await service.read_last_committed_seq("rm_stt_live", 0) == 2

    await text_redis.aclose()
    await bin_redis.aclose()


async def _seed_received_frames(
    service: AudioIngestService, room_id: str, *, through_seq: int, committed_seq: int
) -> IngestStateSnapshot:
    """Simulate an earlier connection that received 1..through_seq (seq 4 = silence)."""
    last_seq = 0
    for seq in range(1, through_seq + 1):
        last_seq, _ = await service.ingest_frame(
            room_id, _make_pcm_frame(seq, is_speech=seq != 4), last_received_seq=last_seq
        )
    return await service.read_state(room_id, client_last_committed_seq=committed_seq)


class _RecordingBilling:
    def __init__(self) -> None:
        self.audio_seconds: list[float] = []
        self.mt_chars: list[int] = []
        self.mt_partial_chars: list[int] = []

    def record_audio_seconds(self, seconds: float) -> None:
        self.audio_seconds.append(seconds)

    def record_mt_chars(self, chars: int) -> None:
        self.mt_chars.append(chars)

    def record_mt_partial_chars(self, chars: int) -> None:
        self.mt_partial_chars.append(chars)

    async def release(self, **_kwargs: object) -> None:
        return None


async def test_session_replays_uncommitted_speech_on_its_own_stt_stream() -> None:
    # A previous connection received seq 1..5 but only committed through seq 2. The client's
    # resend of seq 3..5 is deduplicated, so the session recovers them from the Redis buffer.
    from app.integrations.transcribe import MockTranscribeClient

    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)
    state = await _seed_received_frames(service, "rm_replay", through_seq=5, committed_seq=2)
    # Keep the billing loop idle; this test only checks what the ingest path meters.
    await text_redis.hset(room_config_hash_key("rm_replay"), "status", "PAUSED")

    billing = _RecordingBilling()
    transcribe = MockTranscribeClient()
    ws = _StubWebSocket([_speech_bytes(3), _speech_bytes(4), _speech_bytes(5), _speech_bytes(6)])
    session = AudioIngestSession(
        room_id="rm_replay",
        ingest_service=service,
        ack_interval_seconds=5.0,
        silence_timeout_seconds=60.0,
        source_lang="en",
        transcribe_client=transcribe,
        billing_session=billing,  # type: ignore[arg-type]
        initial_last_received_seq=state.last_received_seq,
        initial_last_committed_seq=state.last_committed_seq,
        replay_frame_interval_seconds=0.0,
    )
    run_task = asyncio.create_task(session.run(ws))  # type: ignore[arg-type]
    await _wait_until(lambda: len(transcribe.sessions) == 2 and transcribe.sessions[1].closed)
    await _wait_until(lambda: session.last_committed_seq == 5)
    ws._incoming.put_nowait({"type": "websocket.disconnect"})
    await run_task

    live_stream, replay_stream = transcribe.sessions
    # Replayed speech (3, 5; 4 was silence) goes to its own stream; live keeps only seq 6.
    assert [chunk[0] for chunk in replay_stream.sent_chunks] == [3, 5]
    assert [chunk[0] for chunk in live_stream.sent_chunks] == [6]
    finals = [m for m in ws.sent if m.get("event") == "SOURCE_TRANSCRIPT" and m["isFinal"]]
    assert any(m["seqStart"] == 3 and m["seqEnd"] == 5 for m in finals)
    # Replayed audio was already metered by the previous connection: only seq 6 is billed.
    assert billing.audio_seconds == [0.1]

    await text_redis.aclose()
    await bin_redis.aclose()


async def test_binary_end_of_turn_flag_flushes_stt_utterance() -> None:
    from app.integrations.transcribe import MockTranscribeClient
    from app.schemas.ws_protocol import FLAG_END_OF_TURN, FLAG_VAD_SPEECH

    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)
    transcribe = MockTranscribeClient()

    end_turn_frame = BinaryAudioFrame(
        seq_id=1,
        timestamp_ms=1764325200100,
        codec=CODEC_PCM_16KHZ,
        flags=FLAG_VAD_SPEECH | FLAG_END_OF_TURN,
        audio_payload=b"\x01\x02" * 1600,
    ).to_bytes()
    ws = _StubWebSocket(
        [
            {"type": "websocket.receive", "bytes": end_turn_frame},
            {"type": "websocket.disconnect"},
        ]
    )
    session = AudioIngestSession(
        room_id="rm_eot",
        ingest_service=service,
        ack_interval_seconds=5.0,
        silence_timeout_seconds=60.0,
        transcribe_client=transcribe,
    )
    await session.run(ws)  # type: ignore[arg-type]

    assert session.end_of_speech_count == 1
    assert len(transcribe.sessions) == 1
    assert transcribe.sessions[0].flushed_count == 1

    await text_redis.aclose()
    await bin_redis.aclose()


async def test_binary_end_of_turn_silence_duplicate_and_idle_guards() -> None:
    from app.integrations.transcribe import MockTranscribeClient
    from app.schemas.ws_protocol import FLAG_END_OF_TURN, FLAG_VAD_SPEECH

    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)
    transcribe = MockTranscribeClient()

    # 1. Silence frame with end_of_turn=True when no speech is pending must NOT flush STT.
    idle_silence_eot = BinaryAudioFrame(
        seq_id=1,
        timestamp_ms=1764325200100,
        codec=CODEC_PCM_16KHZ,
        flags=FLAG_END_OF_TURN,
        audio_payload=b"\x00\x00" * 1600,
    ).to_bytes()
    # 2. Speech frame followed by a silence frame with end_of_turn=True flushes once.
    speech = BinaryAudioFrame(
        seq_id=2,
        timestamp_ms=1764325200200,
        codec=CODEC_PCM_16KHZ,
        flags=FLAG_VAD_SPEECH,
        audio_payload=b"\x01\x02" * 1600,
    ).to_bytes()
    silence_after_speech = BinaryAudioFrame(
        seq_id=3,
        timestamp_ms=1764325200300,
        codec=CODEC_PCM_16KHZ,
        flags=FLAG_END_OF_TURN,
        audio_payload=b"\x00\x00" * 1600,
    ).to_bytes()
    # 3. Duplicate of seq 3 with end_of_turn=True must be ignored (no double flush).
    ws = _StubWebSocket(
        [
            {"type": "websocket.receive", "bytes": idle_silence_eot},
            {"type": "websocket.receive", "bytes": speech},
            {"type": "websocket.receive", "bytes": silence_after_speech},
            {"type": "websocket.receive", "bytes": silence_after_speech},
            {"type": "websocket.disconnect"},
        ]
    )
    session = AudioIngestSession(
        room_id="rm_eot_guards",
        ingest_service=service,
        ack_interval_seconds=5.0,
        silence_timeout_seconds=60.0,
        transcribe_client=transcribe,
    )
    await session.run(ws)  # type: ignore[arg-type]

    assert len(transcribe.sessions) == 1
    assert transcribe.sessions[0].flushed_count == 1

    await text_redis.aclose()
    await bin_redis.aclose()


async def test_session_skips_replay_when_committed_or_buffered_speech_is_stale() -> None:
    from app.integrations.transcribe import MockTranscribeClient

    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)
    state = await _seed_received_frames(service, "rm_no_replay", through_seq=3, committed_seq=1)

    for committed, max_age in ((3, 60.0), (1, 0.0)):
        transcribe = MockTranscribeClient()
        ws = _StubWebSocket([{"type": "websocket.disconnect"}])
        session = AudioIngestSession(
            room_id="rm_no_replay",
            ingest_service=service,
            ack_interval_seconds=5.0,
            silence_timeout_seconds=60.0,
            transcribe_client=transcribe,
            initial_last_received_seq=state.last_received_seq,
            initial_last_committed_seq=committed,
            replay_max_age_seconds=max_age,
        )
        await asyncio.sleep(0.01)  # make the buffered frames strictly older than max_age=0
        await session.run(ws)  # type: ignore[arg-type]
        # Only the live stream is opened: nothing pending, or pending speech too old.
        assert len(transcribe.sessions) == 1

    await text_redis.aclose()
    await bin_redis.aclose()


async def test_session_shutdown_cancels_an_in_flight_replay() -> None:
    from app.integrations.transcribe import MockTranscribeClient

    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)
    state = await _seed_received_frames(service, "rm_replay_cut", through_seq=5, committed_seq=0)

    transcribe = MockTranscribeClient()
    ws = _StubWebSocket([{"type": "websocket.disconnect"}])
    session = AudioIngestSession(
        room_id="rm_replay_cut",
        ingest_service=service,
        ack_interval_seconds=5.0,
        silence_timeout_seconds=60.0,
        transcribe_client=transcribe,
        initial_last_received_seq=state.last_received_seq,
        initial_last_committed_seq=state.last_committed_seq,
        replay_frame_interval_seconds=10.0,
    )
    await asyncio.wait_for(session.run(ws), timeout=2.0)  # type: ignore[arg-type]

    replay_stream = transcribe.sessions[1]
    assert [chunk[0] for chunk in replay_stream.sent_chunks] == [1]
    assert replay_stream.closed is True

    await text_redis.aclose()
    await bin_redis.aclose()


async def test_session_keeps_buffering_when_transcribe_start_fails() -> None:
    from app.integrations.transcribe import MockTranscribeClient

    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)
    transcribe = MockTranscribeClient()
    transcribe.raise_on_start = RuntimeError("Transcribe service unavailable")

    ws = _StubWebSocket(
        [
            {"type": "websocket.receive", "bytes": _make_pcm_frame(1, is_speech=True).to_bytes()},
            {"type": "websocket.disconnect"},
        ]
    )
    session = AudioIngestSession(
        room_id="rm_stt_err",
        ingest_service=service,
        ack_interval_seconds=5.0,
        silence_timeout_seconds=60.0,
        source_lang="en",
        transcribe_client=transcribe,
    )
    await session.run(ws)  # type: ignore[arg-type]

    assert session.frames_ingested == 1
    assert session.last_received_seq == 1
    err_events = [item for item in ws.sent if item.get("event") == "ERROR"]
    assert any(item.get("code") == "STT_STREAM_ERROR" for item in err_events)

    await text_redis.aclose()
    await bin_redis.aclose()


async def test_session_translates_source_transcript_into_subtitle_segments_and_debounces() -> None:
    from app.integrations.transcribe import MockTranscribeClient
    from app.integrations.translate import MockTranslateClient

    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)
    transcribe = MockTranscribeClient()
    translate = MockTranslateClient()

    class _DelayedDisconnectWs(_StubWebSocket):
        async def receive(self) -> dict[str, Any]:
            item = await super().receive()
            if item.get("type") == "websocket.disconnect":
                await asyncio.sleep(0.05)
            return item

    ws = _DelayedDisconnectWs(
        [
            {"type": "websocket.receive", "bytes": _make_pcm_frame(1, is_speech=True).to_bytes()},
            {"type": "websocket.receive", "bytes": _make_pcm_frame(2, is_speech=True).to_bytes()},
            {
                "type": "websocket.receive",
                "text": json.dumps({"type": "END_OF_SPEECH"}),
            },
            {"type": "websocket.disconnect"},
        ]
    )
    session = AudioIngestSession(
        room_id="rm_mt_live",
        ingest_service=service,
        ack_interval_seconds=5.0,
        silence_timeout_seconds=60.0,
        source_lang="vi-VN",
        target_langs=["en-US", "ja-JP"],
        transcribe_client=transcribe,
        translate_client=translate,
    )
    await session.run(ws)  # type: ignore[arg-type]

    subtitle_events = [item for item in ws.sent if item.get("event") == "SUBTITLE_SEGMENT"]
    # Partial #1 (2 targets) + Partial #2 debounced (<1s and <3 new words) + Final (2 targets) = 4
    assert len(subtitle_events) == 4
    final_subs = [item for item in subtitle_events if item["isFinal"] is True]
    assert {item["targetLang"] for item in final_subs} == {"en-US", "ja-JP"}
    assert all(item["ttsAudioUrl"] is None for item in final_subs)

    await text_redis.aclose()
    await bin_redis.aclose()


async def test_session_bills_final_mt_chars_and_meters_partials_as_unbilled() -> None:
    from app.integrations.transcribe import MockTranscribeClient
    from app.integrations.translate import MockTranslateClient

    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)
    # Keep the billing loop idle; this test only checks how MT characters are metered.
    await text_redis.hset(room_config_hash_key("rm_mt_bill"), "status", "PAUSED")

    class _DelayedDisconnectWs(_StubWebSocket):
        async def receive(self) -> dict[str, Any]:
            item = await super().receive()
            if item.get("type") == "websocket.disconnect":
                await asyncio.sleep(0.05)
            return item

    ws = _DelayedDisconnectWs(
        [
            {"type": "websocket.receive", "bytes": _make_pcm_frame(1, is_speech=True).to_bytes()},
            {"type": "websocket.receive", "bytes": _make_pcm_frame(2, is_speech=True).to_bytes()},
            {"type": "websocket.receive", "text": json.dumps({"type": "END_OF_SPEECH"})},
            {"type": "websocket.disconnect"},
        ]
    )
    billing = _RecordingBilling()
    session = AudioIngestSession(
        room_id="rm_mt_bill",
        ingest_service=service,
        ack_interval_seconds=5.0,
        silence_timeout_seconds=60.0,
        source_lang="vi-VN",
        target_langs=["en-US", "ja-JP"],
        transcribe_client=MockTranscribeClient(),
        translate_client=MockTranslateClient(),
        billing_session=billing,  # type: ignore[arg-type]
    )
    await session.run(ws)  # type: ignore[arg-type]

    sources = [item for item in ws.sent if item.get("event") == "SOURCE_TRANSCRIPT"]
    final_text = next(item["text"] for item in sources if item["isFinal"] is True)
    first_partial = next(item["text"] for item in sources if item["isFinal"] is False)
    # Only the Final is billed (once per target language); the partial is COGS only.
    assert billing.mt_chars == [len(final_text) * 2]
    assert billing.mt_partial_chars == [len(first_partial) * 2]

    await text_redis.aclose()
    await bin_redis.aclose()


async def test_session_commits_final_segment_to_store_appsync_and_subtitle_hub() -> None:
    from app.integrations.appsync import MockAppSyncClient
    from app.integrations.transcribe import MockTranscribeClient
    from app.integrations.translate import MockTranslateClient
    from app.services.transcript_log import TranscriptLog
    from app.ws.subtitle_hub import RoomSubtitleHub

    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)
    transcribe = MockTranscribeClient()
    translate = MockTranslateClient()
    store = TranscriptLog(redis_client=text_redis)
    appsync = MockAppSyncClient()
    hub = RoomSubtitleHub()
    listener_sub = hub.subscribe("rm_fanout", "en-US")

    class _DelayedDisconnectWs(_StubWebSocket):
        async def receive(self) -> dict[str, Any]:
            item = await super().receive()
            if item.get("type") == "websocket.disconnect":
                await asyncio.sleep(0.05)
            return item

    ws = _DelayedDisconnectWs(
        [
            {"type": "websocket.receive", "bytes": _make_pcm_frame(1, is_speech=True).to_bytes()},
            {
                "type": "websocket.receive",
                "text": json.dumps({"type": "END_OF_SPEECH"}),
            },
            {"type": "websocket.disconnect"},
        ]
    )
    session = AudioIngestSession(
        room_id="rm_fanout",
        ingest_service=service,
        ack_interval_seconds=5.0,
        silence_timeout_seconds=60.0,
        source_lang="vi-VN",
        target_langs=["en-US"],
        transcribe_client=transcribe,
        translate_client=translate,
        appsync_client=appsync,
        subtitle_publisher=LocalSubtitlePublisher(hub),
    )
    await session.run(ws)  # type: ignore[arg-type]

    stored = await store.list_segments("rm_fanout", lang="en-US")
    assert len(stored) == 1
    assert stored[0]["isFinal"] is True
    assert str(stored[0]["translatedText"]).startswith("[en-US] ")
    assert len(appsync.published_events) >= 1
    assert appsync.published_events[-1]["targetLang"] == "en-US"
    hub_items = []
    while not listener_sub.queue.empty():
        hub_items.append(listener_sub.queue.get_nowait())
    assert any(item["isFinal"] is True for item in hub_items)

    await text_redis.aclose()
    await bin_redis.aclose()


async def test_session_populates_tts_audio_url_only_when_listener_has_tts_on() -> None:
    from app.integrations.s3 import MockS3Client
    from app.integrations.transcribe import MockTranscribeClient
    from app.integrations.translate import MockTranslateClient
    from app.integrations.tts import MockTTSClient
    from app.services.tts_pipeline import RealtimeTtsPipeline

    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    await text_redis.hset("room:{rm_tts_live}:tts_count", mapping={"en-US": 1, "ja-JP": 0})
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)
    tts_pipeline = RealtimeTtsPipeline(
        tts_client=MockTTSClient(),
        s3_client=MockS3Client(),
        redis_client=text_redis,
    )

    class _DelayedDisconnectWs(_StubWebSocket):
        async def receive(self) -> dict[str, Any]:
            item = await super().receive()
            if item.get("type") == "websocket.disconnect":
                await asyncio.sleep(0.05)
            return item

    ws = _DelayedDisconnectWs(
        [
            {"type": "websocket.receive", "bytes": _make_pcm_frame(1, is_speech=True).to_bytes()},
            {"type": "websocket.receive", "text": json.dumps({"type": "END_OF_SPEECH"})},
            {"type": "websocket.disconnect"},
        ]
    )
    session = AudioIngestSession(
        room_id="rm_tts_live",
        ingest_service=service,
        ack_interval_seconds=5.0,
        silence_timeout_seconds=60.0,
        source_lang="vi-VN",
        target_langs=["en-US", "ja-JP"],
        transcribe_client=MockTranscribeClient(),
        translate_client=MockTranslateClient(),
        tts_pipeline=tts_pipeline,
    )
    await session.run(ws)  # type: ignore[arg-type]

    final_subs = [
        item
        for item in ws.sent
        if item.get("event") == "SUBTITLE_SEGMENT" and item.get("isFinal") is True
    ]
    by_lang = {item["targetLang"]: item["ttsAudioUrl"] for item in final_subs}
    assert by_lang["en-US"] is not None
    assert by_lang["ja-JP"] is None

    await text_redis.aclose()
    await bin_redis.aclose()


async def test_session_sends_subtitle_text_before_waiting_for_slow_tts() -> None:
    from app.integrations.s3 import MockS3Client
    from app.integrations.transcribe import MockTranscribeClient
    from app.integrations.translate import MockTranslateClient
    from app.integrations.tts import TTSClient
    from app.services.tts_pipeline import RealtimeTtsPipeline

    class _AssertingSlowTTSClient(TTSClient):
        """Records whether the text SUBTITLE_SEGMENT was already sent before TTS starts."""

        def __init__(self, ws: _StubWebSocket) -> None:
            self._ws = ws
            self.text_already_sent_when_called: bool | None = None

        async def synthesize(self, *, text: str, lang: str) -> bytes | None:
            self.text_already_sent_when_called = any(
                item.get("event") == "SUBTITLE_SEGMENT"
                and item.get("targetLang") == lang
                and item.get("isFinal") is True
                and item.get("ttsAudioUrl") is None
                for item in self._ws.sent
            )
            await asyncio.sleep(0.2)
            return b"audio"

    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    await text_redis.hset("room:{rm_slow_tts}:tts_count", mapping={"en-US": 1})
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)

    class _DelayedDisconnectWs(_StubWebSocket):
        async def receive(self) -> dict[str, Any]:
            item = await super().receive()
            if item.get("type") == "websocket.disconnect":
                await asyncio.sleep(0.3)
            return item

    ws = _DelayedDisconnectWs(
        [
            {"type": "websocket.receive", "bytes": _make_pcm_frame(1, is_speech=True).to_bytes()},
            {"type": "websocket.receive", "text": json.dumps({"type": "END_OF_SPEECH"})},
            {"type": "websocket.disconnect"},
        ]
    )
    tts_client = _AssertingSlowTTSClient(ws)
    tts_pipeline = RealtimeTtsPipeline(
        tts_client=tts_client,
        s3_client=MockS3Client(),
        redis_client=text_redis,
    )
    session = AudioIngestSession(
        room_id="rm_slow_tts",
        ingest_service=service,
        ack_interval_seconds=5.0,
        silence_timeout_seconds=60.0,
        source_lang="vi-VN",
        target_langs=["en-US"],
        transcribe_client=MockTranscribeClient(),
        translate_client=MockTranslateClient(),
        tts_pipeline=tts_pipeline,
    )

    await asyncio.wait_for(session.run(ws), timeout=5.0)  # type: ignore[arg-type]

    assert tts_client.text_already_sent_when_called is True

    await text_redis.aclose()
    await bin_redis.aclose()

    await text_redis.aclose()
    await bin_redis.aclose()

    await text_redis.aclose()
    await bin_redis.aclose()


async def test_session_clears_broken_stt_session_after_first_send_audio_error() -> None:
    from app.integrations.transcribe import MockTranscribeClient

    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)
    transcribe = MockTranscribeClient()

    ws = _StubWebSocket(
        [
            {"type": "websocket.receive", "bytes": _make_pcm_frame(1, is_speech=True).to_bytes()},
            {"type": "websocket.receive", "bytes": _make_pcm_frame(2, is_speech=True).to_bytes()},
            {"type": "websocket.receive", "bytes": _make_pcm_frame(3, is_speech=True).to_bytes()},
            {"type": "websocket.disconnect"},
        ]
    )
    session = AudioIngestSession(
        room_id="rm_stt_broken",
        ingest_service=service,
        ack_interval_seconds=5.0,
        silence_timeout_seconds=60.0,
        source_lang="vi",
        transcribe_client=transcribe,
    )
    orig_start = transcribe.start_stream

    async def failing_start(**kwargs: Any) -> Any:
        sess = await orig_start(**kwargs)

        async def broken_send(*_a: Any, **_kw: Any) -> None:
            raise RuntimeError("HTTP/2 stream reset")

        sess.send_audio = broken_send  # type: ignore[method-assign]
        return sess

    transcribe.start_stream = failing_start  # type: ignore[method-assign]

    await session.run(ws)  # type: ignore[arg-type]

    assert session.frames_ingested == 3
    stt_errors = [
        item
        for item in ws.sent
        if item.get("event") == "ERROR" and item.get("code") == "STT_STREAM_ERROR"
    ]
    assert len(stt_errors) == 1
    assert transcribe.sessions[0].closed is True

    await text_redis.aclose()
    await bin_redis.aclose()


async def test_session_emits_session_relative_start_time_despite_host_clock_skew() -> None:
    # The fixture frames carry a Host clock far behind the server; startTimeMs must still be
    # "time since the session started", measured on the server timeline.
    from datetime import UTC, datetime, timedelta

    from app.integrations.transcribe import MockTranscribeClient
    from app.integrations.translate import MockTranslateClient
    from app.services.transcript_log import TranscriptLog

    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)
    store = TranscriptLog(redis_client=text_redis)

    class _DelayedDisconnectWs(_StubWebSocket):
        async def receive(self) -> dict[str, Any]:
            item = await super().receive()
            if item.get("type") == "websocket.disconnect":
                await asyncio.sleep(0.05)
            return item

    ws = _DelayedDisconnectWs(
        [
            {"type": "websocket.receive", "bytes": _make_pcm_frame(1, is_speech=True).to_bytes()},
            {"type": "websocket.receive", "text": json.dumps({"type": "END_OF_SPEECH"})},
            {"type": "websocket.disconnect"},
        ]
    )
    session = AudioIngestSession(
        room_id="rm_clock",
        ingest_service=service,
        ack_interval_seconds=5.0,
        silence_timeout_seconds=60.0,
        source_lang="vi-VN",
        target_langs=["en-US"],
        transcribe_client=MockTranscribeClient(),
        translate_client=MockTranslateClient(),
        session_started_at=datetime.now(UTC) - timedelta(seconds=125),
    )
    await session.run(ws)  # type: ignore[arg-type]

    timed = [
        msg for msg in ws.sent if msg.get("event") in {"SOURCE_TRANSCRIPT", "SUBTITLE_SEGMENT"}
    ]
    assert timed
    for msg in timed:
        assert 124_000 <= msg["startTimeMs"] <= 127_000
        assert msg["endTimeMs"] >= msg["startTimeMs"]

    stored = await store.list_segments("rm_clock", lang="en-US")
    assert 124_000 <= stored[0]["startTimeMs"] <= 127_000

    await text_redis.aclose()
    await bin_redis.aclose()


async def test_session_without_start_time_emits_null_timing() -> None:
    from app.integrations.transcribe import MockTranscribeClient

    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)
    ws = _StubWebSocket(
        [
            {"type": "websocket.receive", "bytes": _make_pcm_frame(1, is_speech=True).to_bytes()},
            {"type": "websocket.disconnect"},
        ]
    )
    session = AudioIngestSession(
        room_id="rm_no_start",
        ingest_service=service,
        ack_interval_seconds=5.0,
        silence_timeout_seconds=60.0,
        transcribe_client=MockTranscribeClient(),
    )
    await session.run(ws)  # type: ignore[arg-type]

    sources = [msg for msg in ws.sent if msg.get("event") == "SOURCE_TRANSCRIPT"]
    assert sources
    assert sources[0]["startTimeMs"] is None
    assert sources[0]["endTimeMs"] is None

    await text_redis.aclose()
    await bin_redis.aclose()


async def test_session_emits_billing_tick_and_flushes_on_disconnect() -> None:
    from decimal import Decimal

    from sqlalchemy import select
    from tests.conftest import TestSessionFactory

    from app.integrations.transcribe import MockTranscribeClient
    from app.integrations.translate import MockTranslateClient
    from app.models.room import Room, UsageLedger
    from app.models.user import User
    from app.models.wallet import Wallet
    from app.services.billing_engine import RoomBillingSession
    from app.ws.audio_ingest import room_config_hash_key

    assert room_config_hash_key("rm_bill_ws") == "room:{rm_bill_ws}:state"

    async with TestSessionFactory() as db:
        db.add(
            User(
                id="host-ws-bill",
                email="host-ws-bill@example.com",
                role="HOST",
                status="ACTIVE",
            )
        )
        db.add(
            Wallet(
                host_id="host-ws-bill",
                promo_credits=Decimal("0.00"),
                plan_credits=Decimal("10.00"),
                topup_credits=Decimal("0.00"),
            )
        )
        db.add(
            Room(
                id="rm_bill_ws",
                host_id="host-ws-bill",
                room_code="888-999",
                title="WS Billing Room",
                mode="BROADCAST",
                source_language="vi-VN",
                target_languages=["en-US"],
                host_token_hash="test_hash",
                max_listeners=100,
                status="ACTIVE",
            )
        )
        await db.commit()

    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)
    billing_session = RoomBillingSession(
        room_id="rm_bill_ws",
        host_id="host-ws-bill",
        redis_client=text_redis,
        session_factory=TestSessionFactory,
        baseline_burn_rate_per_min=Decimal("6.90"),
    )
    await billing_session.initialize(
        promo_credits=Decimal("0.00"),
        plan_credits=Decimal("10.00"),
        topup_credits=Decimal("0.00"),
        version=0,
    )

    class _DelayedDisconnectWebSocket(_StubWebSocket):
        async def receive(self) -> dict[str, object]:
            if not self._incoming.empty():
                return await self._incoming.get()
            await asyncio.sleep(0.12)
            return {"type": "websocket.disconnect"}

    ws = _DelayedDisconnectWebSocket(
        [{"type": "websocket.receive", "bytes": _make_pcm_frame(1, is_speech=True).to_bytes()}]
    )
    session = AudioIngestSession(
        room_id="rm_bill_ws",
        ingest_service=service,
        ack_interval_seconds=5.0,
        silence_timeout_seconds=60.0,
        source_lang="vi-VN",
        target_langs=["en-US"],
        transcribe_client=MockTranscribeClient(),
        translate_client=MockTranslateClient(),
        billing_session=billing_session,
        billing_tick_interval_seconds=0.05,
        billing_flush_interval_seconds=15.0,
    )
    await session.run(ws)  # type: ignore[arg-type]

    ticks = [msg for msg in ws.sent if msg.get("event") == "BILLING_TICK"]
    assert len(ticks) >= 1
    assert "totalCredits" in ticks[0]
    assert "burnRatePerMinCredits" in ticks[0]

    async with TestSessionFactory() as db:
        rows = (
            (await db.execute(select(UsageLedger).where(UsageLedger.room_id == "rm_bill_ws")))
            .scalars()
            .all()
        )
        assert len(rows) == 1
        assert rows[0].audio_seconds >= Decimal("0.10")

    await text_redis.aclose()
    await bin_redis.aclose()


async def test_session_skips_duplicate_frames_for_billing_and_stops_billing_when_paused() -> None:
    from decimal import Decimal

    from tests.conftest import TestSessionFactory

    from app.integrations.transcribe import MockTranscribeClient
    from app.services.billing_engine import RoomBillingSession

    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)
    billing_session = RoomBillingSession(
        room_id="rm_dup_bill",
        host_id="host_dup_bill",
        redis_client=text_redis,
        session_factory=TestSessionFactory,
        baseline_burn_rate_per_min=Decimal("6.90"),
    )
    await billing_session.initialize(
        promo_credits=Decimal("0.00"),
        plan_credits=Decimal("10.00"),
        topup_credits=Decimal("0.00"),
        version=0,
    )
    await text_redis.hset("room:{rm_dup_bill}:state", mapping={"status": "PAUSED"})

    # Send seq=1 twice; duplicate must NOT be billed twice
    ws = _StubWebSocket(
        [
            {"type": "websocket.receive", "bytes": _make_pcm_frame(1, is_speech=True).to_bytes()},
            {"type": "websocket.receive", "bytes": _make_pcm_frame(1, is_speech=True).to_bytes()},
            {"type": "websocket.disconnect"},
        ]
    )
    session = AudioIngestSession(
        room_id="rm_dup_bill",
        ingest_service=service,
        ack_interval_seconds=5.0,
        silence_timeout_seconds=60.0,
        transcribe_client=MockTranscribeClient(auto_emit_on_audio=False),
        billing_session=billing_session,
        billing_tick_interval_seconds=0.05,
    )
    await session.run(ws)  # type: ignore[arg-type]

    assert session.frames_ingested == 1
    # Only 1 frame (0.1s speech) was billed, not 2 (0.2s)
    assert billing_session._accumulator._session_credits_exact < Decimal("0.015")
    # _billing_loop stopped because cached status was PAUSED -> no BILLING_TICK emitted
    assert [m for m in ws.sent if m.get("event") == "BILLING_TICK"] == []

    await text_redis.aclose()
    await bin_redis.aclose()


async def test_session_handles_graceful_degradation_and_quota_exhausted_safely() -> None:
    from decimal import Decimal

    from tests.conftest import TestSessionFactory

    from app.integrations.appsync import MockAppSyncClient
    from app.integrations.transcribe import MockTranscribeClient
    from app.models.room import Room
    from app.models.user import User
    from app.models.wallet import Wallet
    from app.services.billing_engine import RoomBillingSession
    from app.ws.subtitle_hub import RoomSubtitleHub

    async with TestSessionFactory() as db:
        db.add(User(id="host-qex", email="qex@example.com", role="HOST", status="ACTIVE"))
        db.add(Wallet(host_id="host-qex", plan_credits=Decimal("0.00")))
        db.add(
            Room(
                id="rm_qex",
                host_id="host-qex",
                room_code="999-111",
                title="Quota Exhausted Room",
                mode="BROADCAST",
                source_language="vi-VN",
                target_languages=["en-US"],
                host_token_hash="test_hash",
                status="ACTIVE",
            )
        )
        await db.commit()

    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)
    hub = RoomSubtitleHub()
    listener_sub = hub.subscribe("rm_qex", "en-US")
    appsync = MockAppSyncClient()
    exhausted_reasons: list[str] = []

    async def on_exhausted(reason: str) -> None:
        exhausted_reasons.append(reason)

    billing_session = RoomBillingSession(
        room_id="rm_qex",
        host_id="host-qex",
        redis_client=text_redis,
        session_factory=TestSessionFactory,
        baseline_burn_rate_per_min=Decimal("6.90"),
        allow_auto_degrade_tts=True,
        auto_degrade_tts=True,
    )
    await billing_session.initialize(
        promo_credits=Decimal("0.00"),
        plan_credits=Decimal("0.00"),
        topup_credits=Decimal("0.00"),
        version=0,
    )

    class _KeepOpenUntilCloseWS(_StubWebSocket):
        async def receive(self) -> dict[str, object]:
            if not self._incoming.empty():
                return await self._incoming.get()
            await asyncio.sleep(0.3)
            return {"type": "websocket.disconnect"}

    ws = _KeepOpenUntilCloseWS([])
    session = AudioIngestSession(
        room_id="rm_qex",
        ingest_service=service,
        ack_interval_seconds=5.0,
        silence_timeout_seconds=60.0,
        transcribe_client=MockTranscribeClient(auto_emit_on_audio=False),
        subtitle_publisher=LocalSubtitlePublisher(hub),
        appsync_client=appsync,
        billing_session=billing_session,
        billing_tick_interval_seconds=0.05,
        on_quota_exhausted=on_exhausted,
        quota_grace_timeout_seconds=0.05,
    )
    await session.run(ws)  # type: ignore[arg-type]

    assert exhausted_reasons == ["ZERO_CREDITS"]
    assert ws.closed_code == 4402
    assert any(m.get("event") == "QUOTA_EXHAUSTED" for m in ws.sent)
    assert listener_sub.queue.get_nowait()["event"] == "QUOTA_EXHAUSTED"
    assert any(ev["eventType"] == "QUOTA_EXHAUSTED" for ev in appsync.published_events)

    await text_redis.aclose()
    await bin_redis.aclose()


async def _wait_until(predicate: Any) -> None:
    # Bounded polling (~2s) for state driven by the session's background tasks.
    for _ in range(200):
        if predicate():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("condition not met before timeout")


def _speech_bytes(seq_id: int) -> dict[str, Any]:
    return {"type": "websocket.receive", "bytes": _make_pcm_frame(seq_id).to_bytes()}


def _stt_errors(ws: _StubWebSocket) -> list[dict[str, Any]]:
    return [
        item
        for item in ws.sent
        if item.get("event") == "ERROR" and item.get("code") == "STT_STREAM_ERROR"
    ]


async def test_session_reopens_stt_stream_after_transcribe_ends_it() -> None:
    # Amazon Transcribe ends a stream after ~15s without audio; the next utterance must still
    # be transcribed instead of the room losing subtitles until the Host reconnects.
    from app.integrations.transcribe import MockTranscribeClient

    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)
    transcribe = MockTranscribeClient()
    ws = _StubWebSocket([_speech_bytes(1)])
    session = AudioIngestSession(
        room_id="rm_stt_reopen",
        ingest_service=service,
        ack_interval_seconds=5.0,
        silence_timeout_seconds=60.0,
        source_lang="en",
        transcribe_client=transcribe,
        stt_reopen_cooldown_seconds=0.0,
    )
    run_task = asyncio.create_task(session.run(ws))  # type: ignore[arg-type]
    await _wait_until(lambda: len(transcribe.sessions) == 1 and transcribe.sessions[0].sent_chunks)

    await transcribe.sessions[0].close()  # provider-side end of stream
    await asyncio.sleep(0.05)
    ws._incoming.put_nowait(_speech_bytes(2))
    await _wait_until(lambda: len(transcribe.sessions) == 2 and transcribe.sessions[1].sent_chunks)
    ws._incoming.put_nowait({"type": "websocket.disconnect"})
    await run_task

    assert [chunk[0] for chunk in transcribe.sessions[1].sent_chunks] == [2]
    await text_redis.aclose()
    await bin_redis.aclose()


async def test_session_closes_idle_stt_stream_quietly_and_reopens_on_next_speech() -> None:
    from app.integrations.transcribe import MockTranscribeClient

    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)
    transcribe = MockTranscribeClient()
    ws = _StubWebSocket([_speech_bytes(1)])
    session = AudioIngestSession(
        room_id="rm_stt_idle",
        ingest_service=service,
        ack_interval_seconds=5.0,
        silence_timeout_seconds=60.0,
        source_lang="en",
        transcribe_client=transcribe,
        stt_idle_close_seconds=0.2,
        stt_reopen_cooldown_seconds=0.0,
    )
    run_task = asyncio.create_task(session.run(ws))  # type: ignore[arg-type]
    await _wait_until(lambda: len(transcribe.sessions) == 1 and transcribe.sessions[0].sent_chunks)

    # Closed by the server before the provider's idle timeout can fire.
    await _wait_until(lambda: transcribe.sessions[0].closed)
    ws._incoming.put_nowait(_speech_bytes(2))
    await _wait_until(lambda: len(transcribe.sessions) == 2 and transcribe.sessions[1].sent_chunks)
    ws._incoming.put_nowait({"type": "websocket.disconnect"})
    await run_task

    assert _stt_errors(ws) == []
    await text_redis.aclose()
    await bin_redis.aclose()


async def test_session_rotates_stt_stream_before_provider_max_duration() -> None:
    from app.integrations.transcribe import MockTranscribeClient

    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)
    transcribe = MockTranscribeClient()
    ws = _StubWebSocket([_speech_bytes(1)])
    session = AudioIngestSession(
        room_id="rm_stt_rotate",
        ingest_service=service,
        ack_interval_seconds=5.0,
        silence_timeout_seconds=60.0,
        source_lang="en",
        transcribe_client=transcribe,
        stt_idle_close_seconds=60.0,
        stt_max_stream_age_seconds=0.2,
        stt_reopen_cooldown_seconds=0.0,
    )
    run_task = asyncio.create_task(session.run(ws))  # type: ignore[arg-type]
    await _wait_until(lambda: len(transcribe.sessions) == 1 and transcribe.sessions[0].sent_chunks)
    # Finalize the utterance so rotation happens in the gap between sentences.
    await transcribe.sessions[0].flush_utterance()

    await asyncio.sleep(0.3)
    ws._incoming.put_nowait(_speech_bytes(2))
    await _wait_until(lambda: len(transcribe.sessions) == 2 and transcribe.sessions[1].sent_chunks)
    ws._incoming.put_nowait({"type": "websocket.disconnect"})
    await run_task

    assert transcribe.sessions[0].closed is True
    assert _stt_errors(ws) == []
    await text_redis.aclose()
    await bin_redis.aclose()


async def test_session_retries_failed_stt_start_after_cooldown() -> None:
    from app.integrations.transcribe import MockTranscribeClient

    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)
    transcribe = MockTranscribeClient()
    transcribe.raise_on_start = RuntimeError("Transcribe throttled")
    ws = _StubWebSocket([_speech_bytes(1), _speech_bytes(2)])
    session = AudioIngestSession(
        room_id="rm_stt_retry",
        ingest_service=service,
        ack_interval_seconds=5.0,
        silence_timeout_seconds=60.0,
        source_lang="en",
        transcribe_client=transcribe,
        stt_reopen_cooldown_seconds=0.2,
    )
    run_task = asyncio.create_task(session.run(ws))  # type: ignore[arg-type]
    await _wait_until(lambda: session.frames_ingested == 2)
    # Within the cooldown no new attempt is made, so a failing provider is not hammered per frame.
    assert len(_stt_errors(ws)) == 1

    transcribe.raise_on_start = None
    await asyncio.sleep(0.3)
    ws._incoming.put_nowait(_speech_bytes(3))
    await _wait_until(lambda: len(transcribe.sessions) == 1 and transcribe.sessions[0].sent_chunks)
    ws._incoming.put_nowait({"type": "websocket.disconnect"})
    await run_task

    assert [chunk[0] for chunk in transcribe.sessions[0].sent_chunks] == [3]
    await text_redis.aclose()
    await bin_redis.aclose()


async def test_late_final_from_retired_stream_keeps_new_stream_pending_flag() -> None:
    # A retired stream may still drain its Final after a new stream has started an utterance;
    # that late Final must not mark the new utterance as finalized (QUOTA_EXHAUSTED relies on it).
    from collections.abc import AsyncIterator

    from app.integrations.transcribe import (
        MockTranscribeClient,
        MockTranscribeStreamSession,
        TranscriptSegmentEvent,
    )

    class _GatedSession(MockTranscribeStreamSession):
        def __init__(self, **kwargs: Any) -> None:
            super().__init__(**kwargs)
            self.release_final = asyncio.Event()

        async def events(self) -> AsyncIterator[TranscriptSegmentEvent]:
            await self.release_final.wait()
            yield TranscriptSegmentEvent(
                segment_id="old-final",
                text="late final",
                is_final=True,
                seq_start=1,
                seq_end=1,
                timestamp_ms=0,
                language_code=self.language_code,
            )

    class _GatedClient(MockTranscribeClient):
        async def start_stream(self, **kwargs: Any) -> Any:
            gated = _GatedSession(
                room_id=kwargs["room_id"],
                language_code="en-US",
                auto_emit_on_audio=False,
            )
            self.sessions.append(gated)
            return gated

    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)
    transcribe = _GatedClient()
    ws = _StubWebSocket([_speech_bytes(1)])
    session = AudioIngestSession(
        room_id="rm_stt_late_final",
        ingest_service=service,
        ack_interval_seconds=5.0,
        silence_timeout_seconds=60.0,
        source_lang="en",
        transcribe_client=transcribe,
        stt_idle_close_seconds=0.2,
        stt_reopen_cooldown_seconds=0.0,
    )
    run_task = asyncio.create_task(session.run(ws))  # type: ignore[arg-type]
    await _wait_until(lambda: len(transcribe.sessions) == 1 and transcribe.sessions[0].closed)

    ws._incoming.put_nowait(_speech_bytes(2))
    await _wait_until(lambda: len(transcribe.sessions) == 2 and transcribe.sessions[1].sent_chunks)
    old_stream = transcribe.sessions[0]
    assert isinstance(old_stream, _GatedSession)
    old_stream.release_final.set()
    await asyncio.sleep(0.05)

    assert session._has_pending_speech is True
    assert not session._final_utterance_event.is_set()
    ws._incoming.put_nowait({"type": "websocket.disconnect"})
    await run_task
    await text_redis.aclose()
    await bin_redis.aclose()


async def test_stt_rotation_waits_for_utterance_final_before_closing_stream() -> None:
    from app.integrations.transcribe import MockTranscribeClient, TranscriptSegmentEvent

    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)
    transcribe = MockTranscribeClient(auto_emit_on_audio=False)
    ws = _StubWebSocket([_speech_bytes(1)])
    session = AudioIngestSession(
        room_id="rm_stt_rotate_wait",
        ingest_service=service,
        ack_interval_seconds=5.0,
        silence_timeout_seconds=60.0,
        source_lang="en",
        transcribe_client=transcribe,
        stt_idle_close_seconds=60.0,
        stt_max_stream_age_seconds=0.1,
        stt_rotation_grace_seconds=60.0,
    )
    run_task = asyncio.create_task(session.run(ws))  # type: ignore[arg-type]
    await _wait_until(lambda: len(transcribe.sessions) == 1 and transcribe.sessions[0].sent_chunks)

    # Past max age but mid-utterance: closing now would split the sentence across two streams.
    await asyncio.sleep(0.3)
    assert transcribe.sessions[0].closed is False

    transcribe.sessions[0].push_event(
        TranscriptSegmentEvent(
            segment_id="s1",
            text="done",
            is_final=True,
            seq_start=1,
            seq_end=1,
            timestamp_ms=0,
            language_code="en-US",
        )
    )
    await _wait_until(lambda: transcribe.sessions[0].closed)
    ws._incoming.put_nowait({"type": "websocket.disconnect"})
    await run_task
    await text_redis.aclose()
    await bin_redis.aclose()


async def test_stt_rotation_forces_close_after_grace_even_mid_utterance() -> None:
    from app.integrations.transcribe import MockTranscribeClient

    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)
    transcribe = MockTranscribeClient(auto_emit_on_audio=False)
    ws = _StubWebSocket([_speech_bytes(1)])
    session = AudioIngestSession(
        room_id="rm_stt_rotate_force",
        ingest_service=service,
        ack_interval_seconds=5.0,
        silence_timeout_seconds=60.0,
        source_lang="en",
        transcribe_client=transcribe,
        stt_idle_close_seconds=60.0,
        stt_max_stream_age_seconds=0.1,
        stt_rotation_grace_seconds=0.1,
    )
    run_task = asyncio.create_task(session.run(ws))  # type: ignore[arg-type]
    # The provider hard limit must never be reached, even if no Final ever arrives.
    await _wait_until(lambda: len(transcribe.sessions) == 1 and transcribe.sessions[0].closed)
    ws._incoming.put_nowait({"type": "websocket.disconnect"})
    await run_task
    await text_redis.aclose()
    await bin_redis.aclose()


def test_subtitle_payload_carries_segment_translation_and_timing() -> None:
    seg = TranscriptSegmentEvent(
        segment_id="seg-1",
        text="xin chao",
        is_final=True,
        seq_start=3,
        seq_end=9,
        timestamp_ms=1_700_000_000_000,
        language_code="vi-VN",
    )

    payload = _subtitle_payload(
        room_id="room-1",
        source_lang="vi-VN",
        seg=seg,
        target_lang="en-US",
        translated_text="hello",
        tts_audio_url="https://cdn/a.mp3",
        timing={"startTimeMs": 100, "endTimeMs": 900},
    )

    assert payload == {
        "event": "SUBTITLE_SEGMENT",
        "roomId": "room-1",
        "segmentId": "seg-1",
        "seqStart": 3,
        "seqEnd": 9,
        "isFinal": True,
        "sourceLang": "vi-VN",
        "sourceText": "xin chao",
        "targetLang": "en-US",
        "translatedText": "hello",
        "ttsAudioUrl": "https://cdn/a.mp3",
        "startTimeMs": 100,
        "endTimeMs": 900,
        "ts": 1_700_000_000_000,
    }


async def test_watchdog_flushes_and_waits_for_final_before_closing_on_external_end() -> None:
    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    await text_redis.hset(room_config_hash_key("rm_wd_flush"), "status", "PAUSED")
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)
    ws = _StubWebSocket([])

    session = AudioIngestSession(
        room_id="rm_wd_flush",
        ingest_service=service,
        silence_timeout_seconds=0.2,
        quota_grace_timeout_seconds=1.0,
    )
    flushed = asyncio.Event()
    stt_session: Any = AsyncMock()
    stt_session.flush_utterance = AsyncMock(side_effect=lambda: flushed.set())
    session._stt_session = stt_session
    session._has_pending_speech = True

    watchdog_task = asyncio.create_task(session._silence_watchdog_loop(ws))  # type: ignore[arg-type]
    await asyncio.wait_for(flushed.wait(), timeout=1.0)

    assert session._accepting_audio is False
    stt_session.flush_utterance.assert_awaited_once()
    assert ws.closed_code is None

    session._final_utterance_event.set()
    await asyncio.wait_for(watchdog_task, timeout=1.0)
    assert ws.closed_code == WS_CLOSE_ROOM_NOT_ACTIVE
    await text_redis.aclose()
    await bin_redis.aclose()


async def test_watchdog_closes_after_grace_timeout_when_final_never_arrives() -> None:
    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    await text_redis.hset(room_config_hash_key("rm_wd_timeout"), "status", "ENDED")
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)
    ws = _StubWebSocket([])

    session = AudioIngestSession(
        room_id="rm_wd_timeout",
        ingest_service=service,
        silence_timeout_seconds=0.05,
        quota_grace_timeout_seconds=0.05,
    )
    stt_session: Any = AsyncMock()
    stt_session.flush_utterance = AsyncMock()
    session._stt_session = stt_session
    session._has_pending_speech = True

    await asyncio.wait_for(session._silence_watchdog_loop(ws), timeout=1.0)  # type: ignore[arg-type]

    stt_session.flush_utterance.assert_awaited_once()
    assert ws.closed_code == WS_CLOSE_ROOM_NOT_ACTIVE
    await text_redis.aclose()
    await bin_redis.aclose()


async def test_billing_loop_waits_instead_of_cancelling_watchdog_during_external_end() -> None:
    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    await text_redis.hset(room_config_hash_key("rm_wd_race"), "status", "ENDED")
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)
    ws = _StubWebSocket([])
    billing_session: Any = AsyncMock()
    billing_session.tick_once = AsyncMock()

    session = AudioIngestSession(
        room_id="rm_wd_race",
        ingest_service=service,
        silence_timeout_seconds=0.2,
        billing_session=billing_session,
        billing_tick_interval_seconds=0.01,
        quota_grace_timeout_seconds=1.0,
    )
    flushed = asyncio.Event()
    stt_session: Any = AsyncMock()
    stt_session.flush_utterance = AsyncMock(side_effect=lambda: flushed.set())
    session._stt_session = stt_session
    session._has_pending_speech = True

    watchdog_task = asyncio.create_task(session._silence_watchdog_loop(ws))  # type: ignore[arg-type]
    billing_task = asyncio.create_task(session._billing_loop(ws))  # type: ignore[arg-type]

    await asyncio.wait_for(flushed.wait(), timeout=1.0)
    assert not billing_task.done()
    assert not watchdog_task.done()
    billing_session.tick_once.assert_not_awaited()

    session._final_utterance_event.set()
    done, pending = await asyncio.wait(
        {watchdog_task, billing_task},
        timeout=1.0,
        return_when=asyncio.FIRST_COMPLETED,
    )
    assert done == {watchdog_task}
    assert pending == {billing_task}
    assert ws.closed_code == WS_CLOSE_ROOM_NOT_ACTIVE

    billing_task.cancel()
    await asyncio.gather(billing_task, return_exceptions=True)
    await text_redis.aclose()
    await bin_redis.aclose()


async def test_client_disconnect_flushes_and_persists_final_even_after_host_socket_closes() -> None:
    from app.integrations.transcribe import MockTranscribeClient
    from app.integrations.translate import MockTranslateClient
    from app.services.transcript_log import TranscriptLog
    from app.ws.subtitle_hub import RoomSubtitleHub

    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)
    store = TranscriptLog(redis_client=text_redis)
    hub = RoomSubtitleHub()
    listener_sub = hub.subscribe("rm_fast_dc", "en-US")

    class _ClosedAfterDisconnectWs(_StubWebSocket):
        def __init__(self, incoming: list[dict[str, Any]]) -> None:
            super().__init__(incoming)
            self._disconnected = False

        async def receive(self) -> dict[str, Any]:
            item = await super().receive()
            if item.get("type") == "websocket.disconnect":
                self._disconnected = True
            return item

        async def send_json(self, data: dict[str, Any]) -> None:
            if self._disconnected:
                raise WebSocketDisconnect(code=1000)
            await super().send_json(data)

    ws = _ClosedAfterDisconnectWs(
        [
            {"type": "websocket.receive", "bytes": _make_pcm_frame(1, is_speech=True).to_bytes()},
            {"type": "websocket.disconnect"},
        ]
    )
    session = AudioIngestSession(
        room_id="rm_fast_dc",
        ingest_service=service,
        ack_interval_seconds=5.0,
        silence_timeout_seconds=60.0,
        source_lang="vi-VN",
        target_langs=["en-US"],
        transcribe_client=MockTranscribeClient(),
        translate_client=MockTranslateClient(),
        subtitle_publisher=LocalSubtitlePublisher(hub),
    )
    await session.run(ws)  # type: ignore[arg-type]

    stored = await store.list_segments("rm_fast_dc", lang="en-US")
    assert len(stored) == 1
    assert stored[0]["isFinal"] is True
    hub_items = []
    while not listener_sub.queue.empty():
        hub_items.append(listener_sub.queue.get_nowait())
    assert any(item["isFinal"] is True for item in hub_items)

    await text_redis.aclose()
    await bin_redis.aclose()


async def test_superseded_connection_skips_final_flush_on_shutdown() -> None:
    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)
    await service.claim_owner_lock("rm_sup_skip", "owner-new")

    ws = _StubWebSocket([])
    session = AudioIngestSession(
        room_id="rm_sup_skip",
        ingest_service=service,
        owner_id="owner-old",
        ack_interval_seconds=0.05,
        silence_timeout_seconds=60.0,
    )
    stt_session: Any = AsyncMock()
    stt_session.flush_utterance = AsyncMock()
    stt_session.close = AsyncMock()
    session._stt_session = stt_session
    session._has_pending_speech = True

    await session._ack_loop(ws)  # type: ignore[arg-type]
    assert ws.closed_code == WS_CLOSE_SUPERSEDED
    assert session._superseded is True

    await session._shutdown(set())
    stt_session.flush_utterance.assert_not_awaited()
    await text_redis.aclose()
    await bin_redis.aclose()


async def test_quota_exhausted_parks_watchdog_so_4402_and_broadcast_complete() -> None:
    from app.integrations.appsync import MockAppSyncClient
    from app.ws.audio_ingest import WS_CLOSE_QUOTA_EXHAUSTED

    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    await text_redis.hset(room_config_hash_key("rm_quota_race"), "status", "ACTIVE")
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)
    ws = _StubWebSocket([])
    appsync = MockAppSyncClient()
    billing_session: Any = AsyncMock()
    billing_session.exhausted_reason = "ZERO_CREDITS"
    billing_session.flush_to_db = AsyncMock()

    async def mark_room_ended(_reason: str) -> None:
        # Simulate REST/DB transition setting status=ENDED before broadcast finishes
        await text_redis.hset(room_config_hash_key("rm_quota_race"), "status", "ENDED")
        await asyncio.sleep(0.08)

    session = AudioIngestSession(
        room_id="rm_quota_race",
        ingest_service=service,
        silence_timeout_seconds=0.1,
        billing_session=billing_session,
        appsync_client=appsync,
        on_quota_exhausted=mark_room_ended,
    )

    watchdog_task = asyncio.create_task(session._silence_watchdog_loop(ws))  # type: ignore[arg-type]
    await session._handle_quota_exhausted(ws)  # type: ignore[arg-type]

    assert not watchdog_task.done()
    assert ws.closed_code == WS_CLOSE_QUOTA_EXHAUSTED
    assert any(ev["eventType"] == "QUOTA_EXHAUSTED" for ev in appsync.published_events)

    watchdog_task.cancel()
    await asyncio.gather(watchdog_task, return_exceptions=True)
    await text_redis.aclose()
    await bin_redis.aclose()


async def test_commit_segment_is_monotonic_via_lua_and_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from redis.exceptions import ResponseError

    from app.services.transcript_log import TranscriptRecord

    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)

    def _rec(seq_end: int) -> TranscriptRecord:
        return TranscriptRecord(
            segment_id=f"seg-{seq_end}",
            seq_start=1,
            seq_end=seq_end,
            source_lang="en",
            source_text=f"t-{seq_end}",
            translations={},
            ts=1000,
        )

    assert await service.commit_final_segment("rm_lua", _rec(10)) == 10
    assert await service.commit_final_segment("rm_lua", _rec(5)) == 10
    assert await service.read_last_committed_seq("rm_lua", 0) == 10

    async def no_eval(*_args: object, **_kwargs: object) -> None:
        raise ResponseError("unknown command 'EVAL'")

    monkeypatch.setattr(text_redis, "eval", no_eval)
    assert await service.commit_final_segment("rm_lua", _rec(8)) == 10
    assert await service.commit_final_segment("rm_lua", _rec(15)) == 15
    await text_redis.aclose()
    await bin_redis.aclose()


async def test_forward_speech_ignores_error_on_already_retired_stt_session() -> None:
    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)
    ws = _StubWebSocket([])
    session = AudioIngestSession(room_id="rm_stt_race", ingest_service=service)

    retired_stt: Any = AsyncMock()
    replacement_stt: Any = AsyncMock()

    async def fail_after_retire(*_args: object, **_kwargs: object) -> None:
        session._stt_session = replacement_stt
        raise RuntimeError("retired stream closed")

    retired_stt.send_audio = AsyncMock(side_effect=fail_after_retire)
    retired_stt.close = AsyncMock()
    session._stt_session = retired_stt

    await session._forward_speech(
        ws,  # type: ignore[arg-type]
        _make_pcm_frame(1, is_speech=True),
    )

    assert session._stt_session is replacement_stt
    assert session._stt_last_failure_monotonic is None
    assert not any(msg.get("event") == "ERROR" for msg in ws.sent)
    await text_redis.aclose()
    await bin_redis.aclose()


async def test_process_segment_does_not_block_on_slow_appsync_publish() -> None:
    import time

    from app.integrations.appsync import MockAppSyncClient
    from app.integrations.transcribe import TranscriptSegmentEvent
    from app.integrations.translate import MockTranslateClient
    from app.services.transcript_log import TranscriptLog

    class _SlowAppSync(MockAppSyncClient):
        async def publish_subtitle_event(
            self,
            *,
            room_id: str,
            target_lang: str,
            event_type: str,
            payload: dict[str, Any],
            channel_secret: str = "",
        ) -> bool:
            await asyncio.sleep(0.15)
            return await super().publish_subtitle_event(
                room_id=room_id,
                target_lang=target_lang,
                event_type=event_type,
                payload=payload,
                channel_secret=channel_secret,
            )

    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)
    store = TranscriptLog(redis_client=text_redis)
    appsync = _SlowAppSync()
    ws = _StubWebSocket([])
    session = AudioIngestSession(
        room_id="rm_slow_app",
        ingest_service=service,
        source_lang="vi-VN",
        target_langs=["en-US"],
        translate_client=MockTranslateClient(),
        appsync_client=appsync,
    )

    seg = TranscriptSegmentEvent(
        segment_id="seg-slow",
        seq_start=1,
        seq_end=2,
        text="Xin chao",
        is_final=True,
        language_code="vi-VN",
        timestamp_ms=1000,
    )
    started = time.monotonic()
    await session._process_segment(ws, seg)  # type: ignore[arg-type]
    elapsed = time.monotonic() - started

    assert elapsed < 0.08
    assert len(await store.list_segments("rm_slow_app", lang="en-US")) == 1
    await session._shutdown(set())
    assert len(appsync.published_events) == 1
    await text_redis.aclose()
    await bin_redis.aclose()


async def test_shutdown_drains_inflight_tts_tasks_before_billing_release() -> None:
    from unittest.mock import MagicMock

    from app.integrations.s3 import MockS3Client
    from app.integrations.transcribe import TranscriptSegmentEvent
    from app.integrations.tts import MockTTSClient
    from app.services.tts_pipeline import RealtimeTtsPipeline

    class _DelayedTTSClient(MockTTSClient):
        async def synthesize(self, *, text: str, lang: str) -> bytes | None:
            await asyncio.sleep(0.05)
            return await super().synthesize(text=text, lang=lang)

    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    await text_redis.hset("room:{rm_tts_drain}:tts_count", mapping={"en-US": 1})
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)
    billing_session: Any = AsyncMock()
    billing_session.record_tts_chars = MagicMock()
    billing_session.release = AsyncMock()
    tts_pipeline = RealtimeTtsPipeline(
        tts_client=_DelayedTTSClient(),
        s3_client=MockS3Client(),
        redis_client=text_redis,
    )
    ws = _StubWebSocket([])
    session = AudioIngestSession(
        room_id="rm_tts_drain",
        ingest_service=service,
        source_lang="vi-VN",
        target_langs=["en-US"],
        billing_session=billing_session,
        tts_pipeline=tts_pipeline,
    )

    seg = TranscriptSegmentEvent(
        segment_id="seg-drain",
        seq_start=1,
        seq_end=2,
        text="Xin chao",
        is_final=True,
        language_code="vi-VN",
        timestamp_ms=1000,
    )
    session._schedule_tts_followup(
        ws,  # type: ignore[arg-type]
        seg,
        {"en-US": "Hello"},
        {"startTimeMs": 0, "endTimeMs": 500},
    )
    await session._shutdown(set())

    billing_session.record_tts_chars.assert_called_once_with(len("Hello"))
    billing_session.release.assert_awaited_once()
    await text_redis.aclose()
    await bin_redis.aclose()


async def test_billing_loop_survives_transient_periodic_flush_error_and_escalates() -> None:
    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)
    ws = _StubWebSocket([])
    billing_session: Any = AsyncMock()
    billing_session.is_tts_degraded = False
    billing_session.tick_once = AsyncMock(return_value={"warningLevel": "NONE"})
    flush_outcomes: list[Exception | None] = [
        RuntimeError("transient-1"),
        None,
        RuntimeError("fail-1"),
        RuntimeError("fail-2"),
        RuntimeError("fail-3"),
    ]

    async def fake_flush(*, cap_to_balance: bool = True, final: bool = False) -> None:
        outcome = flush_outcomes.pop(0)
        if outcome is not None:
            raise outcome

    billing_session.flush_to_db = AsyncMock(side_effect=fake_flush)
    session = AudioIngestSession(
        room_id="rm_flush_retry",
        ingest_service=service,
        billing_session=billing_session,
        billing_tick_interval_seconds=0.01,
        billing_flush_interval_seconds=0.01,
    )

    with pytest.raises(RuntimeError, match="fail-3"):
        await session._billing_loop(ws)  # type: ignore[arg-type]

    assert billing_session.flush_to_db.await_count == 5
    await text_redis.aclose()
    await bin_redis.aclose()


async def test_close_ws_acquires_send_lock_before_closing() -> None:
    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)
    ws = _StubWebSocket([])
    session = AudioIngestSession(room_id="rm_close_lock", ingest_service=service)

    await session._send_lock.acquire()
    close_task = asyncio.create_task(
        session._close_ws(ws, code=4409, reason="Room ended")  # type: ignore[arg-type]
    )
    await asyncio.sleep(0.02)
    assert ws.closed_code is None

    session._send_lock.release()
    await close_task
    assert ws.closed_code == 4409
    await text_redis.aclose()
    await bin_redis.aclose()


async def test_handle_audio_bytes_rejects_header_only_and_closes_4400_after_limit() -> None:
    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)
    ws = _StubWebSocket([])
    session = AudioIngestSession(room_id="rm_hdr_only", ingest_service=service)

    header_only = BinaryAudioFrame(
        seq_id=1, timestamp_ms=100, codec=CODEC_PCM_16KHZ, flags=FLAG_VAD_SPEECH, audio_payload=b""
    ).to_bytes()

    for _ in range(19):
        await session._handle_audio_bytes(ws, header_only)  # type: ignore[arg-type]
    assert ws.closed_code is None

    await session._handle_audio_bytes(ws, header_only)  # type: ignore[arg-type]
    assert any(msg.get("code") == "INVALID_AUDIO_FRAME" for msg in ws.sent)
    assert ws.closed_code == 4400
    await text_redis.aclose()
    await bin_redis.aclose()


async def test_handle_audio_bytes_accepts_exact_max_frame_bytes_and_rejects_plus_one() -> None:
    from app.schemas.ws_protocol import HEADER_SIZE_BYTES

    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)
    ws = _StubWebSocket([])
    session = AudioIngestSession(
        room_id="rm_max_frame", ingest_service=service, max_frame_bytes=16384
    )

    exact_payload = b"\x00" * (16384 - HEADER_SIZE_BYTES)
    exact_frame = BinaryAudioFrame(
        seq_id=1, timestamp_ms=100, codec=CODEC_PCM_16KHZ, flags=0, audio_payload=exact_payload
    ).to_bytes()
    assert len(exact_frame) == 16384
    await session._handle_audio_bytes(ws, exact_frame)  # type: ignore[arg-type]
    assert session.frames_ingested == 1

    too_big_frame = BinaryAudioFrame(
        seq_id=2,
        timestamp_ms=200,
        codec=CODEC_PCM_16KHZ,
        flags=0,
        audio_payload=b"\x00" * (16385 - HEADER_SIZE_BYTES),
    ).to_bytes()
    await session._handle_audio_bytes(ws, too_big_frame)  # type: ignore[arg-type]
    assert ws.sent[-1]["code"] == "FRAME_TOO_LARGE"
    assert session.frames_ingested == 1
    await text_redis.aclose()
    await bin_redis.aclose()


async def test_handle_audio_bytes_handles_seq_zero_out_of_order_and_gapped_frames() -> None:
    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)
    ws = _StubWebSocket([])
    session = AudioIngestSession(room_id="rm_seq_edge", ingest_service=service)

    # seq == 0 is idempotently ignored when last_received_seq == 0.
    f0 = BinaryAudioFrame(
        seq_id=0, timestamp_ms=50, codec=CODEC_PCM_16KHZ, flags=0, audio_payload=b"\x00\x01"
    ).to_bytes()
    await session._handle_audio_bytes(ws, f0)  # type: ignore[arg-type]
    assert session.frames_ingested == 0
    assert session.last_received_seq == 0

    # seq == 1 accepted, then gap to seq == 5 accepted, then out-of-order seq == 3 ignored.
    for seq in (1, 5, 3):
        raw = BinaryAudioFrame(
            seq_id=seq,
            timestamp_ms=seq * 100,
            codec=CODEC_PCM_16KHZ,
            flags=0,
            audio_payload=b"\x00\x01",
        ).to_bytes()
        await session._handle_audio_bytes(ws, raw)  # type: ignore[arg-type]

    assert session.frames_ingested == 2
    assert session.last_received_seq == 5
    await text_redis.aclose()
    await bin_redis.aclose()


async def test_two_sessions_after_lock_expiry_old_session_closes_4410() -> None:
    from app.ws.audio_ingest import ingest_owner_lock_key

    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)

    await service.claim_owner_lock("rm_exp_lock", "owner-a")
    ws_a = _StubWebSocket([])
    session_a = AudioIngestSession(
        room_id="rm_exp_lock",
        ingest_service=service,
        owner_id="owner-a",
        ack_interval_seconds=0.01,
    )

    # Simulate lock TTL expiry in Redis, then Session B claims the lock.
    await text_redis.delete(ingest_owner_lock_key("rm_exp_lock"))
    await service.claim_owner_lock("rm_exp_lock", "owner-b")

    # Session A's real _ack_loop detects lock loss and closes with 4410.
    await asyncio.wait_for(session_a._ack_loop(ws_a), timeout=1.0)  # type: ignore[arg-type]
    assert ws_a.closed_code == 4410
    assert session_a._superseded is True
    assert session_a._accepting_audio is False
    await text_redis.aclose()
    await bin_redis.aclose()


async def test_process_segment_saves_final_transcript_when_mt_fails() -> None:
    from app.integrations.translate import MockTranslateClient
    from app.services.transcript_log import TranscriptLog

    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)

    class _FailingTranslateClient(MockTranslateClient):
        async def translate_text(
            self,
            *,
            text: str,
            source_lang: str,
            target_lang: str,
            terminology_names: list[str] | None = None,
        ) -> str:
            raise RuntimeError("MT service unavailable")

    ws = _StubWebSocket([])
    store = TranscriptLog(text_redis)
    session = AudioIngestSession(
        room_id="rm_mt_fail",
        ingest_service=service,
        translate_client=_FailingTranslateClient(),
        source_lang="vi-VN",
        target_langs=["en-US"],
    )
    seg = TranscriptSegmentEvent(
        segment_id="seg-mt-fail-1",
        text="Xin chào",
        is_final=True,
        language_code="vi-VN",
        seq_start=1,
        seq_end=2,
        timestamp_ms=200,
    )
    await session._process_segment(ws, seg)  # type: ignore[arg-type]

    assert session.last_committed_seq == 2
    assert any(m.get("event") == "SOURCE_TRANSCRIPT" for m in ws.sent)
    saved = await store.list_segments("rm_mt_fail", lang="en-US")
    assert len(saved) == 1
    assert saved[0]["sourceText"] == "Xin chào"
    assert saved[0]["translatedText"] is None
    await text_redis.aclose()
    await bin_redis.aclose()


async def test_process_segment_preserves_next_utterance_frames_when_final_arrives_late() -> None:
    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)
    ws = _StubWebSocket([])
    session = AudioIngestSession(room_id="rm_late_fin", ingest_service=service)

    for seq in range(1, 6):
        session._clock.observe_frame(seq_id=seq, host_ts_ms=seq * 100, server_received_ms=seq * 100)

    # Final for utterance 1 arrives after frames 4..5 of utterance 2 already arrived.
    seg = TranscriptSegmentEvent(
        segment_id="seg-late-1",
        text="First utterance",
        is_final=True,
        language_code="en-US",
        seq_start=1,
        seq_end=3,
        timestamp_ms=300,
    )
    await session._process_segment(ws, seg)  # type: ignore[arg-type]

    assert session.last_committed_seq == 3
    assert 3 not in session._clock._frame_ts
    assert 4 in session._clock._frame_ts
    assert 5 in session._clock._frame_ts
    await text_redis.aclose()
    await bin_redis.aclose()


async def test_session_sends_subtitles_and_room_controls_through_the_bus_publisher() -> None:
    class _RecordingPublisher:
        def __init__(self) -> None:
            self.segments: list[tuple[str, str, dict[str, object]]] = []
            self.room_events: list[tuple[str, dict[str, object]]] = []

        async def publish_segment(
            self, room_id: str, target_lang: str, payload: dict[str, object]
        ) -> None:
            self.segments.append((room_id, target_lang, payload))

        async def publish_room_event(self, room_id: str, payload: dict[str, object]) -> None:
            self.room_events.append((room_id, payload))

    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)
    publisher = _RecordingPublisher()
    session = AudioIngestSession(
        room_id="rm_bus",
        ingest_service=service,
        subtitle_publisher=publisher,  # type: ignore[arg-type]
    )
    ws = _StubWebSocket([])
    segment = {"event": "SUBTITLE_SEGMENT", "isFinal": True}

    await session._deliver_subtitle(ws, "en-US", segment)  # type: ignore[arg-type]
    control = {"event": "GRACEFUL_DEGRADATION", "roomId": "rm_bus"}
    await session._broadcast_room_control(
        ws,  # type: ignore[arg-type]
        event_type="GRACEFUL_DEGRADATION",
        payload=control,
    )

    assert publisher.segments == [("rm_bus", "en-US", segment)]
    assert publisher.room_events == [("rm_bus", control)]
    assert ws.sent == [segment, control]
    await text_redis.aclose()
    await bin_redis.aclose()


async def test_final_is_logged_and_committed_in_one_step() -> None:
    from app.integrations.translate import MockTranslateClient
    from app.services.transcript_log import TranscriptLog, transcript_log_key

    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)
    ws = _StubWebSocket([])
    session = AudioIngestSession(
        room_id="rm_one_step",
        ingest_service=service,
        translate_client=MockTranslateClient(),
        source_lang="vi-VN",
        target_langs=["en-US"],
    )
    seg = TranscriptSegmentEvent(
        segment_id="seg-one-1",
        text="Xin chào",
        is_final=True,
        language_code="vi-VN",
        seq_start=1,
        seq_end=40,
        timestamp_ms=4000,
    )
    await session._process_segment(ws, seg)  # type: ignore[arg-type]

    assert await text_redis.zcard(transcript_log_key("rm_one_step")) == 1
    assert await text_redis.hget(ingest_state_hash_key("rm_one_step"), "last_committed_seq") == "40"
    records = await TranscriptLog(text_redis).list_records("rm_one_step", after_seq=0, limit=10)
    assert len(records) == 1
    assert records[0].seq_start == 1
    await text_redis.aclose()
    await bin_redis.aclose()


async def test_final_is_not_committed_when_the_task_dies_during_translation() -> None:
    from app.integrations.translate import MockTranslateClient
    from app.services.transcript_log import transcript_log_key

    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)
    await service.commit_final_segment(
        "rm_cancel",
        __import__("app.services.transcript_log", fromlist=["TranscriptRecord"]).TranscriptRecord(
            segment_id="seg-0",
            seq_start=0,
            seq_end=5,
            source_lang="vi-VN",
            source_text="prev",
            translations={},
            ts=500,
        ),
    )

    started = asyncio.Event()

    class _HangingTranslate(MockTranslateClient):
        async def translate_text(
            self,
            *,
            text: str,
            source_lang: str,
            target_lang: str,
            terminology_names: list[str] | None = None,
        ) -> str:
            started.set()
            await asyncio.Event().wait()
            return ""

    ws = _StubWebSocket([])
    session = AudioIngestSession(
        room_id="rm_cancel",
        ingest_service=service,
        translate_client=_HangingTranslate(),
        source_lang="vi-VN",
        target_langs=["en-US"],
    )
    seg = TranscriptSegmentEvent(
        segment_id="seg-1",
        text="Đang dịch",
        is_final=True,
        language_code="vi-VN",
        seq_start=6,
        seq_end=20,
        timestamp_ms=2000,
    )
    task = asyncio.create_task(session._process_segment(ws, seg))  # type: ignore[arg-type]
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert await service.read_last_committed_seq("rm_cancel", 0) == 5
    # Only seg-0 exists; seg-1 was never written to the ZSET.
    assert await text_redis.zcard(transcript_log_key("rm_cancel")) == 1
    await text_redis.aclose()
    await bin_redis.aclose()


async def test_final_stays_in_the_log_when_publish_fails() -> None:
    from app.integrations.translate import MockTranslateClient
    from app.services.transcript_log import TranscriptLog

    class _FailingPublisher:
        async def publish_segment(
            self, room_id: str, target_lang: str, payload: dict[str, object]
        ) -> None:
            raise RuntimeError("Redis pubsub down")

        async def publish_room_event(self, room_id: str, payload: dict[str, object]) -> None:
            return None

    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)
    ws = _StubWebSocket([])
    session = AudioIngestSession(
        room_id="rm_pub_fail",
        ingest_service=service,
        translate_client=MockTranslateClient(),
        subtitle_publisher=_FailingPublisher(),  # type: ignore[arg-type]
        source_lang="vi-VN",
        target_langs=["en-US"],
    )
    seg = TranscriptSegmentEvent(
        segment_id="seg-pf-1",
        text="Xin chào",
        is_final=True,
        language_code="vi-VN",
        seq_start=1,
        seq_end=12,
        timestamp_ms=1200,
    )
    with pytest.raises(RuntimeError, match="Redis pubsub down"):
        await session._process_segment(ws, seg)  # type: ignore[arg-type]

    assert await service.read_last_committed_seq("rm_pub_fail", 0) == 12
    records = await TranscriptLog(text_redis).list_records("rm_pub_fail", after_seq=0, limit=10)
    assert len(records) == 1
    assert records[0].segment_id == "seg-pf-1"
    await text_redis.aclose()
    await bin_redis.aclose()


async def test_commit_final_segment_never_moves_the_watermark_back() -> None:
    from app.services.transcript_log import TranscriptRecord

    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)

    r1 = TranscriptRecord(
        segment_id="seg-1",
        seq_start=1,
        seq_end=50,
        source_lang="vi-VN",
        source_text="one",
        translations={},
        ts=1000,
    )
    r2 = TranscriptRecord(
        segment_id="seg-2",
        seq_start=51,
        seq_end=30,
        source_lang="vi-VN",
        source_text="two",
        translations={},
        ts=2000,
    )
    assert await service.commit_final_segment("rm_mono", r1) == 50
    assert await service.commit_final_segment("rm_mono", r2) == 50
    await text_redis.aclose()
    await bin_redis.aclose()


async def test_commit_final_segment_redis_error_does_not_regress_session_watermark(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from redis.exceptions import RedisError

    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)
    session = AudioIngestSession(
        room_id="rm_err_wm",
        ingest_service=service,
        initial_last_committed_seq=25,
        source_lang="vi-VN",
        target_langs=[],
    )

    async def broken_eval(*_args: object, **_kwargs: object) -> object:
        raise RedisError("redis down")

    async def broken_hget(*_args: object, **_kwargs: object) -> object:
        raise RedisError("redis down")

    monkeypatch.setattr(text_redis, "eval", broken_eval)
    monkeypatch.setattr(text_redis, "hget", broken_hget)

    seg = TranscriptSegmentEvent(
        segment_id="seg-err-1",
        text="Xin chào",
        is_final=True,
        language_code="vi-VN",
        seq_start=26,
        seq_end=30,
        timestamp_ms=3000,
    )
    await session._process_segment(_StubWebSocket([]), seg)  # type: ignore[arg-type]
    assert session.last_committed_seq == 25
    await text_redis.aclose()
    await bin_redis.aclose()


async def test_backfill_frames_bypass_audio_buffer_watermarks_and_billing() -> None:
    from app.schemas.ws_protocol import FLAG_BACKFILL

    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)
    billing_mock = AsyncMock()
    session = AudioIngestSession(
        room_id="rm_bf_bypass",
        ingest_service=service,
        initial_last_received_seq=9,
        initial_last_committed_seq=8,
        initial_last_frame_at_ms=int(time.time() * 1000) - 60_000,
        source_lang="vi-VN",
        target_langs=["en-US"],
        billing_session=billing_mock,
    )
    ws = _StubWebSocket([])
    # run() records the offline gap (seq 10+) before the first ACK.
    await session._backfill.open_gap(
        last_received_seq=9, last_frame_at_ms=session._initial_last_frame_at_ms
    )

    await session._handle_text_control(
        ws,  # type: ignore[arg-type]
        json.dumps(
            {
                "type": "BACKFILL_START",
                "backfillId": "bf-1",
                "fromSeq": 10,
                "toSeq": 12,
                "frameCount": 3,
            }
        ),
    )

    bf_frame = BinaryAudioFrame(
        seq_id=10,
        timestamp_ms=1_000_000,
        codec=CODEC_PCM_16KHZ,
        flags=FLAG_VAD_SPEECH | FLAG_BACKFILL,
        audio_payload=b"\x01\x02" * 100,
    )
    ok = await session._handle_audio_bytes(ws, bf_frame.to_bytes())  # type: ignore[arg-type]
    assert ok is True
    # Watermarks, audio_buffer stream, and billing must NOT be touched by backfill frames.
    assert session.last_received_seq == 9
    assert session.last_committed_seq == 8
    assert session.frames_ingested == 0
    assert await bin_redis.xlen(audio_buffer_stream_key("rm_bf_bypass")) == 0
    billing_mock.record_audio_seconds.assert_not_called()

    await session._handle_text_control(
        ws,  # type: ignore[arg-type]
        json.dumps({"type": "BACKFILL_END", "backfillId": "bf-1"}),
    )
    await session._backfill.wait_finished()
    assert any(m.get("event") == "BACKFILL_DONE" for m in ws.sent)
    await text_redis.aclose()
    await bin_redis.aclose()


async def test_read_state_exposes_last_live_frame_time() -> None:
    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)

    empty = await service.read_state("rm_frame_at")
    await service.ingest_frame("rm_frame_at", _make_pcm_frame(1), last_received_seq=0)
    after = await service.read_state("rm_frame_at")

    assert empty.last_frame_at_ms is None
    assert after.last_frame_at_ms is not None
    assert abs(after.last_frame_at_ms - int(time.time() * 1000)) < 5_000
    await text_redis.aclose()
    await bin_redis.aclose()


def _backfill_session(room_id: str, *, last_received_seq: int) -> AudioIngestSession:
    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)
    return AudioIngestSession(
        room_id=room_id,
        ingest_service=service,
        initial_last_received_seq=last_received_seq,
        initial_last_frame_at_ms=int(time.time() * 1000) - 60_000,
        source_lang="vi-VN",
        target_langs=["en-US"],
    )


async def test_first_live_frame_closes_the_offline_gap() -> None:
    from app.schemas.ws_protocol import FLAG_BACKFILL

    session = _backfill_session("rm_bf_gap_close", last_received_seq=9)
    ws = _StubWebSocket([])
    await session._backfill.open_gap(
        last_received_seq=9, last_frame_at_ms=session._initial_last_frame_at_ms
    )

    assert await session._handle_audio_bytes(ws, _make_pcm_frame(40).to_bytes())  # type: ignore[arg-type]
    await session._handle_text_control(
        ws,  # type: ignore[arg-type]
        json.dumps(
            {
                "type": "BACKFILL_START",
                "backfillId": "bf-1",
                "fromSeq": 30,
                "toSeq": 45,
                "frameCount": 5,
            }
        ),
    )

    error = next(m for m in ws.sent if m.get("event") == "ERROR")
    assert error["code"] == "BACKFILL_OUT_OF_RANGE"
    bf_frame = BinaryAudioFrame(
        seq_id=10,
        timestamp_ms=1_000_000,
        codec=CODEC_PCM_16KHZ,
        flags=FLAG_VAD_SPEECH | FLAG_BACKFILL,
        audio_payload=b"\x01\x02" * 100,
    )
    # No backfill is open, so the stray frame is rejected like any bad frame.
    assert await session._handle_audio_bytes(ws, bf_frame.to_bytes())  # type: ignore[arg-type]
    assert ws.sent[-1]["code"] == "BACKFILL_NOT_ACTIVE"
    await session._backfill.abort()


async def test_repeated_rejected_backfill_frames_close_the_socket() -> None:
    from app.schemas.ws_protocol import FLAG_BACKFILL

    session = _backfill_session("rm_bf_spam", last_received_seq=9)
    ws = _StubWebSocket([])
    bf_frame = BinaryAudioFrame(
        seq_id=10,
        timestamp_ms=1_000_000,
        codec=CODEC_PCM_16KHZ,
        flags=FLAG_VAD_SPEECH | FLAG_BACKFILL,
        audio_payload=b"\x01\x02" * 100,
    )

    results = [
        await session._handle_audio_bytes(ws, bf_frame.to_bytes())  # type: ignore[arg-type]
        for _ in range(20)
    ]

    assert results[:-1] == [True] * 19
    assert results[-1] is False
    assert ws.closed_code is not None


async def test_backfill_start_is_refused_while_room_is_not_active() -> None:
    session = _backfill_session("rm_bf_paused", last_received_seq=9)
    await session._ingest_service.redis.hset(
        room_config_hash_key("rm_bf_paused"), mapping={"status": "PAUSED"}
    )
    ws = _StubWebSocket([])

    await session._handle_text_control(
        ws,  # type: ignore[arg-type]
        json.dumps(
            {
                "type": "BACKFILL_START",
                "backfillId": "bf-1",
                "fromSeq": 10,
                "toSeq": 12,
                "frameCount": 3,
            }
        ),
    )

    assert ws.sent[-1]["code"] == "ROOM_NOT_ACTIVE"
    assert session._backfill.is_active is False


async def test_speaker_presence_refresh_and_compare_and_delete_clear() -> None:
    from app.ws.audio_ingest import ingest_state_hash_key
    from app.ws.speaker_presence import INGEST_ONLINE_TTL_SECONDS, ingest_online_key

    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)
    before_ms = int(time.time() * 1000) - 1

    await service.refresh_speaker_presence("rm_presence", "conn-a")

    assert await text_redis.get(ingest_online_key("rm_presence")) == "conn-a"
    assert 0 < await text_redis.ttl(ingest_online_key("rm_presence")) <= INGEST_ONLINE_TTL_SECONDS
    seen = await text_redis.hget(ingest_state_hash_key("rm_presence"), "ingest_seen_at_ms")
    assert seen is not None and int(seen) >= before_ms
    assert await text_redis.ttl(ingest_state_hash_key("rm_presence")) > 0

    # An older connection closing must not drop the newer connection's presence.
    await service.refresh_speaker_presence("rm_presence", "conn-b")
    await service.clear_speaker_presence("rm_presence", "conn-a")
    assert await text_redis.get(ingest_online_key("rm_presence")) == "conn-b"
    await service.clear_speaker_presence("rm_presence", "conn-b")
    assert await text_redis.get(ingest_online_key("rm_presence")) is None
    await text_redis.aclose()
    await bin_redis.aclose()


async def test_speaker_presence_redis_errors_are_swallowed() -> None:
    redis: Any = AsyncMock()
    pipe = AsyncMock()
    pipe.set = lambda *a, **k: None
    pipe.hset = lambda *a, **k: None
    pipe.expire = lambda *a, **k: None
    pipe.execute = AsyncMock(side_effect=RedisConnectionError("down"))
    redis.pipeline = lambda **_: pipe
    redis.eval = AsyncMock(side_effect=RedisConnectionError("down"))
    service = AudioIngestService(redis_client=redis, binary_redis_client=redis)

    await service.refresh_speaker_presence("rm_presence_err", "conn")
    await service.clear_speaker_presence("rm_presence_err", "conn")


async def test_session_marks_speaker_online_on_ack_ticks_and_clears_on_shutdown() -> None:
    from app.ws.speaker_presence import ingest_online_key

    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)
    await service.claim_owner_lock("rm_presence_s", "owner-p")
    session = AudioIngestSession(
        room_id="rm_presence_s",
        ingest_service=service,
        owner_id="owner-p",
        ack_interval_seconds=0.05,
        silence_timeout_seconds=60.0,
    )
    ws = _StubWebSocket([])

    ack_task = asyncio.create_task(session._ack_loop(ws))  # type: ignore[arg-type]
    await asyncio.sleep(0.12)
    assert await text_redis.get(ingest_online_key("rm_presence_s")) == "owner-p"
    ack_task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await ack_task

    await session._shutdown(set())
    assert await text_redis.get(ingest_online_key("rm_presence_s")) is None
    await text_redis.aclose()
    await bin_redis.aclose()


async def test_session_request_handover_flushes_billing_and_sends_prepare_handover() -> None:
    from decimal import Decimal

    from tests.conftest import TestSessionFactory

    from app.integrations.transcribe import MockTranscribeClient
    from app.services.billing_engine import RoomBillingSession
    from app.ws.handshake import WS_CLOSE_SERVICE_RESTART

    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)
    billing_session = RoomBillingSession(
        room_id="rm_handover_s",
        host_id="host_handover_s",
        redis_client=text_redis,
        session_factory=TestSessionFactory,
        baseline_burn_rate_per_min=Decimal("6.90"),
    )
    await billing_session.initialize(
        promo_credits=Decimal("0.00"),
        plan_credits=Decimal("10.00"),
        topup_credits=Decimal("0.00"),
        version=0,
    )

    class _KeepOpenSocket(_StubWebSocket):
        async def receive(self) -> dict[str, object]:
            if not self._incoming.empty():
                return await self._incoming.get()
            await asyncio.sleep(5.0)
            return {"type": "websocket.disconnect"}

    ws = _KeepOpenSocket(
        [{"type": "websocket.receive", "bytes": _make_pcm_frame(1, is_speech=True).to_bytes()}]
    )
    session = AudioIngestSession(
        room_id="rm_handover_s",
        ingest_service=service,
        ack_interval_seconds=5.0,
        silence_timeout_seconds=60.0,
        source_lang="vi-VN",
        target_langs=["en-US"],
        transcribe_client=MockTranscribeClient(),
        billing_session=billing_session,
        billing_tick_interval_seconds=0.05,
        drain_utterance_timeout_seconds=0.2,
        handover_close_grace_seconds=0.05,
    )

    async def _trigger_handover() -> None:
        await asyncio.sleep(0.08)
        session.request_handover("TASK_DRAINING")

    trigger_task = asyncio.create_task(_trigger_handover())
    await session.run(ws)  # type: ignore[arg-type]
    await trigger_task

    handover_msgs = [m for m in ws.sent if m.get("event") == "PREPARE_HANDOVER"]
    assert len(handover_msgs) == 1
    assert handover_msgs[0]["reason"] == "TASK_DRAINING"
    assert handover_msgs[0]["resumeFromSeq"] == session.last_committed_seq + 1
    assert ws.closed_code == WS_CLOSE_SERVICE_RESTART
    # Handover keeps the room active in Redis active_rooms so Conn B takes over seamlessly.
    assert await text_redis.sismember("wallet:{host_handover_s}:active_rooms", "rm_handover_s")

    await text_redis.aclose()
    await bin_redis.aclose()


async def test_ack_loop_closes_with_1012_instead_of_4410_during_handover() -> None:
    from app.ws.handshake import WS_CLOSE_SERVICE_RESTART

    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)
    await service.claim_owner_lock("rm_ho_lock", "owner-old")
    session = AudioIngestSession(
        room_id="rm_ho_lock",
        ingest_service=service,
        owner_id="owner-old",
        ack_interval_seconds=0.05,
        silence_timeout_seconds=60.0,
    )
    session.request_handover("TASK_DRAINING")
    await service.claim_owner_lock("rm_ho_lock", "owner-new")

    ws = _StubWebSocket([])
    await session._ack_loop(ws)  # type: ignore[arg-type]

    assert ws.closed_code == WS_CLOSE_SERVICE_RESTART
    await text_redis.aclose()
    await bin_redis.aclose()


async def test_handover_yields_when_closing_for_quota() -> None:
    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)
    session = AudioIngestSession(
        room_id="rm_ho_quota",
        ingest_service=service,
        ack_interval_seconds=5.0,
        silence_timeout_seconds=60.0,
    )
    session._closing_for_quota = True
    session.request_handover("TASK_DRAINING")
    ws = _StubWebSocket([])

    task = asyncio.create_task(session._handover_loop(ws))  # type: ignore[arg-type]
    await asyncio.sleep(0.05)
    assert not task.done()
    assert ws.sent == []
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    await text_redis.aclose()
    await bin_redis.aclose()


async def test_audio_ingest_emits_pipeline_latency_and_billing_error_metrics() -> None:
    from app.core.metrics import (
        METRIC_BILLING_ERRORS,
        METRIC_E2E_LATENCY,
        METRIC_MT_LATENCY,
        METRIC_STT_LATENCY,
        METRIC_TTS_LATENCY,
        MetricsEmitter,
        reset_metrics_emitter,
        set_metrics_emitter,
    )
    from app.integrations.s3 import MockS3Client
    from app.integrations.transcribe import MockTranscribeClient
    from app.integrations.translate import MockTranslateClient
    from app.integrations.tts import MockTTSClient
    from app.services.tts_pipeline import RealtimeTtsPipeline

    captured: list[dict[str, Any]] = []
    set_metrics_emitter(
        MetricsEmitter(
            enabled=True,
            namespace="VoiceBridgeAI",
            environment="test",
            sink=captured.append,
        )
    )
    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    await text_redis.hset("room:{rm_obs}:tts_count", "en-US", "1")
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)

    class _DelayedDisconnectWs(_StubWebSocket):
        async def receive(self) -> dict[str, Any]:
            item = await super().receive()
            if item.get("type") == "websocket.disconnect":
                await asyncio.sleep(0.1)
            return item

    ws = _DelayedDisconnectWs(
        [
            {"type": "websocket.receive", "bytes": _make_pcm_frame(1, is_speech=True).to_bytes()},
            {"type": "websocket.receive", "text": json.dumps({"type": "END_OF_SPEECH"})},
            {"type": "websocket.disconnect"},
        ]
    )
    tts_pipeline = RealtimeTtsPipeline(
        tts_client=MockTTSClient(),
        s3_client=MockS3Client(),
        redis_client=text_redis,
    )
    from unittest.mock import MagicMock

    failing_billing = MagicMock()
    failing_billing.flush_to_db = AsyncMock(side_effect=RuntimeError("PG flush error"))
    failing_billing.release = AsyncMock()

    session = AudioIngestSession(
        room_id="rm_obs",
        ingest_service=service,
        ack_interval_seconds=5.0,
        silence_timeout_seconds=60.0,
        source_lang="vi-VN",
        target_langs=["en-US"],
        transcribe_client=MockTranscribeClient(),
        translate_client=MockTranslateClient(),
        tts_pipeline=tts_pipeline,
        billing_session=failing_billing,
    )
    try:
        await session.run(ws)  # type: ignore[arg-type]
        await session._flush_periodic_billing(0)
    finally:
        reset_metrics_emitter()
        await text_redis.aclose()
        await bin_redis.aclose()

    emitted_names = {
        metric["Name"]
        for payload in captured
        for metric in payload["_aws"]["CloudWatchMetrics"][0]["Metrics"]
    }
    assert {
        METRIC_STT_LATENCY,
        METRIC_MT_LATENCY,
        METRIC_TTS_LATENCY,
        METRIC_E2E_LATENCY,
        METRIC_BILLING_ERRORS,
    }.issubset(emitted_names)


async def test_audio_ingest_skips_e2e_and_stt_latency_when_rx_mono_missing() -> None:
    from app.core.metrics import (
        METRIC_E2E_LATENCY,
        METRIC_MT_LATENCY,
        METRIC_STT_LATENCY,
        MetricsEmitter,
        reset_metrics_emitter,
        set_metrics_emitter,
    )
    from app.integrations.transcribe import TranscriptSegmentEvent
    from app.integrations.translate import MockTranslateClient

    captured: list[dict[str, Any]] = []
    set_metrics_emitter(
        MetricsEmitter(
            enabled=True,
            namespace="VoiceBridgeAI",
            environment="test",
            sink=captured.append,
        )
    )
    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)
    session = AudioIngestSession(
        room_id="rm_no_rx",
        ingest_service=service,
        source_lang="vi-VN",
        target_langs=["en-US"],
        translate_client=MockTranslateClient(),
    )
    ws = _StubWebSocket([])
    seg = TranscriptSegmentEvent(
        segment_id="seg-replay",
        seq_start=1,
        seq_end=5,
        text="Xin chao",
        is_final=True,
        language_code="vi-VN",
        timestamp_ms=1000,
    )
    try:
        await session._process_segment(ws, seg)  # type: ignore[arg-type]
    finally:
        reset_metrics_emitter()
        await text_redis.aclose()
        await bin_redis.aclose()

    emitted_names = {
        metric["Name"]
        for payload in captured
        for metric in payload["_aws"]["CloudWatchMetrics"][0]["Metrics"]
    }
    assert METRIC_MT_LATENCY in emitted_names
    assert METRIC_STT_LATENCY not in emitted_names
    assert METRIC_E2E_LATENCY not in emitted_names


async def test_stt_async_stream_failure_defers_audio_and_pauses_billing() -> None:
    from decimal import Decimal

    from app.services.billing_engine import RoomBillingSession
    from app.services.tts_pipeline import AI_ERROR_5XX_REDIS_KEY

    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    service = AudioIngestService(redis_client=text_redis, binary_redis_client=bin_redis)
    billing_session = RoomBillingSession(
        room_id="rm_stt_5xx",
        host_id="host_stt_5xx",
        redis_client=text_redis,
        session_factory=lambda: None,  # type: ignore[arg-type, return-value]
        baseline_burn_rate_per_min=Decimal("6.00"),
    )

    class _StubSttSession:
        def __init__(self) -> None:
            self.closed = False

        async def send_audio(self, payload: bytes, *, seq_id: int, timestamp_ms: int) -> None:
            _ = (payload, seq_id, timestamp_ms)

        async def close(self) -> None:
            self.closed = True

    class _FailingOpenTranscribeClient:
        async def start_stream(self, *, room_id: str, language_code: str) -> object:
            _ = (room_id, language_code)
            raise RuntimeError("ServiceUnavailableException")

    stt_active = _StubSttSession()
    stt_retired = _StubSttSession()
    session = AudioIngestSession(
        room_id="rm_stt_5xx",
        ingest_service=service,
        billing_session=billing_session,
        stt_reopen_cooldown_seconds=5.0,
    )
    session._stt_session = stt_active  # type: ignore[assignment]
    ws = _StubWebSocket([])

    frame = BinaryAudioFrame(
        seq_id=1,
        timestamp_ms=1000,
        codec=CODEC_PCM_16KHZ,
        flags=1,
        audio_payload=b"\x01\x02" * 1600,  # 3200 bytes = 0.1s at 16kHz 16-bit PCM
    )
    await session._forward_speech(ws, frame)  # type: ignore[arg-type]
    assert session._uncommitted_audio_seconds == pytest.approx(0.1)
    assert session._is_stt_in_error_cooldown is False
    # Audio seconds are deferred until Final, so a 1s tick does not journal them prematurely.
    assert billing_session._accumulator._win_audio_seconds == Decimal("0.00")

    # Retired stream failing must NOT drop the active stream's audio or pause billing.
    await session._handle_stt_stream_failure(
        ws, stt_retired, RuntimeError("RetiredStreamError")  # type: ignore[arg-type]
    )
    assert stt_retired.closed is True
    assert session._stt_session is stt_active
    assert session._uncommitted_audio_seconds == pytest.approx(0.1)
    assert session._is_stt_in_error_cooldown is False

    # Active stream failing discards uncommitted audio, starts cooldown, and increments 5xx counter.
    await session._handle_stt_stream_failure(
        ws, stt_active, RuntimeError("InternalFailureException")  # type: ignore[arg-type]
    )
    assert stt_active.closed is True
    assert session._uncommitted_audio_seconds == 0.0
    assert session._is_stt_in_error_cooldown is True
    assert await text_redis.hget(AI_ERROR_5XX_REDIS_KEY, "aws_transcribe") == "1"
    assert billing_session._accumulator.take_journal_batch(seq=1) is None

    # Once cooldown elapses, _is_stt_in_error_cooldown becomes False even during silence.
    session._stt_last_failure_monotonic = time.monotonic() - 10.0
    assert session._is_stt_in_error_cooldown is False

    # start_stream 5xx failure also triggers cooldown and increments 5xx counter.
    session._transcribe_client = _FailingOpenTranscribeClient()  # type: ignore[assignment]
    await session._open_stt_session(ws)  # type: ignore[arg-type]
    assert session._is_stt_in_error_cooldown is True
    assert await text_redis.hget(AI_ERROR_5XX_REDIS_KEY, "aws_transcribe") == "2"

    # Final commits uncommitted audio into billing_session.
    session._stt_session = stt_active  # type: ignore[assignment]
    session._uncommitted_audio_seconds = 0.25
    billing_session.record_audio_seconds(session._uncommitted_audio_seconds)
    assert billing_session._accumulator._win_audio_seconds == Decimal("0.25")

    await text_redis.aclose()
    await bin_redis.aclose()
