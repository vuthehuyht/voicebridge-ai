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

import redis.asyncio as aioredis
from fastapi import WebSocket, WebSocketDisconnect
from redis.exceptions import RedisError

from app.schemas.ws_protocol import SUPPORTED_CODECS, BinaryAudioFrame

logger = logging.getLogger(__name__)

MAX_CONSECUTIVE_INVALID_FRAMES = 20
OWNER_LOCK_TTL_SECONDS = 15

WS_CLOSE_INVALID_PROTOCOL = 4400
WS_CLOSE_SILENCE_TIMEOUT = 4408
WS_CLOSE_ROOM_NOT_ACTIVE = 4409
WS_CLOSE_SERVICE_UNAVAILABLE = 4503

SILENCE_AUTO_PAUSE_MESSAGE = (
    "Phòng họp đã tự động tạm dừng do không phát hiện tiếng nói trong 15 phút "
    "để bảo vệ số dư ví."
)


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
    return f"room:{room_id}:config"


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
    ) -> None:
        self._room_id = room_id
        self._ingest_service = ingest_service
        self._owner_id = owner_id
        self._ack_interval_seconds = max(0.05, ack_interval_seconds)
        self._silence_timeout_seconds = max(0.1, silence_timeout_seconds)
        self._max_frame_bytes = max_frame_bytes
        self._on_silence_timeout = on_silence_timeout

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
                if frame.is_speech:
                    self._last_speech_monotonic = time.monotonic()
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

    async def run(self, websocket: WebSocket) -> None:
        """Send initial watermark ACK and run receive, ACK, and watchdog coroutines."""
        self._last_speech_monotonic = time.monotonic()
        # Immediately synchronize sequence watermarks so reconnecting/resuming clients
        # continue monotonically above the server's persisted last_received_seq.
        await self._send_ack(websocket)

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
        try:
            done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in pending:
                task.cancel()
            for task in pending:
                with contextlib.suppress(asyncio.CancelledError, WebSocketDisconnect):
                    await task
            for task in done:
                exc = task.exception()
                if exc is not None and not isinstance(exc, (WebSocketDisconnect, RuntimeError)):
                    raise exc
        finally:
            for task in tasks:
                if not task.done():
                    task.cancel()
                    with contextlib.suppress(asyncio.CancelledError):
                        await task
