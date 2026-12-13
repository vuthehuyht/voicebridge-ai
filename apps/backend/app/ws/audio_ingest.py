"""Binary WebSocket Audio Ingest Service & Session Manager (FR-302 / EP05-S3).

Handles:
- Single-active-speaker ownership lock per room (`room:{roomId}:ingest_owner`, TTL 15s).
- Pipelined writes of incoming 16-byte binary audio frames to Redis Stream
  `room:{roomId}:audio_buffer` (`MAXLEN ~ 100`, ~10s rolling ring buffer) for failover.
- Tracking `last_received_seq` in `room:{roomId}:ingest_state` without clobbering
  `last_committed_seq` updated asynchronously by the AI pipeline (EPIC-06).
- Sending an immediate handshake `STREAM_ACK` + periodic `STREAM_ACK` every 500ms.
- Detecting external room status changes (PAUSE/END_ROOM) and automatically pausing
  after 15 minutes of continuous silence (`vad_flag == 0`, TASK-AUD-08).
"""

import asyncio
import contextlib
import json
import logging
import time
from collections.abc import Awaitable, Callable, Coroutine, Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Any, cast

import redis.asyncio as aioredis
from fastapi import WebSocket, WebSocketDisconnect
from redis.exceptions import RedisError, ResponseError

from app.core.lifecycle import WS_CLOSE_SERVICE_RESTART
from app.core.metrics import (
    METRIC_BILLING_ERRORS,
    METRIC_E2E_LATENCY,
    METRIC_MT_LATENCY,
    METRIC_STT_LATENCY,
    METRIC_TTS_LATENCY,
    get_metrics_emitter,
)
from app.integrations.appsync import AppSyncClient
from app.integrations.transcribe import (
    TranscribeClient,
    TranscribeStreamSession,
    TranscriptSegmentEvent,
)
from app.integrations.translate import TranslateClient
from app.schemas.ws_protocol import SUPPORTED_CODECS, BinaryAudioFrame
from app.services.billing_engine import RoomBillingSession
from app.services.transcript_log import (
    DEFAULT_TRANSCRIPT_LOG_TTL_SECONDS,
    TranscriptLog,
    TranscriptRecord,
    legacy_live_transcripts_key,
    transcript_log_key,
)
from app.services.translation_pipeline import RealtimeTranslationPipeline
from app.services.tts_pipeline import AI_ERROR_5XX_REDIS_KEY, RealtimeTtsPipeline
from app.ws.backfill_session import BackfillSession
from app.ws.ingest_replay import REPLAY_FRAME_INTERVAL_SECONDS, UncommittedAudioReplay
from app.ws.session_clock import SessionClock
from app.ws.speaker_presence import INGEST_ONLINE_TTL_SECONDS, ingest_online_key
from app.ws.subtitle_bus import SubtitlePublisher

logger = logging.getLogger(__name__)

MAX_CONSECUTIVE_INVALID_FRAMES = 20
MAX_CONSECUTIVE_BILLING_FLUSH_FAILURES = 3
OWNER_LOCK_TTL_SECONDS = 15
APPSYNC_MAX_CONCURRENT_PUBLISHES = 16
SHUTDOWN_BG_DRAIN_TIMEOUT_SECONDS = 2.5

WS_CLOSE_INVALID_PROTOCOL = 4400
WS_CLOSE_QUOTA_EXHAUSTED = 4402
WS_CLOSE_SILENCE_TIMEOUT = 4408
WS_CLOSE_ROOM_NOT_ACTIVE = 4409
# A newer ingest connection for the same room took over the speaker lock. Non-retryable
# on the client, otherwise two tabs would keep stealing the lock from each other.
WS_CLOSE_SUPERSEDED = 4410
WS_CLOSE_SERVICE_UNAVAILABLE = 4503

SILENCE_AUTO_PAUSE_MESSAGE = (
    "Room auto-paused after 15 minutes of silence to protect wallet balance."
)


# Amazon Transcribe ends a stream after 15s without audio and caps a stream at 4h. Only speech
# frames are forwarded, so the server closes an idle stream itself (no spurious error, no paid
# silence keep-alive) and rotates long streams; the next speech frame reopens a fresh stream.
STT_IDLE_CLOSE_SECONDS = 10.0
STT_MAX_STREAM_AGE_SECONDS = 3 * 3600 + 50 * 60
# Rotation waits for the current utterance's Final so a sentence is not split across streams,
# but is forced after this grace so the 4h provider limit is never reached.
STT_ROTATION_GRACE_SECONDS = 8 * 60
# Minimum gap between stream open attempts after a failure, so an outage is not hit per frame.
STT_REOPEN_COOLDOWN_SECONDS = 2.0
# Buffered speech older than this is not replayed on reconnect (e.g. after a long pause).
REPLAY_MAX_AGE_SECONDS = 60.0

# Compare-and-act on the speaker lock in one Redis step: a separate GET then DEL/EXPIRE
# could act on a lock a newer connection took over in between (e.g. delete its lock).
_LUA_REFRESH_OWNER_LOCK = """
local current = redis.call('GET', KEYS[1])
if not current then
  redis.call('SET', KEYS[1], ARGV[1], 'EX', ARGV[2])
  return 1
end
if current == ARGV[1] then
  redis.call('EXPIRE', KEYS[1], ARGV[2])
  return 1
end
return 0
"""
_LUA_RELEASE_OWNER_LOCK = """
if redis.call('GET', KEYS[1]) == ARGV[1] then
  return redis.call('DEL', KEYS[1])
end
return 0
"""
_LUA_COMMIT_FINAL = """
redis.call('ZREMRANGEBYSCORE', KEYS[1], ARGV[1], ARGV[1])
redis.call('ZADD', KEYS[1], ARGV[1], ARGV[2])
redis.call('EXPIRE', KEYS[1], tonumber(ARGV[4]))
-- Transition release only: old tasks still read the List (remove next release).
redis.call('RPUSH', KEYS[3], ARGV[2])
redis.call('EXPIRE', KEYS[3], tonumber(ARGV[4]))
local cur = tonumber(redis.call('HGET', KEYS[2], 'last_committed_seq') or '0') or 0
local target = tonumber(ARGV[3])
if target > cur then
  redis.call('HSET', KEYS[2], 'last_committed_seq', ARGV[3])
  redis.call('EXPIRE', KEYS[2], tonumber(ARGV[5]))
  return target
end
return cur
"""
# Stream entry IDs are server-assigned, so the cut point is found by scanning each entry's
# `seq` field. Entries arrive in seq order (lower seqs are deduplicated at ingest), so the
# first entry past the watermark marks where the uncommitted tail starts.
_LUA_TRIM_COMMITTED_FRAMES = """
local committed = tonumber(ARGV[1])
local entries = redis.call('XRANGE', KEYS[1], '-', '+')
if #entries == 0 then
  return 0
end
for _, entry in ipairs(entries) do
  local fields = entry[2]
  for i = 1, #fields, 2 do
    if fields[i] == 'seq' then
      local seq = tonumber(fields[i + 1])
      if seq ~= nil and seq > committed then
        return redis.call('XTRIM', KEYS[1], 'MINID', entry[1])
      end
      break
    end
  end
end
return redis.call('XTRIM', KEYS[1], 'MAXLEN', 0)
"""


def audio_buffer_stream_key(room_id: str) -> str:
    """Return the Redis Stream key holding the 10-second rolling audio ring buffer."""
    return f"room:{{{room_id}}}:audio_buffer"


def ingest_state_hash_key(room_id: str) -> str:
    """Return the Redis Hash key tracking sequence watermarks and speech timestamps."""
    return f"room:{{{room_id}}}:ingest_state"


def ingest_owner_lock_key(room_id: str) -> str:
    """Return the Redis key guarding single active speaker ingest per room."""
    return f"room:{{{room_id}}}:ingest_owner"


def room_config_hash_key(room_id: str) -> str:
    """Return the Redis Hash key synced by RoomService with live room status."""
    return f"room:{{{room_id}}}:state"


@dataclass(frozen=True, slots=True)
class IngestStateSnapshot:
    """Current ingest sequence watermarks for a room."""

    last_received_seq: int
    last_committed_seq: int
    # Server time of the last live frame; opens the offline gap that bounds backfill.
    last_frame_at_ms: int | None = None


@dataclass(frozen=True, slots=True)
class BufferedAudioFrame:
    """A frame read back from the Redis ring buffer, with the server time it arrived."""

    frame: BinaryAudioFrame
    received_at_ms: int | None


