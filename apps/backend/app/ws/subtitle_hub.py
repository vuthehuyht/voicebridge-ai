"""In-Process Async Pub/Sub Hub for Realtime Subtitle Fan-out (FR-401 / FR-403).

Broadcasts `SUBTITLE_SEGMENT` payloads to connected Listener/Host WebSocket subscribers
on `/ws/v1/rooms/{roomId}/subscribe` and supports instant language switching.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field


@dataclass(eq=False)
class SubtitleSubscriber:
    """Represents one active WebSocket subscriber watching a single target language."""

    room_id: str
    lang: str
    queue: asyncio.Queue[dict[str, object]] = field(
        default_factory=lambda: asyncio.Queue(maxsize=256)
    )


class RoomSubtitleHub:
    """In-memory pub/sub hub partitioned by `room_id` and `target_lang`."""

    def __init__(self) -> None:
        self._rooms: dict[str, set[SubtitleSubscriber]] = {}

    def subscribe(self, room_id: str, lang: str) -> SubtitleSubscriber:
        sub = SubtitleSubscriber(room_id=room_id, lang=lang)
        self._rooms.setdefault(room_id, set()).add(sub)
        return sub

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
    def _enqueue(sub: SubtitleSubscriber, payload: dict[str, object]) -> bool:
        if sub.queue.full():
            try:
                sub.queue.get_nowait()
            except asyncio.QueueEmpty:
                pass
        try:
            sub.queue.put_nowait(payload)
            return True
        except asyncio.QueueFull:
            return False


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
