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
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime

import redis.asyncio as aioredis
from fastapi import WebSocket, WebSocketDisconnect
from redis.exceptions import RedisError

from app.integrations.appsync import AppSyncClient
from app.integrations.transcribe import (
    TranscribeClient,
    TranscribeStreamSession,
    TranscriptSegmentEvent,
)
from app.integrations.translate import TranslateClient
from app.schemas.ws_protocol import SUPPORTED_CODECS, BinaryAudioFrame
from app.services.billing_engine import RoomBillingSession
from app.services.live_transcript_store import LiveTranscriptRecord, LiveTranscriptStore
from app.services.translation_pipeline import RealtimeTranslationPipeline
from app.services.tts_pipeline import RealtimeTtsPipeline
from app.ws.session_clock import SessionClock
from app.ws.subtitle_hub import RoomSubtitleHub

logger = logging.getLogger(__name__)

MAX_CONSECUTIVE_INVALID_FRAMES = 20
OWNER_LOCK_TTL_SECONDS = 15

WS_CLOSE_INVALID_PROTOCOL = 4400
WS_CLOSE_QUOTA_EXHAUSTED = 4402
WS_CLOSE_SILENCE_TIMEOUT = 4408
WS_CLOSE_ROOM_NOT_ACTIVE = 4409
WS_CLOSE_SERVICE_UNAVAILABLE = 4503