def _decode_buffered_frame(fields: dict[Any, Any]) -> BufferedAudioFrame:
    raw_rx = fields.get(b"rx")
    return BufferedAudioFrame(
        frame=BinaryAudioFrame(
            seq_id=int(fields[b"seq"]),
            timestamp_ms=int(fields[b"ts"]),
            codec=int(fields[b"codec"]),
            flags=int(fields[b"flags"]),
            audio_payload=bytes(fields[b"data"]),
        ),
        received_at_ms=int(raw_rx) if raw_rx is not None else None,
    )


class AudioIngestService:
    """Redis-backed audio ring buffer writer, owner lock, and sequence tracker."""

    def __init__(
        self,
        *,
        redis_client: aioredis.Redis,
        binary_redis_client: aioredis.Redis,
        stream_maxlen: int = 100,
        state_ttl_seconds: int = 3600,
        transcript_ttl_seconds: int = DEFAULT_TRANSCRIPT_LOG_TTL_SECONDS,
        owner_lock_ttl_seconds: int = OWNER_LOCK_TTL_SECONDS,
    ) -> None:
        self._redis = redis_client
        self._binary_redis = binary_redis_client
        self._stream_maxlen = stream_maxlen
        self._state_ttl_seconds = state_ttl_seconds
        self._transcript_ttl_seconds = max(60, transcript_ttl_seconds)
        self._transcript_log = TranscriptLog(
            redis_client=redis_client,
            ttl_seconds=self._transcript_ttl_seconds,
        )
        self._owner_lock_ttl_seconds = owner_lock_ttl_seconds

    @property
    def redis(self) -> aioredis.Redis:
        """Text Redis client shared with room ingest state & transcript log."""
        return self._redis

    async def claim_owner_lock(self, room_id: str, owner_id: str) -> str | None:
        """Take the room's active-speaker ingest lock, returning the previous owner if any.

        The newest connection always wins: only the authenticated room Host reaches this,
        and a Host reconnecting after a network drop must not wait for the server to notice
        the old socket is dead. The superseded session sees the change on its next refresh
        and closes itself.
        """
        previous = await self._redis.set(
            ingest_owner_lock_key(room_id),
            owner_id,
            ex=self._owner_lock_ttl_seconds,
            get=True,
        )
        return str(previous) if previous else None

    async def refresh_owner_lock(self, room_id: str, owner_id: str) -> bool:
        """Extend the lock TTL; return False only when another connection owns the lock.

        An expired lock (e.g. after a long event-loop stall) is re-taken if still free. A
        Redis error is treated as still owning, so a Redis blip never drops a live speaker.
        """
        try:
            owned = await cast(
                Any,
                self._redis.eval(
                    _LUA_REFRESH_OWNER_LOCK,
                    1,
                    ingest_owner_lock_key(room_id),
                    owner_id,
                    str(self._owner_lock_ttl_seconds),
                ),
            )
        except RedisError:
            return True
        return bool(owned)

    async def release_owner_lock(self, room_id: str, owner_id: str) -> None:
        """Release the room ingest lock only if still held by this connection."""
        with contextlib.suppress(RedisError):
            await cast(
                Any,
                self._redis.eval(
                    _LUA_RELEASE_OWNER_LOCK, 1, ingest_owner_lock_key(room_id), owner_id
                ),
            )

    async def refresh_speaker_presence(self, room_id: str, owner_id: str) -> None:
        """Mark the speaker connected for listeners and the offline auto-pause worker.

        `ingest_seen_at_ms` outlives the 5s key so the worker can tell how long the
        speaker has been gone even after a crash. Best-effort: a Redis blip only risks a
        brief false "reconnecting" banner.
        """
        state_key = ingest_state_hash_key(room_id)
        try:
            pipe = self._redis.pipeline(transaction=False)
            pipe.set(ingest_online_key(room_id), owner_id, ex=INGEST_ONLINE_TTL_SECONDS)
            pipe.hset(state_key, "ingest_seen_at_ms", str(int(time.time() * 1000)))
            pipe.expire(state_key, self._state_ttl_seconds)
            await pipe.execute()
        except RedisError as exc:
            logger.warning("Failed to refresh speaker presence for room %s: %s", room_id, exc)

    async def clear_speaker_presence(self, room_id: str, owner_id: str) -> None:
        """Drop the online key right away on disconnect, unless a newer connection owns it."""
        with contextlib.suppress(RedisError):
            await cast(
                Any,
                self._redis.eval(_LUA_RELEASE_OWNER_LOCK, 1, ingest_online_key(room_id), owner_id),
            )

    async def read_state(
        self,
        room_id: str,
        *,
        client_last_committed_seq: int = 0,
    ) -> IngestStateSnapshot:
        """Load persisted ingest sequence watermarks, merging client resume watermark."""
        state_key = ingest_state_hash_key(room_id)
        raw = await self._redis.hgetall(state_key)
        last_received = int(raw.get("last_received_seq", 0)) if raw else 0
        persisted_committed = int(raw.get("last_committed_seq", 0)) if raw else 0
        last_committed = max(persisted_committed, max(0, client_last_committed_seq))

        # Initialize or monotonically advance last_committed_seq only at handshake,
        # never on per-frame writes (which would race with EPIC-06 Final commits).
        if not raw or last_committed > persisted_committed:
            pipe = self._redis.pipeline(transaction=False)
            pipe.hset(state_key, "last_committed_seq", str(last_committed))
            pipe.expire(state_key, self._state_ttl_seconds)
            await pipe.execute()

        raw_frame_at = raw.get("last_frame_at_ms") if raw else None
        return IngestStateSnapshot(
            last_received_seq=last_received,
            last_committed_seq=last_committed,
            last_frame_at_ms=int(raw_frame_at) if raw_frame_at else None,
        )

    async def ingest_frame(
        self,
        room_id: str,
        frame: BinaryAudioFrame,
        *,
        last_received_seq: int,
    ) -> tuple[int, bool]:
        """Validate and append one binary audio frame to the Redis Stream ring buffer.

        Returns `(new_last_received_seq, accepted)`. Duplicate or replayed frames with
        `seq_id <= last_received_seq` are acknowledged idempotently without duplicate XADD.
        """
        if frame.codec not in SUPPORTED_CODECS:
            raise ValueError(f"Unsupported audio codec: {frame.codec:#x}")
        if not frame.audio_payload:
            raise ValueError("Audio frame payload cannot be empty")

        if frame.seq_id <= last_received_seq:
            return last_received_seq, False

        now_ms = int(time.time() * 1000)
        stream_key = audio_buffer_stream_key(room_id)
        state_key = ingest_state_hash_key(room_id)

        state_update: dict[
            bytes | bytearray | memoryview[int] | str | int | float,
            bytes | bytearray | memoryview[int] | str | int | float,
        ] = {
            "last_received_seq": str(frame.seq_id),
            "last_frame_at_ms": str(now_ms),
        }
        if frame.is_speech:
            state_update["last_speech_at_ms"] = str(now_ms)

        binary_pipe = self._binary_redis.pipeline(transaction=False)
        binary_pipe.xadd(
            stream_key,
            {
                b"seq": str(frame.seq_id).encode("ascii"),
                b"ts": str(frame.timestamp_ms).encode("ascii"),
                b"codec": str(frame.codec).encode("ascii"),
                b"flags": str(frame.flags).encode("ascii"),
                b"vad": b"1" if frame.is_speech else b"0",
                # Server receive time lets a replay keep the Host clock-skew estimate honest.
                b"rx": str(now_ms).encode("ascii"),
                b"data": frame.audio_payload,
            },
            maxlen=self._stream_maxlen,
            approximate=True,
        )
        binary_pipe.expire(stream_key, self._state_ttl_seconds)

        text_pipe = self._redis.pipeline(transaction=False)
        text_pipe.hset(state_key, mapping=state_update)
        text_pipe.expire(state_key, self._state_ttl_seconds)

        await asyncio.gather(binary_pipe.execute(), text_pipe.execute())
        return frame.seq_id, True

    async def record_ai_provider_5xx(self, provider: str) -> None:
        """Increment the Redis 5xx counter for an AI provider (best-effort)."""
        with contextlib.suppress(Exception):
            await self._redis.hincrby(AI_ERROR_5XX_REDIS_KEY, provider, 1)

    async def read_uncommitted_frames(
        self, room_id: str, *, after_seq: int, through_seq: int
    ) -> list[BufferedAudioFrame]:
        """Return buffered frames with `after_seq < seq <= through_seq`, oldest first.

        These were received by an earlier connection but never reached a Final, and the
        client cannot resend them (seq <= last_received_seq is deduplicated). Best-effort:
        an unreachable or malformed buffer yields what could be read, never an error.
        """
        if through_seq <= after_seq:
            return []
        try:
            entries = await self._binary_redis.xrange(audio_buffer_stream_key(room_id))
        except RedisError as exc:
            logger.warning("Cannot read audio buffer for replay in room %s: %s", room_id, exc)
            return []
        frames: list[BufferedAudioFrame] = []
        for _entry_id, fields in entries or []:
            if not fields:
                continue
            try:
                buffered = _decode_buffered_frame(fields)
            except (KeyError, ValueError):
                continue
            if after_seq < buffered.frame.seq_id <= through_seq:
                frames.append(buffered)
        frames.sort(key=lambda item: item.frame.seq_id)
        return frames

    async def read_last_committed_seq(self, room_id: str, fallback: int) -> int:
        """Fetch latest last_committed_seq (updated asynchronously by AI pipeline in EPIC-06)."""
        try:
            raw = await self._redis.hget(ingest_state_hash_key(room_id), "last_committed_seq")
        except RedisError:
            return fallback
        if raw is None:
            return fallback
        try:
            return max(fallback, int(raw))
        except ValueError:
            return fallback

    async def commit_final_segment(self, room_id: str, record: TranscriptRecord) -> int:
        """Atomically log a Final record and advance last_committed_seq, then trim audio."""
        committed = await self._advance_and_log_final(room_id, record)
        await self._trim_committed_frames(room_id, committed)
        return committed

    async def _trim_committed_frames(self, room_id: str, committed_seq: int) -> None:
        """Best-effort trim: a failure only leaves frames for the MAXLEN cap to evict."""
        if committed_seq <= 0:
            return
        try:
            await self._binary_redis.eval(
                _LUA_TRIM_COMMITTED_FRAMES,
                1,
                audio_buffer_stream_key(room_id),
                str(committed_seq),
            )
        except RedisError as exc:
            logger.debug("Cannot trim audio buffer for room %s: %s", room_id, exc)

    async def _advance_and_log_final(self, room_id: str, record: TranscriptRecord) -> int:
        """Upsert Final into transcript_log and advance last_committed_seq in one Lua script."""
        state_key = ingest_state_hash_key(room_id)
        try:
            raw = await self._redis.eval(
                _LUA_COMMIT_FINAL,
                3,
                transcript_log_key(room_id),
                state_key,
                legacy_live_transcripts_key(room_id),
                str(record.seq_start),
                record.to_json(),
                str(record.seq_end),
                str(self._transcript_ttl_seconds),
                str(self._state_ttl_seconds),
            )
            return int(raw)
        except ResponseError:
            # Fallback for Redis stubs/proxies without EVAL support.
            await self._transcript_log.upsert(room_id, record)
        except RedisError as exc:
            logger.warning("Failed to commit final segment for room %s: %s", room_id, exc)
            return await self.read_last_committed_seq(room_id, 0)

        current = await self.read_last_committed_seq(room_id, 0)
        new_seq = max(current, record.seq_end)
        if new_seq <= current:
            return current
        try:
            pipe = self._redis.pipeline(transaction=False)
            pipe.hset(state_key, "last_committed_seq", str(new_seq))
            pipe.expire(state_key, self._state_ttl_seconds)
            await pipe.execute()
        except RedisError:
            return current
        return new_seq

    async def read_cached_room_status(self, room_id: str) -> str | None:
        """Read cached live room status synced by RoomService, or None if absent/unreachable."""
        try:
            status = await self._redis.hget(room_config_hash_key(room_id), "status")
        except RedisError:
            return None
        return str(status) if status else None


