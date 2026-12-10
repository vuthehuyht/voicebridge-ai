"""Speaker online/offline detection for listeners (spec 03 §2.6.5).

The ingest session keeps `room:{roomId}:ingest_online` alive (TTL 5s, refreshed on every 500ms
STREAM_ACK tick), so the key simply expires when the ingest task crashes or the Host's network
drops. Every ECS task runs one `SpeakerStatusWatcher` that polls the key for the rooms its own
listeners are subscribed to and pushes `SPEAKER_STATUS` to them on each change. Polling locally
(instead of the ingest session publishing) is what keeps the banner correct after a crash,
when nobody is left to announce the disconnect.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from typing import Literal

import redis.asyncio as aioredis
from redis.exceptions import RedisError

from app.ws.backfill_gaps import room_state_key
from app.ws.subtitle_hub import RoomSubtitleHub

logger = logging.getLogger(__name__)

INGEST_ONLINE_TTL_SECONDS = 5
SPEAKER_STATUS_POLL_SECONDS = 1.0
# Unchanged status is re-sent this often: a sub-second ingest reconnect can slip between two
# polls, leaving a listener that subscribed in that window with a stale RECONNECTING banner.
SPEAKER_STATUS_REFRESH_SECONDS = 15.0

SpeakerStatus = Literal["ONLINE", "RECONNECTING"]


def ingest_online_key(room_id: str) -> str:
    """Redis key (room hash tag) present while a Speaker ingest WebSocket is connected."""
    return f"room:{{{room_id}}}:ingest_online"


def speaker_status_from(room_status: object, online: object) -> SpeakerStatus:
    """RECONNECTING only while the room is ACTIVE and no ingest socket holds the key.

    A PAUSED/ENDED room has no speaker by design, so it never shows the reconnect banner.
    """
    return "RECONNECTING" if room_status == "ACTIVE" and not online else "ONLINE"


async def read_speaker_status(redis_client: aioredis.Redis, room_id: str) -> SpeakerStatus:
    """Current speaker status of one room (see `speaker_status_from`)."""
    pipe = redis_client.pipeline(transaction=False)
    pipe.exists(ingest_online_key(room_id))
    pipe.hget(room_state_key(room_id), "status")
    online, status = await pipe.execute()
    return speaker_status_from(status, online)


class SpeakerStatusWatcher:
    """Per-task poller that tells local subscribers when their room's speaker drops or returns."""

    def __init__(
        self,
        *,
        redis_client: aioredis.Redis,
        hub: RoomSubtitleHub,
        interval_seconds: float = SPEAKER_STATUS_POLL_SECONDS,
        refresh_seconds: float = SPEAKER_STATUS_REFRESH_SECONDS,
    ) -> None:
        self._redis = redis_client
        self._hub = hub
        self._interval_seconds = max(0.05, interval_seconds)
        self._refresh_seconds = refresh_seconds
        # room_id -> (last status sent, monotonic time it was sent)
        self._last: dict[str, tuple[SpeakerStatus, float]] = {}
        self._task: asyncio.Task[None] | None = None

    async def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._run(), name="speaker-status-watcher")

    async def stop(self) -> None:
        task, self._task = self._task, None
        if task is not None:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task

    async def _run(self) -> None:
        while True:
            await asyncio.sleep(self._interval_seconds)
            try:
                await self.poll_once()
            except Exception as exc:  # keep polling: one bad tick must not stop the banner
                logger.warning("Speaker status poll failed: %s", exc)

    async def poll_once(self) -> None:
        room_ids = self._hub.room_ids()
        for gone in set(self._last) - set(room_ids):
            del self._last[gone]
        for room_id in room_ids:
            try:
                status = await read_speaker_status(self._redis, room_id)
            except RedisError as exc:
                logger.warning("Speaker status read failed for room %s: %s", room_id, exc)
                continue
            now = time.monotonic()
            last = self._last.get(room_id)
            if last is not None and last[0] == status and now - last[1] < self._refresh_seconds:
                continue
            # The first observation is broadcast too: a listener that subscribed just before
            # a change may hold a stale status from its SUBSCRIBED frame.
            self._last[room_id] = (status, now)
            await self._hub.broadcast_room(
                room_id, {"event": "SPEAKER_STATUS", "roomId": room_id, "status": status}
            )


_watcher: SpeakerStatusWatcher | None = None


async def start_speaker_status_watcher(
    redis_client: aioredis.Redis, hub: RoomSubtitleHub
) -> SpeakerStatusWatcher:
    """Start the task-wide watcher (FastAPI lifespan, outside `ENV=test`)."""
    global _watcher
    if _watcher is None:
        _watcher = SpeakerStatusWatcher(redis_client=redis_client, hub=hub)
        await _watcher.start()
    return _watcher


async def stop_speaker_status_watcher() -> None:
    """Stop the watcher during shutdown."""
    global _watcher
    watcher, _watcher = _watcher, None
    if watcher is not None:
        await watcher.stop()