SILENCE_AUTO_PAUSE_MESSAGE = (
    "Phòng họp đã tự động tạm dừng do không phát hiện tiếng nói trong 15 phút "
    "để bảo vệ số dư ví."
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


def audio_buffer_stream_key(room_id: str) -> str:
    """Return the Redis Stream key holding the 10-second rolling audio ring buffer."""
    return f"room:{room_id}:audio_buffer"


def ingest_state_hash_key(room_id: str) -> str:
    """Return the Redis Hash key tracking sequence watermarks and speech timestamps."""
    return f"room:{room_id}:ingest_state"


def ingest_owner_lock_key(room_id: str) -> str:
    """Return the Redis key guarding single active speaker ingest per room."""
    return f"room:{room_id}:ingest_owner"


def room_config_hash_key(room_id: str) -> str:
    """Return the Redis Hash key synced by RoomService with live room status."""
    return f"room:{room_id}:state"


@dataclass(frozen=True, slots=True)
class IngestStateSnapshot:
    """Current ingest sequence watermarks for a room."""

    last_received_seq: int
    last_committed_seq: int


class AudioIngestService:
    """Redis-backed audio ring buffer writer, owner lock, and sequence tracker."""

    def __init__(
        self,
        *,
        redis_client: aioredis.Redis,
        binary_redis_client: aioredis.Redis,
        stream_maxlen: int = 100,
        state_ttl_seconds: int = 3600,
        owner_lock_ttl_seconds: int = OWNER_LOCK_TTL_SECONDS,
    ) -> None:
        self._redis = redis_client
        self._binary_redis = binary_redis_client
        self._stream_maxlen = stream_maxlen
        self._state_ttl_seconds = state_ttl_seconds
        self._owner_lock_ttl_seconds = owner_lock_ttl_seconds

    async def acquire_owner_lock(self, room_id: str, owner_id: str) -> bool:
        """Acquire exclusive active-speaker ingest lock for a room."""
        acquired = await self._redis.set(
            ingest_owner_lock_key(room_id),
            owner_id,
            ex=self._owner_lock_ttl_seconds,
            nx=True,
        )
        return bool(acquired)

    async def refresh_owner_lock(self, room_id: str, owner_id: str) -> bool:
        """Extend the room ingest lock TTL if still owned by this connection."""
        key = ingest_owner_lock_key(room_id)
        try:
            current = await self._redis.get(key)
            if current != owner_id:
                return False
            await self._redis.expire(key, self._owner_lock_ttl_seconds)
            return True
        except RedisError:
            return False

    async def release_owner_lock(self, room_id: str, owner_id: str) -> None:
        """Release the room ingest lock only if still held by this connection."""
        key = ingest_owner_lock_key(room_id)
        with contextlib.suppress(RedisError):
            current = await self._redis.get(key)
            if current == owner_id:
                await self._redis.delete(key)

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

        return IngestStateSnapshot(
            last_received_seq=last_received,
            last_committed_seq=last_committed,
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

    async def commit_segment(self, room_id: str, seq_end: int) -> int:
        """Advance last_committed_seq monotonically when an STT segment reaches Final."""
        current = await self.read_last_committed_seq(room_id, 0)
        new_seq = max(current, seq_end)
        if new_seq <= current:
            return current
        state_key = ingest_state_hash_key(room_id)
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
        source_lang: str = "en",
        target_langs: list[str] | None = None,
        transcribe_client: TranscribeClient | None = None,
        translate_client: TranslateClient | None = None,
        live_transcript_store: LiveTranscriptStore | None = None,
        appsync_client: AppSyncClient | None = None,
        subtitle_hub: RoomSubtitleHub | None = None,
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
    ) -> None:
        self._room_id = room_id
        self._ingest_service = ingest_service
        self._owner_id = owner_id
        self._ack_interval_seconds = max(0.05, ack_interval_seconds)
        self._silence_timeout_seconds = max(0.1, silence_timeout_seconds)
        self._max_frame_bytes = max_frame_bytes
        self._on_silence_timeout = on_silence_timeout
        self._source_lang = source_lang
        self._target_langs = list(target_langs or [])
        self._transcribe_client = transcribe_client
        self._live_transcript_store = live_transcript_store
        self._appsync_client = appsync_client
        self._subtitle_hub = subtitle_hub
        self._tts_pipeline = tts_pipeline
        self._billing_session = billing_session
        self._billing_tick_interval_seconds = max(0.05, billing_tick_interval_seconds)
        self._billing_flush_interval_seconds = max(0.1, billing_flush_interval_seconds)
        self._on_quota_exhausted = on_quota_exhausted
        self._quota_grace_timeout_seconds = max(0.05, quota_grace_timeout_seconds)
        self._accepting_audio = True
        self._has_pending_speech = False
        self._final_utterance_event = asyncio.Event()
        self._tts_tasks: set[asyncio.Task[None]] = set()
        self._translation_pipeline = (
            RealtimeTranslationPipeline(
                translate_client=translate_client,
                on_billed_chars=(
                    billing_session.record_mt_chars if billing_session is not None else None
                ),
            )
            if translate_client is not None and self._target_langs
            else None
        )
        self._stt_session: TranscribeStreamSession | None = None
        self._stt_idle_close_seconds = max(0.05, stt_idle_close_seconds)
        self._stt_max_stream_age_seconds = max(0.05, stt_max_stream_age_seconds)
        self._stt_reopen_cooldown_seconds = max(0.0, stt_reopen_cooldown_seconds)
        self._stt_rotation_grace_seconds = max(0.0, stt_rotation_grace_seconds)
        self._stt_opened_monotonic = 0.0
        self._stt_last_failure_monotonic: float | None = None
        self._stt_tasks: set[asyncio.Task[None]] = set()
        self._clock = SessionClock(session_started_at)

        self.last_received_seq = initial_last_received_seq
        self.last_committed_seq = initial_last_committed_seq
        self.frames_ingested = 0
        self.end_of_speech_count = 0

        self._send_lock = asyncio.Lock()
        self._last_speech_monotonic = time.monotonic()

    async def _send_json(self, websocket: WebSocket, payload: dict[str, object]) -> None:
        async with self._send_lock:
            await websocket.send_json(payload)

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
        invalid_frames = 0
        while True:
            message = await websocket.receive()
            msg_type = message.get("type")
            if msg_type == "websocket.disconnect":
                return

            raw_bytes: bytes | None = message.get("bytes")
            if raw_bytes is not None:
                if not self._accepting_audio:
                    continue
                if len(raw_bytes) > self._max_frame_bytes:
                    invalid_frames += 1
                    await self._send_json(
                        websocket,
                        {
                            "event": "ERROR",
                            "code": "FRAME_TOO_LARGE",
                            "message": f"Audio frame exceeds {self._max_frame_bytes} bytes limit",
                        },
                    )
                    if invalid_frames >= MAX_CONSECUTIVE_INVALID_FRAMES:
                        await websocket.close(
                            code=WS_CLOSE_INVALID_PROTOCOL,
                            reason="Too many invalid frames",
                        )
                        return
                    continue

                try:
                    frame = BinaryAudioFrame.from_bytes(raw_bytes)
                    new_seq, accepted = await self._ingest_service.ingest_frame(
                        self._room_id,
                        frame,
                        last_received_seq=self.last_received_seq,
                    )
                except ValueError as exc:
                    invalid_frames += 1
                    await self._send_json(
                        websocket,
                        {
                            "event": "ERROR",
                            "code": "INVALID_AUDIO_FRAME",
                            "message": str(exc),
                        },
                    )
                    if invalid_frames >= MAX_CONSECUTIVE_INVALID_FRAMES:
                        await websocket.close(
                            code=WS_CLOSE_INVALID_PROTOCOL,
                            reason="Too many invalid frames",
                        )
                        return
                    continue
                except RedisError as exc:
                    logger.warning(
                        "Redis error while buffering audio frame for room %s: %s",
                        self._room_id,
                        exc,
                    )
                    with contextlib.suppress(Exception):
                        await self._send_json(
                            websocket,
                            {
                                "event": "ERROR",
                                "code": "AUDIO_BUFFER_UNAVAILABLE",
                                "message": "Audio ring buffer temporarily unavailable",
                            },
                        )
                        await websocket.close(
                            code=WS_CLOSE_SERVICE_UNAVAILABLE,
                            reason="Audio buffer unavailable",
                        )
                    return

                invalid_frames = 0
                self.last_received_seq = new_seq
                if accepted:
                    self.frames_ingested += 1
                    self._clock.observe_frame(
                        seq_id=frame.seq_id,
                        host_ts_ms=frame.timestamp_ms,
                        server_received_ms=int(time.time() * 1000),
                    )
                    if frame.is_speech:
                        self._last_speech_monotonic = time.monotonic()
                        if self._stt_session is None:
                            await self._maybe_reopen_stt_session(websocket)
                        if self._stt_session is not None:
                            try:
                                await self._stt_session.send_audio(
                                    frame.audio_payload,
                                    seq_id=frame.seq_id,
                                    timestamp_ms=frame.timestamp_ms,
                                )
                                if self._billing_session is not None:
                                    self._billing_session.record_audio_seconds(
                                        len(frame.audio_payload) / 32000.0
                                    )
                                self._has_pending_speech = True
                                self._final_utterance_event.clear()
                            except Exception as exc:
                                logger.warning(
                                    "STT send_audio failed for room %s: %s",
                                    self._room_id,
                                    exc,
                                )
                                failed_session = self._stt_session
                                self._stt_session = None
                                self._stt_last_failure_monotonic = time.monotonic()
                                with contextlib.suppress(Exception):
                                    await failed_session.close()
                                with contextlib.suppress(Exception):
                                    await self._send_json(
                                        websocket,
                                        {
                                            "event": "ERROR",
                                            "code": "STT_STREAM_ERROR",
                                            "message": "Speech-to-text temporarily unavailable",
                                        },
                                    )
                continue

            raw_text: str | None = message.get("text")
            if raw_text is not None:
                await self._handle_text_control(websocket, raw_text)

    async def _handle_text_control(self, websocket: WebSocket, raw_text: str) -> None:
        try:
            payload = json.loads(raw_text)
        except json.JSONDecodeError:
            await self._send_json(
                websocket,
                {
                    "event": "ERROR",
                    "code": "INVALID_CONTROL_FRAME",
                    "message": "Control frame must be valid JSON",
                },
            )
            return

        if not isinstance(payload, dict):
            await self._send_json(
                websocket,
                {
                    "event": "ERROR",
                    "code": "INVALID_CONTROL_FRAME",
                    "message": "Control frame must be a JSON object",
                },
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
            self.end_of_speech_count += 1
            if self._stt_session is not None:
                try:
                    await self._stt_session.flush_utterance()
                except Exception as exc:
                    logger.warning(
                        "STT flush_utterance failed for room %s: %s",
                        self._room_id,
                        exc,
                    )
            await self._send_ack(websocket)
            return

        await self._send_json(
            websocket,
            {
                "event": "ERROR",
                "code": "UNKNOWN_CONTROL_TYPE",
                "message": f"Unsupported control frame type: {control_type or 'missing'}",
            },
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
            logger.warning("Failed to start STT stream for room %s: %s", self._room_id, exc)
            with contextlib.suppress(Exception):
                await self._send_json(
                    websocket,
                    {
                        "event": "ERROR",
                        "code": "STT_STREAM_ERROR",
                        "message": "Streaming speech-to-text unavailable",
                    },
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
                or stream_age
                >= self._stt_max_stream_age_seconds + self._stt_rotation_grace_seconds
            ):
                await self._retire_stt_session("max stream age")

    async def _ack_loop(self, websocket: WebSocket) -> None:
        while True:
            await asyncio.sleep(self._ack_interval_seconds)
            if self._owner_id is not None:
                await self._ingest_service.refresh_owner_lock(self._room_id, self._owner_id)
            await self._send_ack(websocket)

    async def _silence_watchdog_loop(self, websocket: WebSocket) -> None:
        check_interval = min(1.0, max(0.05, self._silence_timeout_seconds / 4.0))
        while True:
            await asyncio.sleep(check_interval)

            cached_status = await self._ingest_service.read_cached_room_status(self._room_id)
            if cached_status is not None and cached_status != "ACTIVE":
                with contextlib.suppress(Exception):
                    await websocket.close(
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
                    await websocket.close(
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

    async def _tts_followup(
        self,
        websocket: WebSocket,
        seg: TranscriptSegmentEvent,
        translations: dict[str, str],
        timing: dict[str, int | None],
    ) -> None:
        assert self._tts_pipeline is not None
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

        appsync_tasks = []
        for target_lang, audio_url in tts_urls.items():
            translated_text = translations.get(target_lang)
            if translated_text is None:
                continue
            if self._billing_session is not None:
                self._billing_session.record_tts_chars(len(translated_text))
            subtitle_payload: dict[str, object] = {
                "event": "SUBTITLE_SEGMENT",
                "roomId": self._room_id,
                "segmentId": seg.segment_id,
                "seqStart": seg.seq_start,
                "seqEnd": seg.seq_end,
                "isFinal": seg.is_final,
                "sourceLang": self._source_lang,
                "sourceText": seg.text,
                "targetLang": target_lang,
                "translatedText": translated_text,
                "ttsAudioUrl": audio_url,
                **timing,
                "ts": seg.timestamp_ms,
            }
            try:
                await self._send_json(websocket, subtitle_payload)
            except Exception as exc:
                logger.warning(
                    "Failed to deliver TTS follow-up for room %s segment %s lang %s: %s",
                    self._room_id,
                    seg.segment_id,
                    target_lang,
                    exc,
                )
                return
            if self._subtitle_hub is not None:
                await self._subtitle_hub.publish(self._room_id, target_lang, subtitle_payload)
            if self._appsync_client is not None:
                appsync_tasks.append(
                    self._appsync_client.publish_subtitle_event(
                        room_id=self._room_id,
                        target_lang=target_lang,
                        event_type="SUBTITLE_SEGMENT",
                        payload=subtitle_payload,
                    )
                )
        if appsync_tasks:
            outcomes = await asyncio.gather(*appsync_tasks, return_exceptions=True)
            for outcome in outcomes:
                if isinstance(outcome, BaseException):
                    logger.warning(
                        "AppSync fan-out failed for room %s: %s",
                        self._room_id,
                        outcome,
                    )

    async def _stt_consume_loop(
        self, websocket: WebSocket, stt_session: TranscribeStreamSession
    ) -> None:
        try:
            async for seg in stt_session.events():
                start_time_ms, end_time_ms = self._clock.segment_timing(
                    seq_start=seg.seq_start,
                    seq_end=seg.seq_end,
                    fallback_ts_ms=seg.timestamp_ms,
                )
                timing: dict[str, int | None] = {
                    "startTimeMs": start_time_ms,
                    "endTimeMs": end_time_ms,
                }
                if seg.is_final:
                    self._clock.forget_through(seg.seq_end)
                    self.last_committed_seq = await self._ingest_service.commit_segment(
                        self._room_id,
                        seg.seq_end,
                    )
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
                    try:
                        translations = await self._translation_pipeline.translate_segment(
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
                        translations = {}
                    appsync_tasks = []
                    for target_lang, translated_text in translations.items():
                        subtitle_payload: dict[str, object] = {
                            "event": "SUBTITLE_SEGMENT",
                            "roomId": self._room_id,
                            "segmentId": seg.segment_id,
                            "seqStart": seg.seq_start,
                            "seqEnd": seg.seq_end,
                            "isFinal": seg.is_final,
                            "sourceLang": self._source_lang,
                            "sourceText": seg.text,
                            "targetLang": target_lang,
                            "translatedText": translated_text,
                            "ttsAudioUrl": None,
                            **timing,
                            "ts": seg.timestamp_ms,
                        }
                        await self._send_json(websocket, subtitle_payload)
                        if self._subtitle_hub is not None:
                            await self._subtitle_hub.publish(
                                self._room_id,
                                target_lang,
                                subtitle_payload,
                            )
                        if self._appsync_client is not None:
                            appsync_tasks.append(
                                self._appsync_client.publish_subtitle_event(
                                    room_id=self._room_id,
                                    target_lang=target_lang,
                                    event_type="SUBTITLE_SEGMENT",
                                    payload=subtitle_payload,
                                )
                            )
                    if appsync_tasks:
                        outcomes = await asyncio.gather(*appsync_tasks, return_exceptions=True)
                        for outcome in outcomes:
                            if isinstance(outcome, BaseException):
                                logger.warning(
                                    "AppSync fan-out failed for room %s: %s",
                                    self._room_id,
                                    outcome,
                                )
                    # TTS synthesis runs in the background so a slow/stuck provider never
                    # delays subtitle text delivery or the next STT segment in this loop.
                    if self._tts_pipeline is not None and translations and seg.is_final:
                        self._schedule_tts_followup(websocket, seg, dict(translations), timing)
                if seg.is_final and self._live_transcript_store is not None:
                    await self._live_transcript_store.append_final_segment(
                        self._room_id,
                        LiveTranscriptRecord(
                            segment_id=seg.segment_id,
                            seq_start=seg.seq_start,
                            seq_end=seg.seq_end,
                            source_lang=self._source_lang,
                            source_text=seg.text,
                            translations=translations,
                            ts=seg.timestamp_ms,
                            start_time_ms=start_time_ms,
                            end_time_ms=end_time_ms,
                        ),
                    )
                # A retired stream may still drain its Final after a newer stream has started
                # an utterance; only the current stream (or none) may clear the pending flag.
                if seg.is_final and self._stt_session in (stt_session, None):
                    self._has_pending_speech = False
                    self._final_utterance_event.set()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("STT output stream interrupted for room %s: %s", self._room_id, exc)
            if self._stt_session is stt_session:
                self._stt_session = None
                self._stt_last_failure_monotonic = time.monotonic()
            with contextlib.suppress(Exception):
                await stt_session.close()
            with contextlib.suppress(Exception):
                await self._send_json(
                    websocket,
                    {
                        "event": "ERROR",
                        "code": "STT_STREAM_ERROR",
                        "message": "Streaming speech-to-text stream interrupted",
                    },
                )
        else:
            # The provider ended the stream cleanly; let the next speech frame open a new one.
            if self._stt_session is stt_session:
                self._stt_session = None

    async def run(self, websocket: WebSocket) -> None:
        """Send initial watermark ACK and run receive, ACK, STT, and watchdog coroutines."""
        self._last_speech_monotonic = time.monotonic()
        # Immediately synchronize sequence watermarks so reconnecting/resuming clients
        # continue monotonically above the server's persisted last_received_seq.
        await self._send_ack(websocket)

        await self._open_stt_session(websocket)

        receive_task = asyncio.create_task(
            self._receive_loop(websocket),
            name=f"ws-ingest-recv-{self._room_id}",
        )
        ack_task = asyncio.create_task(
            self._ack_loop(websocket),
            name=f"ws-ingest-ack-{self._room_id}",
        )
        watchdog_task = asyncio.create_task(
            self._silence_watchdog_loop(websocket),
            name=f"ws-ingest-watchdog-{self._room_id}",
        )
        tasks = {receive_task, ack_task, watchdog_task}
        if self._transcribe_client is not None:
            tasks.add(
                asyncio.create_task(
                    self._stt_lifecycle_loop(),
                    name=f"ws-ingest-stt-lifecycle-{self._room_id}",
                )
            )
        if self._billing_session is not None:
            tasks.add(
                asyncio.create_task(
                    self._billing_loop(websocket),
                    name=f"ws-ingest-billing-{self._room_id}",
                )
            )
        try:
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
            self._accepting_audio = False
            await self._retire_stt_session("ingest session ended")
            for stt_task in list(self._stt_tasks):
                if not stt_task.done():
                    stt_task.cancel()
                    with contextlib.suppress(asyncio.CancelledError):
                        await stt_task
            for task in tasks:
                if not task.done():
                    task.cancel()
                    with contextlib.suppress(asyncio.CancelledError):
                        await task
            for tts_task in list(self._tts_tasks):
                if not tts_task.done():
                    tts_task.cancel()
                    with contextlib.suppress(asyncio.CancelledError):
                        await tts_task
            if self._billing_session is not None:
                try:
                    await asyncio.shield(self._billing_session.release())
                except asyncio.CancelledError:
                    logger.debug(
                        "WS outer scope cancelled during billing release for room %s",
                        self._room_id,
                    )
                except Exception:
                    logger.exception(
                        "Failed to release billing session for room %s",
                        self._room_id,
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
        if self._subtitle_hub is not None:
            await self._subtitle_hub.broadcast_room(self._room_id, payload)
        if self._appsync_client is not None:
            with contextlib.suppress(Exception):
                await self._appsync_client.publish_subtitle_event(
                    room_id=self._room_id,
                    target_lang="*",
                    event_type=event_type,
                    payload=payload,
                )

    async def _billing_loop(self, websocket: WebSocket) -> None:
        if self._billing_session is None:
            return
        last_flush = time.monotonic()
        prev_degraded = False
        while True:
            await asyncio.sleep(self._billing_tick_interval_seconds)
            cached_status = await self._ingest_service.read_cached_room_status(self._room_id)
            if cached_status is not None and cached_status != "ACTIVE":
                return
            tick_payload = await self._billing_session.tick_once()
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
                            "Số dư Credit dưới 1 phút. Hệ thống tự động tạm tắt giọng nói TTS "
                            "và giữ phụ đề văn bản."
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
                await self._billing_session.flush_to_db(cap_to_balance=True)
                last_flush = now_mono

    async def _handle_quota_exhausted(self, websocket: WebSocket) -> None:
        if self._billing_session is None:
            return
        self._accepting_audio = False
        if self._stt_session is not None and self._has_pending_speech:
            with contextlib.suppress(Exception):
                await self._stt_session.flush_utterance()
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(
                    self._final_utterance_event.wait(),
                    timeout=self._quota_grace_timeout_seconds,
                )
        await self._billing_session.flush_to_db(cap_to_balance=True, final=True)
        reason = self._billing_session.exhausted_reason or "ZERO_CREDITS"
        if self._on_quota_exhausted is not None:
            try:
                await self._on_quota_exhausted(reason)
            except Exception:
                logger.exception("on_quota_exhausted callback failed for room %s", self._room_id)
        message = (
            "Phiên dịch gói FREE đã đạt giới hạn 15 phút và được đóng an toàn."
            if reason == "DURATION_LIMIT"
            else "Số dư Credit đã hết (0.00 Cr). Phòng họp đã được đóng an toàn."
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
        with contextlib.suppress(Exception):
            await websocket.close(code=WS_CLOSE_QUOTA_EXHAUSTED, reason=message[:120])