def _subtitle_payload(
    *,
    room_id: str,
    source_lang: str,
    seg: TranscriptSegmentEvent,
    target_lang: str,
    translated_text: str,
    tts_audio_url: str | None,
    timing: dict[str, int | None],
) -> dict[str, object]:
    """Build the SUBTITLE_SEGMENT event shared by the text pass and the TTS follow-up."""
    return {
        "event": "SUBTITLE_SEGMENT",
        "roomId": room_id,
        "segmentId": seg.segment_id,
        "seqStart": seg.seq_start,
        "seqEnd": seg.seq_end,
        "isFinal": seg.is_final,
        "sourceLang": source_lang,
        "sourceText": seg.text,
        "targetLang": target_lang,
        "translatedText": translated_text,
        "ttsAudioUrl": tts_audio_url,
        **timing,
        "ts": seg.timestamp_ms,
    }


async def _cancel_and_wait(tasks: Iterable[asyncio.Task[None]]) -> None:
    """Cancel unfinished tasks and wait for each to unwind."""
    for task in list(tasks):
        if not task.done():
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task


async def _drain_then_cancel(tasks: Iterable[asyncio.Task[None]], *, drain_seconds: float) -> None:
    """Wait briefly for in-flight background tasks to finish before cancelling stragglers."""
    pending = {task for task in list(tasks) if not task.done()}
    if not pending:
        return
    done, still_pending = await asyncio.wait(pending, timeout=drain_seconds)
    for task in done:
        with contextlib.suppress(Exception):
            task.result()
    if still_pending:
        await _cancel_and_wait(still_pending)


