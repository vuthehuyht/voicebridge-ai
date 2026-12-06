"""In-Process Async Pub/Sub Hub for Realtime Subtitle Fan-out (FR-401 / FR-403).

Broadcasts `SUBTITLE_SEGMENT` payloads to connected Listener/Host WebSocket subscribers
on `/ws/v1/rooms/{roomId}/subscribe` and supports instant language switching.
"""

from __future__ import annotations

import asyncio
import contextlib
import random
from dataclasses import dataclass, field

DEFAULT_MAX_CONNECTIONS_PER_LISTENER = 2


@dataclass(eq=False)
class SubtitleSubscriber:
    """Represents one active WebSocket subscriber watching a single target language."""

    room_id: str
    lang: str
    listener_id: str | None = None
    queue: asyncio.Queue[dict[str, object]] = field(
        default_factory=lambda: asyncio.Queue(maxsize=256)
    )
    # Set by `RoomSubtitleHub.request_close`; the WebSocket handler closes with this code.
    close_code: int | None = None
    close_reason: str = ""
    close_delay_seconds: float = 0.0
    close_requested: asyncio.Event = field(default_factory=asyncio.Event)

    def request_close(self, code: int, reason: str, *, delay_seconds: float = 0.0) -> None:
        """Ask the owning WebSocket handler to close; the first request wins."""
        if self.close_requested.is_set():
            return
        self.close_code = code
        self.close_reason = reason
        self.close_delay_seconds = max(0.0, delay_seconds)
        self.close_requested.set()


class RoomSubtitleHub:
    """In-memory pub/sub hub partitioned by `room_id` and `target_lang`."""

    def __init__(
        self,
        *,
        max_connections_per_listener: int = DEFAULT_MAX_CONNECTIONS_PER_LISTENER,
    ) -> None:
        if max_connections_per_listener < 1:
            raise ValueError("max_connections_per_listener must be >= 1")
        self._rooms: dict[str, set[SubtitleSubscriber]] = {}
        self._max_connections_per_listener = max_connections_per_listener

    def count_listener_connections(self, room_id: str, listener_id: str) -> int:
        """Count active WebSocket subscriptions for `listener_id` in `room_id`."""
        subs = self._rooms.get(room_id)
        if not subs:
            return 0
        return sum(1 for sub in subs if sub.listener_id == listener_id)

    def subscribe(
        self,
        room_id: str,
        lang: str,
        *,
        listener_id: str | None = None,
    ) -> SubtitleSubscriber:
        sub = SubtitleSubscriber(room_id=room_id, lang=lang, listener_id=listener_id)
        self._rooms.setdefault(room_id, set()).add(sub)
        return sub

    def try_subscribe(
        self,
        room_id: str,
        lang: str,
        *,
        listener_id: str | None = None,
    ) -> SubtitleSubscriber | None:
        """Register a subscriber unless `listener_id` is already at the per-listener cap."""
        if (
            listener_id is not None
            and self.count_listener_connections(room_id, listener_id)
            >= self._max_connections_per_listener
        ):
            return None
        return self.subscribe(room_id, lang, listener_id=listener_id)

    def switch_lang(self, subscriber: SubtitleSubscriber, next_lang: str) -> None:
        """Switch subscriber language in place without dropping the WebSocket."""
        subscriber.lang = next_lang

    def unsubscribe(self, room_id: str, subscriber: SubtitleSubscriber) -> None:
        subs = self._rooms.get(room_id)
        if not subs:
            return
        subs.discard(subscriber)
        if not subs:
            self._rooms.pop(room_id, None)

    def room_ids(self) -> list[str]:
        """Rooms that currently have at least one local subscriber."""
        return list(self._rooms)

    def close_room(self, room_id: str, code: int, reason: str) -> int:
        """Ask every local subscriber of `room_id` to close with `code`."""
        subs = list(self._rooms.get(room_id, ()))
        for sub in subs:
            sub.request_close(code, reason)
        return len(subs)

    def close_all(self, code: int, reason: str, *, spread_seconds: float = 0.0) -> int:
        """Ask every local subscriber of every room to close with `code`.

        `spread_seconds` gives each socket a random close delay in `[0, spread_seconds]`, so
        clients that reconnect right away do not all hit the API in the same instant.
        """
        closed = 0
        for room_id in self.room_ids():
            for sub in list(self._rooms.get(room_id, ())):
                delay = random.uniform(0.0, spread_seconds) if spread_seconds > 0 else 0.0  # noqa: S311 - jitter, not security
                sub.request_close(code, reason, delay_seconds=delay)
                closed += 1
        return closed

    async def publish(self, room_id: str, target_lang: str, payload: dict[str, object]) -> int:
        """Fan out `payload` to all subscribers in `room_id` watching `target_lang`."""
        subs = self._rooms.get(room_id)
        if not subs:
            return 0
        delivered = 0
        for sub in list(subs):
            if sub.lang != target_lang:
                continue
            if self._enqueue(sub, payload):
                delivered += 1
        return delivered

    async def broadcast_room(self, room_id: str, payload: dict[str, object]) -> int:
        """Broadcast a room-wide control/status payload to every subscriber regardless of lang."""
        subs = self._rooms.get(room_id)
        if not subs:
            return 0
        delivered = 0
        for sub in list(subs):
            if self._enqueue(sub, payload):
                delivered += 1
        return delivered

    @staticmethod
    def _is_droppable_partial(payload: dict[str, object]) -> bool:
        return payload.get("isFinal") is False

    @classmethod
    def _enqueue(cls, sub: SubtitleSubscriber, payload: dict[str, object]) -> bool:
        if sub.queue.full():
            if not cls._evict_oldest_partial(sub.queue):
                if cls._is_droppable_partial(payload):
                    return False
                with contextlib.suppress(asyncio.QueueEmpty):
                    sub.queue.get_nowait()
                    sub.queue.task_done()
        try:
            sub.queue.put_nowait(payload)
            return True
        except asyncio.QueueFull:
            return False

    @classmethod
    def _evict_oldest_partial(cls, queue: asyncio.Queue[dict[str, object]]) -> bool:
        """Remove the oldest droppable Partial from a full queue, preserving Finals/controls."""
        buffered: list[dict[str, object]] = []
        removed = 0
        evicted = False
        while not queue.empty():
            item = queue.get_nowait()
            removed += 1
            if not evicted and cls._is_droppable_partial(item):
                evicted = True
                continue
            buffered.append(item)
        for item in buffered:
            queue.put_nowait(item)
        # Mark removals done only after re-queueing the survivors: the unfinished count must
        # never touch zero mid-shuffle, or a pending `queue.join()` (drain before close)
        # would wake while Finals are still queued.
        for _ in range(removed):
            queue.task_done()
        return evicted


_subtitle_hub: RoomSubtitleHub | None = None


def get_subtitle_hub() -> RoomSubtitleHub:
    """Retrieve the singleton RoomSubtitleHub."""
    global _subtitle_hub
    if _subtitle_hub is None:
        _subtitle_hub = RoomSubtitleHub()
    return _subtitle_hub


def reset_subtitle_hub() -> None:
    """Reset the singleton RoomSubtitleHub for isolated pytest runs."""
    global _subtitle_hub
    _subtitle_hub = RoomSubtitleHub()