class AudioIngestSession:
    """Manages one active Speaker WebSocket connection with ACK loop and silence watchdog."""

    def __init__(
        self,
        *,
        room_id: str,
        ingest_service: AudioIngestService,
        owner_id: str | None = None,
        ack_interval_seconds: float = 0.5,
        silence_timeout_seconds: float = 900.0,
        max_frame_bytes: int = 16384,
        on_silence_timeout: Callable[[], Awaitable[None]] | None = None,
        initial_last_received_seq: int = 0,
        initial_last_committed_seq: int = 0,
        initial_last_frame_at_ms: int | None = None,
        source_lang: str = "en",
        target_langs: list[str] | None = None,
        transcribe_client: TranscribeClient | None = None,
        translate_client: TranslateClient | None = None,
        appsync_client: AppSyncClient | None = None,
        subtitle_publisher: SubtitlePublisher | None = None,
        tts_pipeline: RealtimeTtsPipeline | None = None,
        session_started_at: datetime | None = None,
        billing_session: RoomBillingSession | None = None,
        billing_tick_interval_seconds: float = 1.0,
        billing_flush_interval_seconds: float = 15.0,
        on_quota_exhausted: Callable[[str], Awaitable[None]] | None = None,
        quota_grace_timeout_seconds: float = 4.0,
        stt_idle_close_seconds: float = STT_IDLE_CLOSE_SECONDS,
        stt_max_stream_age_seconds: float = STT_MAX_STREAM_AGE_SECONDS,
        stt_reopen_cooldown_seconds: float = STT_REOPEN_COOLDOWN_SECONDS,
        stt_rotation_grace_seconds: float = STT_ROTATION_GRACE_SECONDS,
        replay_max_age_seconds: float = REPLAY_MAX_AGE_SECONDS,
        replay_frame_interval_seconds: float = REPLAY_FRAME_INTERVAL_SECONDS,
        drain_utterance_timeout_seconds: float = 8.0,
        handover_close_grace_seconds: float = 5.0,
    ) -> None:
        self._room_id = room_id
        self._ingest_service = ingest_service
        self._owner_id = owner_id
        self._presence_owner = owner_id or f"session-{id(self):x}"
        self._ack_interval_seconds = max(0.05, ack_interval_seconds)
        self._silence_timeout_seconds = max(0.1, silence_timeout_seconds)
        self._max_frame_bytes = max_frame_bytes
        self._on_silence_timeout = on_silence_timeout
        self._source_lang = source_lang
        self._target_langs = list(target_langs or [])
        self._transcribe_client = transcribe_client
        self._appsync_client = appsync_client
        # Every subscriber, on this task or another, is reached through the bus publisher.
        self._subtitle_publisher = subtitle_publisher
        self._tts_pipeline = tts_pipeline
        self._billing_session = billing_session
        self._billing_tick_interval_seconds = max(0.05, billing_tick_interval_seconds)
        self._billing_flush_interval_seconds = max(0.1, billing_flush_interval_seconds)
        self._on_quota_exhausted = on_quota_exhausted
        self._quota_grace_timeout_seconds = max(0.05, quota_grace_timeout_seconds)
        self._accepting_audio = True
        self._invalid_frames = 0
        self._has_pending_speech = False
        self._final_utterance_event = asyncio.Event()
        self._final_flush_attempted = False
        self._superseded = False
        self._closing_for_quota = False
        self._uncommitted_audio_seconds = 0.0
        self._init_handover_state(drain_utterance_timeout_seconds, handover_close_grace_seconds)
        self._frame_rx_mono: dict[int, float] = {}
        self._tts_tasks: set[asyncio.Task[None]] = set()
        self._appsync_tasks: set[asyncio.Task[None]] = set()
        self._appsync_sem = asyncio.Semaphore(APPSYNC_MAX_CONCURRENT_PUBLISHES)
        self._translation_pipeline = (
            RealtimeTranslationPipeline(
                translate_client=translate_client,
                on_billed_chars=(
                    billing_session.record_mt_chars if billing_session is not None else None
                ),
                on_unbilled_chars=(
                    billing_session.record_mt_partial_chars if billing_session is not None else None
                ),
                on_mt_error=self._record_mt_5xx,
            )
            if translate_client is not None and self._target_langs
            else None
        )
        self._stt_session: TranscribeStreamSession | None = None
        self._init_stt_timing(
            stt_idle_close_seconds,
            stt_max_stream_age_seconds,
            stt_reopen_cooldown_seconds,
            stt_rotation_grace_seconds,
        )
        self._clock = SessionClock(session_started_at)
        self._replay_max_age_seconds = max(0.0, replay_max_age_seconds)
        self._replay_frame_interval_seconds = max(0.0, replay_frame_interval_seconds)
        self._replay_task: asyncio.Task[None] | None = None
        self._backfill = BackfillSession(
            room_id=room_id,
            source_lang=source_lang,
            target_langs=self._target_langs,
            redis_client=ingest_service.redis,
            transcribe_client=transcribe_client,
            translate_client=translate_client,
            subtitle_publisher=subtitle_publisher,
            clock=self._clock,
            send_json=self._send_json,
        )

        self._initial_last_frame_at_ms = initial_last_frame_at_ms
        self.last_received_seq = initial_last_received_seq
        self.last_committed_seq = initial_last_committed_seq
        self.frames_ingested = 0
        self.end_of_speech_count = 0

        self._send_lock = asyncio.Lock()
        self._last_speech_monotonic = time.monotonic()

    async def _send_json(self, websocket: WebSocket, payload: dict[str, object]) -> None:
        async with self._send_lock:
            await websocket.send_json(payload)

    def _init_stt_timing(
        self,
        stt_idle_close_seconds: float,
        stt_max_stream_age_seconds: float,
        stt_reopen_cooldown_seconds: float,
        stt_rotation_grace_seconds: float,
    ) -> None:
        self._stt_idle_close_seconds = max(0.05, stt_idle_close_seconds)
        self._stt_max_stream_age_seconds = max(0.05, stt_max_stream_age_seconds)
        self._stt_reopen_cooldown_seconds = max(0.0, stt_reopen_cooldown_seconds)
        self._stt_rotation_grace_seconds = max(0.0, stt_rotation_grace_seconds)
        self._stt_opened_monotonic = 0.0
        self._stt_last_failure_monotonic: float | None = None
        self._stt_tasks: set[asyncio.Task[None]] = set()

    def _init_handover_state(
        self,
        drain_utterance_timeout_seconds: float,
        handover_close_grace_seconds: float,
    ) -> None:
        self._handover_requested = False
        self._handover_reason = "TASK_DRAINING"
        self._handover_event = asyncio.Event()
        self._handover_billing_stopped = False
        self._billing_released = False
        self._billing_release_task: asyncio.Task[None] | None = None
        self._billing_lock = asyncio.Lock()
        self._drain_utterance_timeout_seconds = max(0.05, drain_utterance_timeout_seconds)
        self._handover_close_grace_seconds = max(0.05, handover_close_grace_seconds)

    def request_handover(self, reason: str = "TASK_DRAINING") -> None:
        """Trigger Make-Before-Break handover for this ingest session (idempotent)."""
        if self._handover_requested:
            return
        self._handover_requested = True
        self._handover_reason = reason
        self._handover_event.set()

    async def _close_ws(self, websocket: WebSocket, *, code: int, reason: str) -> None:
        async with self._send_lock:
            with contextlib.suppress(RuntimeError, WebSocketDisconnect):
                await websocket.close(code=code, reason=reason)

    async def _send_error(self, websocket: WebSocket, code: str, message: str) -> None:
        await self._send_json(websocket, {"event": "ERROR", "code": code, "message": message})

    async def _send_ack(self, websocket: WebSocket) -> None:
        self.last_committed_seq = await self._ingest_service.read_last_committed_seq(
            self._room_id,
            self.last_committed_seq,
        )
        await self._send_json(
            websocket,
            {
                "event": "STREAM_ACK",
                "lastReceivedSeq": self.last_received_seq,
                "lastCommittedSeq": self.last_committed_seq,
            },
        )

    async def _receive_loop(self, websocket: WebSocket) -> None:
        while True:
            message = await websocket.receive()
            if message.get("type") == "websocket.disconnect":
                return
            raw_bytes: bytes | None = message.get("bytes")
            if raw_bytes is not None:
                if self._accepting_audio and not await self._handle_audio_bytes(
                    websocket, raw_bytes
                ):
                    return
                continue
            raw_text: str | None = message.get("text")
            if raw_text is not None:
                await self._handle_text_control(websocket, raw_text)

    async def _handle_audio_bytes(self, websocket: WebSocket, raw_bytes: bytes) -> bool:
        """Buffer one binary frame; return False when the socket has been closed."""
        if len(raw_bytes) > self._max_frame_bytes:
            return await self._reject_invalid_frame(
                websocket,
                "FRAME_TOO_LARGE",
                f"Audio frame exceeds {self._max_frame_bytes} bytes limit",
            )
        try:
            frame = BinaryAudioFrame.from_bytes(raw_bytes)
            if frame.is_backfill:
                return await self._handle_backfill_frame(websocket, frame)
            new_seq, accepted = await self._ingest_service.ingest_frame(
                self._room_id,
                frame,
                last_received_seq=self.last_received_seq,
            )
        except ValueError as exc:
            return await self._reject_invalid_frame(websocket, "INVALID_AUDIO_FRAME", str(exc))
        except RedisError as exc:
            logger.warning(
                "Redis error while buffering audio frame for room %s: %s",
                self._room_id,
                exc,
            )
            with contextlib.suppress(Exception):
                await self._send_error(
                    websocket,
                    "AUDIO_BUFFER_UNAVAILABLE",
                    "Audio ring buffer temporarily unavailable",
                )
                await self._close_ws(
                    websocket,
                    code=WS_CLOSE_SERVICE_UNAVAILABLE,
                    reason="Audio buffer unavailable",
                )
            return False

        self._invalid_frames = 0
        self.last_received_seq = new_seq
        if not accepted:
            return True
        self.frames_ingested += 1
        self._record_frame_rx_mono(frame.seq_id)
        await self._backfill.observe_live_frame(frame.seq_id)
        self._clock.observe_frame(
            seq_id=frame.seq_id,
            host_ts_ms=frame.timestamp_ms,
            server_received_ms=int(time.time() * 1000),
        )
        if frame.is_speech:
            await self._forward_speech(websocket, frame)
        if frame.end_of_turn:
            await self._flush_stt_utterance()
        return True

    async def _handle_backfill_frame(self, websocket: WebSocket, frame: BinaryAudioFrame) -> bool:
        ok, err_code, err_msg = await self._backfill.feed_frame(frame)
        if ok or err_code is None:
            return True
        # Counted like any bad frame so a client streaming rejected backfill gets closed.
        return await self._reject_invalid_frame(
            websocket, err_code, err_msg or "Invalid backfill frame"
        )

    async def _reject_invalid_frame(self, websocket: WebSocket, code: str, message: str) -> bool:
        """Report a bad frame; close after too many in a row. Return False once closed."""
        self._invalid_frames += 1
        await self._send_error(websocket, code, message)
        if self._invalid_frames < MAX_CONSECUTIVE_INVALID_FRAMES:
            return True
        await self._close_ws(
            websocket,
            code=WS_CLOSE_INVALID_PROTOCOL,
            reason="Too many invalid frames",
        )
        return False

    async def _start_uncommitted_replay(self, websocket: WebSocket) -> None:
        """Replay speech an earlier connection buffered but never finalized (spec 03 §2.1).

        Runs in the background on its own STT stream so live audio starts right away.
        """
        if self._transcribe_client is None:
            return
        frames = await self._read_replayable_speech()
        if not frames:
            return
        logger.info(
            "Replaying %d uncommitted speech frames (seq %d..%d) for room %s",
            len(frames),
            frames[0].seq_id,
            frames[-1].seq_id,
            self._room_id,
        )
        replay = UncommittedAudioReplay(
            room_id=self._room_id,
            language_code=self._source_lang,
            transcribe_client=self._transcribe_client,
            on_segment=lambda seg: self._process_segment(websocket, seg),
            frame_interval_seconds=self._replay_frame_interval_seconds,
        )
        self._replay_task = asyncio.create_task(
            replay.run(frames), name=f"ws-ingest-replay-{self._room_id}"
        )

    async def _read_replayable_speech(self) -> list[BinaryAudioFrame]:
        """Buffered speech frames past the commit mark, minus ones too old to still matter."""
        buffered = await self._ingest_service.read_uncommitted_frames(
            self._room_id,
            after_seq=self.last_committed_seq,
            through_seq=self.last_received_seq,
        )
        # A sentence from before a long pause would surface out of context after resume.
        oldest_ms = int(time.time() * 1000) - int(self._replay_max_age_seconds * 1000)
        frames: list[BinaryAudioFrame] = []
        for item in buffered:
            if not item.frame.is_speech:
                continue
            if item.received_at_ms is not None and item.received_at_ms < oldest_ms:
                continue
            self._clock.observe_frame(
                seq_id=item.frame.seq_id,
                host_ts_ms=item.frame.timestamp_ms,
                server_received_ms=item.received_at_ms,
            )
            frames.append(item.frame)
        return frames

    async def _record_mt_5xx(self) -> None:
        await self._ingest_service.record_ai_provider_5xx("aws_translate")

    async def _forward_speech(self, websocket: WebSocket, frame: BinaryAudioFrame) -> None:
        """Send a speech frame to STT (reopening the stream if needed) and meter it."""
        self._last_speech_monotonic = time.monotonic()
        if self._stt_session is None:
            await self._maybe_reopen_stt_session(websocket)
        stt = self._stt_session
        if stt is None:
            return
        try:
            await stt.send_audio(
                frame.audio_payload,
                seq_id=frame.seq_id,
                timestamp_ms=frame.timestamp_ms,
            )
            self._uncommitted_audio_seconds += len(frame.audio_payload) / 32000.0
            self._has_pending_speech = True
            self._final_utterance_event.clear()
        except Exception as exc:
            if self._stt_session is not stt:
                logger.debug(
                    "Ignoring send_audio error on retired STT stream for room %s: %s",
                    self._room_id,
                    exc,
                )
                return
            self._uncommitted_audio_seconds = 0.0
            await self._ingest_service.record_ai_provider_5xx("aws_transcribe")
            logger.warning("STT send_audio failed for room %s: %s", self._room_id, exc)
            self._stt_session = None
            self._stt_last_failure_monotonic = time.monotonic()
            with contextlib.suppress(Exception):
                await stt.close()
            with contextlib.suppress(Exception):
                await self._send_error(
                    websocket, "STT_STREAM_ERROR", "Speech-to-text temporarily unavailable"
                )

    async def _handle_text_control(self, websocket: WebSocket, raw_text: str) -> None:
        try:
            payload = json.loads(raw_text)
        except json.JSONDecodeError:
            await self._send_error(
                websocket, "INVALID_CONTROL_FRAME", "Control frame must be valid JSON"
            )
            return

        if not isinstance(payload, dict):
            await self._send_error(
                websocket, "INVALID_CONTROL_FRAME", "Control frame must be a JSON object"
            )
            return

        control_type = str(payload.get("type") or "").upper()
        if control_type == "PING":
            await self._send_json(
                websocket,
                {
                    "event": "PONG",
                    "ts": int(time.time() * 1000),
                },
            )
            return

        if control_type == "END_OF_SPEECH":
            await self._flush_stt_utterance()
            await self._send_ack(websocket)
            return

        if control_type in ("BACKFILL_START", "BACKFILL_END"):
            await self._handle_backfill_control(websocket, control_type, payload)
            return

        await self._send_error(
            websocket,
            "UNKNOWN_CONTROL_TYPE",
            f"Unsupported control frame type: {control_type or 'missing'}",
        )

    async def _handle_backfill_control(
        self, websocket: WebSocket, control_type: str, payload: dict[str, object]
    ) -> None:
        if control_type == "BACKFILL_START":
            status = await self._ingest_service.read_cached_room_status(self._room_id)
            if status is not None and status != "ACTIVE":
                await self._send_error(
                    websocket,
                    "ROOM_NOT_ACTIVE",
                    "Backfill is only allowed while room is ACTIVE",
                )
                return
            ok, code, msg = await self._backfill.start(
                websocket,
                backfill_id=payload.get("backfillId"),
                from_seq=payload.get("fromSeq"),
                to_seq=payload.get("toSeq"),
                frame_count=payload.get("frameCount"),
            )
        else:
            ok, code, msg = await self._backfill.finish(
                websocket,
                backfill_id=payload.get("backfillId"),
            )
        if not ok and code is not None:
            await self._send_error(websocket, code, msg or "Backfill control error")

    async def _flush_stt_utterance(self) -> None:
        """Finalize the current STT utterance on explicit END_OF_SPEECH or binary end_of_turn."""
        self.end_of_speech_count += 1
        if self._stt_session is not None and self._has_pending_speech:
            try:
                await self._stt_session.flush_utterance()
            except Exception as exc:
                logger.warning(
                    "STT flush_utterance failed for room %s: %s",
                    self._room_id,
                    exc,
                )

    async def _open_stt_session(self, websocket: WebSocket) -> None:
        """Open a Transcribe stream and start its consumer task; report failures to the Host."""
        if self._transcribe_client is None:
            return
        try:
            stt_session = await self._transcribe_client.start_stream(
                room_id=self._room_id,
                language_code=self._source_lang,
            )
        except Exception as exc:
            self._stt_last_failure_monotonic = time.monotonic()
            self._uncommitted_audio_seconds = 0.0
            await self._ingest_service.record_ai_provider_5xx("aws_transcribe")
            logger.warning("Failed to start STT stream for room %s: %s", self._room_id, exc)
            with contextlib.suppress(Exception):
                await self._send_error(
                    websocket, "STT_STREAM_ERROR", "Streaming speech-to-text unavailable"
                )
            return
        self._stt_session = stt_session
        self._stt_opened_monotonic = time.monotonic()
        self._stt_last_failure_monotonic = None
        task = asyncio.create_task(
            self._stt_consume_loop(websocket, stt_session),
            name=f"ws-ingest-stt-{self._room_id}",
        )
        self._stt_tasks.add(task)
        task.add_done_callback(self._stt_tasks.discard)

    @property
    def _is_stt_in_error_cooldown(self) -> bool:
        if self._stt_last_failure_monotonic is None or self._stt_session is not None:
            return False
        return (
            time.monotonic() - self._stt_last_failure_monotonic
            < self._stt_reopen_cooldown_seconds
        )

    async def _maybe_reopen_stt_session(self, websocket: WebSocket) -> None:
        """Reopen STT for a new utterance unless a recent open attempt failed."""
        if self._transcribe_client is None or not self._accepting_audio:
            return
        last_failure = self._stt_last_failure_monotonic
        if (
            last_failure is not None
            and time.monotonic() - last_failure < self._stt_reopen_cooldown_seconds
        ):
            return
        await self._open_stt_session(websocket)

    async def _retire_stt_session(self, reason: str) -> None:
        """Gracefully end the current stream; its consumer still drains any final results."""
        retiring = self._stt_session
        if retiring is None:
            return
        self._stt_session = None
        logger.info("Closing STT stream for room %s (%s)", self._room_id, reason)
        with contextlib.suppress(Exception):
            await retiring.close()

    async def _stt_lifecycle_loop(self) -> None:
        """Close idle or aged-out streams before Amazon Transcribe terminates them with an error."""
        check_interval = min(
            1.0,
            max(0.02, self._stt_idle_close_seconds / 4.0),
            max(0.02, self._stt_max_stream_age_seconds / 4.0),
        )
        while True:
            await asyncio.sleep(check_interval)
            if self._stt_session is None:
                continue
            now = time.monotonic()
            stream_age = now - self._stt_opened_monotonic
            if now - self._last_speech_monotonic >= self._stt_idle_close_seconds:
                await self._retire_stt_session("idle")
            elif stream_age >= self._stt_max_stream_age_seconds and (
                not self._has_pending_speech
                or stream_age >= self._stt_max_stream_age_seconds + self._stt_rotation_grace_seconds
            ):
                await self._retire_stt_session("max stream age")

    async def _ack_loop(self, websocket: WebSocket) -> None:
        while True:
            await asyncio.sleep(self._ack_interval_seconds)
            if self._owner_id is not None and not await self._ingest_service.refresh_owner_lock(
                self._room_id, self._owner_id
            ):
                self._superseded = True
                self._accepting_audio = False
                if self._handover_requested:
                    logger.info(
                        "Ingest handover for room %s claimed by new connection",
                        self._room_id,
                    )
                    await self._close_ws(
                        websocket,
                        code=WS_CLOSE_SERVICE_RESTART,
                        reason="Handover completed on new connection",
                    )
                else:
                    logger.info(
                        "Ingest for room %s taken over by a newer connection",
                        self._room_id,
                    )
                    await self._close_ws(
                        websocket,
                        code=WS_CLOSE_SUPERSEDED,
                        reason="Audio ingest taken over by a newer connection",
                    )
                return
            await self._ingest_service.refresh_speaker_presence(self._room_id, self._presence_owner)
            await self._send_ack(websocket)

    async def _silence_watchdog_loop(self, websocket: WebSocket) -> None:
        check_interval = min(1.0, max(0.05, self._silence_timeout_seconds / 4.0))
        while True:
            await asyncio.sleep(check_interval)
            if self._closing_for_quota:
                await asyncio.Event().wait()

            cached_status = await self._ingest_service.read_cached_room_status(self._room_id)
            if self._closing_for_quota:
                await asyncio.Event().wait()
            if cached_status is not None and cached_status != "ACTIVE":
                await self._flush_and_wait_final_utterance()
                await self._close_ws(
                    websocket,
                    code=WS_CLOSE_ROOM_NOT_ACTIVE,
                    reason=f"Room status changed to {cached_status}",
                )
                return

            elapsed = time.monotonic() - self._last_speech_monotonic
            if elapsed >= self._silence_timeout_seconds:
                if self._on_silence_timeout is not None:
                    try:
                        await self._on_silence_timeout()
                    except Exception:
                        logger.exception(
                            "Failed to auto-pause room %s after silence timeout",
                            self._room_id,
                        )
                with contextlib.suppress(Exception):
                    await self._send_json(
                        websocket,
                        {
                            "event": "ROOM_AUTO_PAUSED",
                            "reason": "SILENCE_TIMEOUT",
                            "message": SILENCE_AUTO_PAUSE_MESSAGE,
                        },
                    )
                    await self._close_ws(
                        websocket,
                        code=WS_CLOSE_SILENCE_TIMEOUT,
                        reason="Silence timeout auto-pause",
                    )
                return

    def _schedule_tts_followup(
        self,
        websocket: WebSocket,
        seg: TranscriptSegmentEvent,
        translations: dict[str, str],
        timing: dict[str, int | None],
    ) -> None:
        """Fire-and-forget TTS synthesis so it never delays subtitle text delivery."""
        task = asyncio.create_task(
            self._tts_followup(websocket, seg, translations, timing),
            name=f"ws-ingest-tts-{self._room_id}-{seg.segment_id}",
        )
        self._tts_tasks.add(task)
        task.add_done_callback(self._tts_tasks.discard)

    def _record_frame_rx_mono(self, seq_id: int) -> None:
        self._frame_rx_mono[seq_id] = time.monotonic()
        if len(self._frame_rx_mono) > 512:
            oldest_seq = next(iter(self._frame_rx_mono))
            del self._frame_rx_mono[oldest_seq]

    def _consume_frame_rx_mono(self, seq_end: int, *, is_final: bool) -> float | None:
        rx_mono = self._frame_rx_mono.get(seq_end)
        if is_final:
            stale = [seq for seq in self._frame_rx_mono if seq <= seq_end]
            for seq in stale:
                del self._frame_rx_mono[seq]
        return rx_mono

    async def _tts_followup(
        self,
        websocket: WebSocket,
        seg: TranscriptSegmentEvent,
        translations: dict[str, str],
        timing: dict[str, int | None],
    ) -> None:
        assert self._tts_pipeline is not None
        tts_start = time.monotonic()
        try:
            tts_urls = await self._tts_pipeline.synthesize_segment(
                room_id=self._room_id,
                segment_id=seg.segment_id,
                translations=translations,
                is_final=seg.is_final,
            )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning(
                "TTS follow-up failed for room %s segment %s: %s",
                self._room_id,
                seg.segment_id,
                exc,
            )
            return
        if not tts_urls:
            return
        get_metrics_emitter().emit_latency(
            METRIC_TTS_LATENCY,
            (time.monotonic() - tts_start) * 1000,
            properties={"roomId": self._room_id},
        )

        appsync_publishes: list[Awaitable[bool]] = []
        for target_lang, audio_url in tts_urls.items():
            translated_text = translations.get(target_lang)
            if translated_text is None:
                continue
            if self._billing_session is not None:
                self._billing_session.record_tts_chars(len(translated_text))
            payload = self._build_subtitle(seg, target_lang, translated_text, audio_url, timing)
            try:
                publish = await self._deliver_subtitle(websocket, target_lang, payload)
            except Exception as exc:
                logger.warning(
                    "Failed to deliver TTS follow-up for room %s segment %s lang %s: %s",
                    self._room_id,
                    seg.segment_id,
                    target_lang,
                    exc,
                )
                return
            if publish is not None:
                appsync_publishes.append(publish)
        await self._await_appsync(appsync_publishes)

    def _build_subtitle(
        self,
        seg: TranscriptSegmentEvent,
        target_lang: str,
        translated_text: str,
        tts_audio_url: str | None,
        timing: dict[str, int | None],
    ) -> dict[str, object]:
        return _subtitle_payload(
            room_id=self._room_id,
            source_lang=self._source_lang,
            seg=seg,
            target_lang=target_lang,
            translated_text=translated_text,
            tts_audio_url=tts_audio_url,
            timing=timing,
        )

    async def _deliver_subtitle(
        self, websocket: WebSocket, target_lang: str, payload: dict[str, object]
    ) -> Awaitable[bool] | None:
        """Send to the Host and the subtitle bus; return the pending AppSync publish."""
        with contextlib.suppress(WebSocketDisconnect, RuntimeError):
            await self._send_json(websocket, payload)
        if self._subtitle_publisher is not None:
            await self._subtitle_publisher.publish_segment(self._room_id, target_lang, payload)
        if self._appsync_client is None:
            return None
        return self._appsync_client.publish_subtitle_event(
            room_id=self._room_id,
            target_lang=target_lang,
            event_type="SUBTITLE_SEGMENT",
            payload=payload,
        )

    def _schedule_appsync(self, publishes: list[Awaitable[bool]]) -> None:
        """Dispatch AppSync fan-out in the background so it never stalls STT consumption."""
        if not publishes:
            return
        task = asyncio.create_task(
            self._run_appsync_bounded(publishes),
            name=f"ws-ingest-appsync-{self._room_id}",
        )
        self._appsync_tasks.add(task)
        task.add_done_callback(self._appsync_tasks.discard)

    async def _run_appsync_bounded(self, publishes: list[Awaitable[bool]]) -> None:
        async with self._appsync_sem:
            await self._await_appsync(publishes)

    async def _await_appsync(self, publishes: list[Awaitable[bool]]) -> None:
        """Run AppSync publishes in parallel; a failed language never blocks the others."""
        if not publishes:
            return
        outcomes = await asyncio.gather(*publishes, return_exceptions=True)
        for outcome in outcomes:
            if isinstance(outcome, BaseException):
                logger.warning("AppSync fan-out failed for room %s: %s", self._room_id, outcome)

    async def _stt_consume_loop(
        self, websocket: WebSocket, stt_session: TranscribeStreamSession
    ) -> None:
        try:
            async for seg in stt_session.events():
                await self._process_segment(websocket, seg)
                # A retired stream may still drain its Final after a newer stream has started
                # an utterance; only the current stream (or none) may clear the pending flag.
                if seg.is_final and self._stt_session in (stt_session, None):
                    if self._uncommitted_audio_seconds > 0 and self._billing_session is not None:
                        self._billing_session.record_audio_seconds(
                            self._uncommitted_audio_seconds
                        )
                    self._uncommitted_audio_seconds = 0.0
                    self._has_pending_speech = False
                    self._final_utterance_event.set()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            await self._handle_stt_stream_failure(websocket, stt_session, exc)
        else:
            # The provider ended the stream cleanly; let the next speech frame open a new one.
            if self._stt_session is stt_session:
                self._stt_session = None
            if self._stt_session in (stt_session, None):
                self._has_pending_speech = False
                self._final_utterance_event.set()

    async def _handle_stt_stream_failure(
        self, websocket: WebSocket, stt_session: TranscribeStreamSession, exc: Exception
    ) -> None:
        """Discard uncommitted audio on active STT 5xx, start cooldown, and close the stream."""
        logger.warning("STT output stream interrupted for room %s: %s", self._room_id, exc)
        if self._stt_session is stt_session:
            self._uncommitted_audio_seconds = 0.0
            self._stt_session = None
            self._stt_last_failure_monotonic = time.monotonic()
            await self._ingest_service.record_ai_provider_5xx("aws_transcribe")
        with contextlib.suppress(Exception):
            await stt_session.close()
        with contextlib.suppress(Exception):
            await self._send_error(
                websocket, "STT_STREAM_ERROR", "Streaming speech-to-text stream interrupted"
            )
        if self._stt_session in (stt_session, None):
            self._has_pending_speech = False
            self._final_utterance_event.set()

    async def _process_segment(self, websocket: WebSocket, seg: TranscriptSegmentEvent) -> None:
        """Echo, translate, atomically commit Final, fan out and schedule TTS."""
        process_started_mono = time.monotonic()
        rx_mono = self._consume_frame_rx_mono(seg.seq_end, is_final=seg.is_final)
        if rx_mono is not None:
            get_metrics_emitter().emit_latency(
                METRIC_STT_LATENCY,
                (process_started_mono - rx_mono) * 1000,
                properties={"roomId": self._room_id},
            )
        start_time_ms, end_time_ms = self._clock.segment_timing(
            seq_start=seg.seq_start,
            seq_end=seg.seq_end,
            fallback_ts_ms=seg.timestamp_ms,
        )
        timing: dict[str, int | None] = {"startTimeMs": start_time_ms, "endTimeMs": end_time_ms}
        if seg.is_final:
            self._clock.forget_through(seg.seq_end)
        with contextlib.suppress(WebSocketDisconnect, RuntimeError):
            await self._send_json(
                websocket,
                {
                    "event": "SOURCE_TRANSCRIPT",
                    "segmentId": seg.segment_id,
                    "seqStart": seg.seq_start,
                    "seqEnd": seg.seq_end,
                    "isFinal": seg.is_final,
                    "sourceLang": self._source_lang,
                    "text": seg.text,
                    **timing,
                    "ts": seg.timestamp_ms,
                },
            )
        translations: dict[str, str] = {}
        if self._translation_pipeline is not None and self._target_langs:
            translations = await self._translate(self._translation_pipeline, seg)
        if seg.is_final:
            await self._commit_and_publish_final(
                websocket, seg, translations, timing, start_time_ms, end_time_ms
            )
        elif translations:
            await self._publish_translations(websocket, seg, translations, timing)
        if translations and rx_mono is not None:
            get_metrics_emitter().emit_latency(
                METRIC_E2E_LATENCY,
                (time.monotonic() - rx_mono) * 1000,
                properties={"roomId": self._room_id},
            )

    async def _commit_and_publish_final(
        self,
        websocket: WebSocket,
        seg: TranscriptSegmentEvent,
        translations: dict[str, str],
        timing: dict[str, int | None],
        start_time_ms: int | None,
        end_time_ms: int | None,
    ) -> None:
        """Persist Final record and commit seq before publishing to the bus."""
        record = TranscriptRecord(
            segment_id=seg.segment_id,
            seq_start=seg.seq_start,
            seq_end=seg.seq_end,
            source_lang=self._source_lang,
            source_text=seg.text,
            translations=translations,
            ts=seg.timestamp_ms,
            start_time_ms=start_time_ms,
            end_time_ms=end_time_ms,
        )
        committed = await self._ingest_service.commit_final_segment(self._room_id, record)
        self.last_committed_seq = max(self.last_committed_seq, committed)
        if not translations:
            return
        await self._publish_translations(websocket, seg, translations, timing)
        # TTS synthesis runs in the background so a slow/stuck provider never
        # delays subtitle text delivery or the next STT segment in this loop.
        if self._tts_pipeline is not None:
            self._schedule_tts_followup(websocket, seg, dict(translations), timing)

    async def _publish_translations(
        self,
        websocket: WebSocket,
        seg: TranscriptSegmentEvent,
        translations: dict[str, str],
        timing: dict[str, int | None],
    ) -> None:
        appsync_publishes: list[Awaitable[bool]] = []
        for target_lang, translated_text in translations.items():
            payload = self._build_subtitle(seg, target_lang, translated_text, None, timing)
            publish = await self._deliver_subtitle(websocket, target_lang, payload)
            if publish is not None:
                appsync_publishes.append(publish)
        self._schedule_appsync(appsync_publishes)

    async def _translate(
        self, pipeline: RealtimeTranslationPipeline, seg: TranscriptSegmentEvent
    ) -> dict[str, str]:
        """Translate into every target language; an MT failure yields no subtitles, not an error."""
        mt_start = time.monotonic()
        try:
            translations = await pipeline.translate_segment(
                segment_id=seg.segment_id,
                text=seg.text,
                is_final=seg.is_final,
                source_lang=self._source_lang,
                target_langs=self._target_langs,
            )
        except Exception as exc:
            logger.warning(
                "MT pipeline failed for room %s segment %s: %s",
                self._room_id,
                seg.segment_id,
                exc,
            )
            return {}
        if translations:
            get_metrics_emitter().emit_latency(
                METRIC_MT_LATENCY,
                (time.monotonic() - mt_start) * 1000,
                properties={"roomId": self._room_id},
            )
        return translations

    async def run(self, websocket: WebSocket) -> None:
        """Send initial watermark ACK and run receive, ACK, STT, and watchdog coroutines."""
        self._last_speech_monotonic = time.monotonic()
        tasks: set[asyncio.Task[None]] = set()
        try:
            # Record the offline gap before the first ACK: the client may answer that ACK
            # with BACKFILL_START right away.
            await self._backfill.open_gap(
                last_received_seq=self.last_received_seq,
                last_frame_at_ms=self._initial_last_frame_at_ms,
            )
            await self._ingest_service.refresh_speaker_presence(self._room_id, self._presence_owner)
            # Immediately synchronize sequence watermarks so reconnecting/resuming clients
            # continue monotonically above the server's persisted last_received_seq.
            await self._send_ack(websocket)
            await self._open_stt_session(websocket)
            await self._start_uncommitted_replay(websocket)
            tasks = self._start_background_tasks(websocket)
            done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in pending:
                task.cancel()
            for task in pending:
                with contextlib.suppress(asyncio.CancelledError, WebSocketDisconnect):
                    await task
            for task in done:
                task_exc = task.exception()
                if task_exc is not None and not isinstance(
                    task_exc, (WebSocketDisconnect, RuntimeError)
                ):
                    raise task_exc
        finally:
            await self._shutdown(tasks)

    def _start_background_tasks(self, websocket: WebSocket) -> set[asyncio.Task[None]]:
        loops: dict[str, Coroutine[Any, Any, None]] = {
            "recv": self._receive_loop(websocket),
            "ack": self._ack_loop(websocket),
            "watchdog": self._silence_watchdog_loop(websocket),
            "handover": self._handover_loop(websocket),
        }
        if self._transcribe_client is not None:
            loops["stt-lifecycle"] = self._stt_lifecycle_loop()
        if self._billing_session is not None:
            loops["billing"] = self._billing_loop(websocket)
        return {
            asyncio.create_task(loop, name=f"ws-ingest-{label}-{self._room_id}")
            for label, loop in loops.items()
        }

    async def _handover_loop(self, websocket: WebSocket) -> None:
        """Wait for the current utterance to finish, flush billing, and emit PREPARE_HANDOVER."""
        await self._handover_event.wait()
        if self._closing_for_quota:
            await asyncio.Event().wait()

        deadline = time.monotonic() + self._drain_utterance_timeout_seconds
        if self._has_pending_speech:
            natural_wait = min(
                self._drain_utterance_timeout_seconds * 0.75,
                max(0.05, self._drain_utterance_timeout_seconds - 1.5),
            )
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._final_utterance_event.wait(), timeout=natural_wait)
        if self._closing_for_quota:
            await asyncio.Event().wait()

        flush_budget = max(0.05, deadline - time.monotonic())
        await self._flush_and_wait_final_utterance(grace_seconds=flush_budget)
        if self._closing_for_quota:
            await asyncio.Event().wait()

        self._handover_billing_stopped = True
        await self._release_billing_once(check_room_lifecycle=False)
        with contextlib.suppress(Exception):
            await self._send_json(
                websocket,
                {
                    "event": "PREPARE_HANDOVER",
                    "resumeFromSeq": self.last_committed_seq + 1,
                    "reason": self._handover_reason,
                },
            )
        await asyncio.sleep(self._handover_close_grace_seconds)
        await self._close_ws(
            websocket,
            code=WS_CLOSE_SERVICE_RESTART,
            reason="Task draining handover complete",
        )

    async def _run_billing_release(self, *, check_room_lifecycle: bool) -> None:
        assert self._billing_session is not None
        await self._billing_session.release(check_room_lifecycle=check_room_lifecycle)

    async def _release_billing_once(self, *, check_room_lifecycle: bool) -> None:
        async with self._billing_lock:
            if self._billing_session is None:
                return
            if self._billing_release_task is None:
                self._billing_released = True
                self._billing_release_task = asyncio.create_task(
                    self._run_billing_release(check_room_lifecycle=check_room_lifecycle),
                    name=f"ws-ingest-billing-release-{self._room_id}",
                )
            release_task = self._billing_release_task
        try:
            await asyncio.shield(release_task)
        except asyncio.CancelledError:
            logger.debug(
                "WS outer scope cancelled during billing release for room %s",
                self._room_id,
            )
        except Exception:
            logger.exception("Failed to release billing session for room %s", self._room_id)

    async def _shutdown(self, tasks: set[asyncio.Task[None]]) -> None:
        """Flush pending speech before retiring STT, then stop loops, TTS, and billing."""
        self._accepting_audio = False
        # Compare-and-delete: a superseding connection already owns the key.
        await self._ingest_service.clear_speaker_presence(self._room_id, self._presence_owner)
        if not self._superseded:
            await self._flush_and_wait_final_utterance()
        await self._backfill.abort()
        await self._retire_stt_session("ingest session ended")
        if self._replay_task is not None:
            await _cancel_and_wait([self._replay_task])
        await _cancel_and_wait(self._stt_tasks)
        await _cancel_and_wait(tasks)
        await _drain_then_cancel(
            self._tts_tasks | self._appsync_tasks,
            drain_seconds=SHUTDOWN_BG_DRAIN_TIMEOUT_SECONDS,
        )
        await self._release_billing_once(
            check_room_lifecycle=not (self._superseded or self._handover_requested)
        )

    async def _broadcast_room_control(
        self,
        websocket: WebSocket,
        *,
        event_type: str,
        payload: dict[str, object],
    ) -> None:
        with contextlib.suppress(Exception):
            await self._send_json(websocket, payload)
        if self._subtitle_publisher is not None:
            await self._subtitle_publisher.publish_room_event(self._room_id, payload)
        if self._appsync_client is not None:
            with contextlib.suppress(Exception):
                await self._appsync_client.publish_subtitle_event(
                    room_id=self._room_id,
                    target_lang="*",
                    event_type=event_type,
                    payload=payload,
                )

    async def _flush_periodic_billing(self, consecutive_failures: int) -> int:
        if self._billing_session is None:
            return 0
        try:
            await self._billing_session.flush_to_db(cap_to_balance=True)
            return 0
        except Exception as exc:
            consecutive_failures += 1
            get_metrics_emitter().emit_count(
                METRIC_BILLING_ERRORS,
                1,
                properties={"roomId": self._room_id, "stage": "periodic_flush"},
            )
            logger.warning(
                "Periodic billing flush failed for room %s (attempt %d/%d): %s",
                self._room_id,
                consecutive_failures,
                MAX_CONSECUTIVE_BILLING_FLUSH_FAILURES,
                exc,
            )
            if consecutive_failures >= MAX_CONSECUTIVE_BILLING_FLUSH_FAILURES:
                raise
            return consecutive_failures

    async def _billing_loop(self, websocket: WebSocket) -> None:
        if self._billing_session is None:
            return
        last_flush = time.monotonic()
        prev_degraded = False
        consecutive_flush_failures = 0
        while True:
            await asyncio.sleep(self._billing_tick_interval_seconds)
            cached_status = await self._ingest_service.read_cached_room_status(self._room_id)
            if (
                cached_status is not None and cached_status != "ACTIVE"
            ) or self._handover_billing_stopped:
                # Stop billing ticks, but stay alive until watchdog finishes flushing the final
                # utterance and closes the socket — returning here would trigger FIRST_COMPLETED
                # in run() and cancel watchdog mid-flush.
                await asyncio.Event().wait()
            async with self._billing_lock:
                if self._handover_billing_stopped or self._billing_released:
                    tick_payload = None
                else:
                    tick_payload = await self._billing_session.tick_once(
                        pause_billing_for_ai_error=self._is_stt_in_error_cooldown
                    )
            if tick_payload is None:
                await asyncio.Event().wait()
                continue
            if tick_payload.get("warningLevel") == "QUOTA_EXHAUSTED":
                self._closing_for_quota = True
            await self._send_json(websocket, tick_payload)

            if self._billing_session.is_tts_degraded and not prev_degraded:
                prev_degraded = True
                await self._broadcast_room_control(
                    websocket,
                    event_type="GRACEFUL_DEGRADATION",
                    payload={
                        "event": "GRACEFUL_DEGRADATION",
                        "roomId": self._room_id,
                        "reason": "LOW_BALANCE",
                        "message": (
                            "Credit balance below 1 minute. "
                            "TTS audio paused; text subtitles remain active."
                        ),
                    },
                )
            elif not self._billing_session.is_tts_degraded and prev_degraded:
                prev_degraded = False

            if tick_payload.get("warningLevel") == "QUOTA_EXHAUSTED":
                await self._handle_quota_exhausted(websocket)
                return

            now_mono = time.monotonic()
            if now_mono - last_flush >= self._billing_flush_interval_seconds:
                consecutive_flush_failures = await self._flush_periodic_billing(
                    consecutive_flush_failures
                )
                last_flush = now_mono

    async def _flush_and_wait_final_utterance(self, *, grace_seconds: float | None = None) -> None:
        """Stop accepting new audio, flush pending speech to STT, and wait for the Final."""
        if self._final_flush_attempted:
            return
        self._final_flush_attempted = True
        self._accepting_audio = False
        wait_timeout = (
            self._quota_grace_timeout_seconds
            if grace_seconds is None
            else max(0.05, grace_seconds)
        )
        if self._stt_session is not None and self._has_pending_speech:
            with contextlib.suppress(Exception):
                await self._stt_session.flush_utterance()
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(
                    self._final_utterance_event.wait(),
                    timeout=wait_timeout,
                )

    async def _handle_quota_exhausted(self, websocket: WebSocket) -> None:
        if self._billing_session is None:
            return
        self._closing_for_quota = True
        await self._flush_and_wait_final_utterance()
        await self._billing_session.flush_to_db(cap_to_balance=True, final=True)
        reason = self._billing_session.exhausted_reason or "ZERO_CREDITS"
        if self._on_quota_exhausted is not None:
            try:
                await self._on_quota_exhausted(reason)
            except Exception:
                logger.exception("on_quota_exhausted callback failed for room %s", self._room_id)
        message = (
            "FREE plan session reached the 15-minute duration limit and was closed safely."
            if reason == "DURATION_LIMIT"
            else "Credit balance exhausted (0.00 Cr). Room closed safely."
        )
        await self._broadcast_room_control(
            websocket,
            event_type="QUOTA_EXHAUSTED",
            payload={
                "event": "QUOTA_EXHAUSTED",
                "roomId": self._room_id,
                "reason": reason,
                "message": message,
            },
        )
        await self._close_ws(websocket, code=WS_CLOSE_QUOTA_EXHAUSTED, reason=message[:120])
