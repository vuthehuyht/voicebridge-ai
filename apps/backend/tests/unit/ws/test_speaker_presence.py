"""Unit tests for speaker online/offline detection (app.ws.speaker_presence, spec 03 §2.6.5)."""

from __future__ import annotations

import asyncio
from typing import Any

import fakeredis.aioredis
from redis.exceptions import RedisError

from app.ws import speaker_presence
from app.ws.backfill_gaps import room_state_key
from app.ws.speaker_presence import (
    SpeakerStatusWatcher,
    ingest_online_key,
    read_speaker_status,
    start_speaker_status_watcher,
    stop_speaker_status_watcher,
)
from app.ws.subtitle_hub import RoomSubtitleHub, SubtitleSubscriber


def _drain(sub: SubtitleSubscriber) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    while not sub.queue.empty():
        items.append(sub.queue.get_nowait())
    return items


def test_ingest_online_key_uses_room_hash_tag() -> None:
    assert ingest_online_key("r1") == "room:{r1}:ingest_online"


async def test_read_speaker_status_is_reconnecting_only_for_active_rooms_without_ingest() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)

    # Unknown room state: no banner.
    assert await read_speaker_status(redis, "r1") == "ONLINE"
    await redis.hset(room_state_key("r1"), "status", "ACTIVE")
    assert await read_speaker_status(redis, "r1") == "RECONNECTING"
    await redis.set(ingest_online_key("r1"), "owner")
    assert await read_speaker_status(redis, "r1") == "ONLINE"
    await redis.delete(ingest_online_key("r1"))
    await redis.hset(room_state_key("r1"), "status", "PAUSED")
    assert await read_speaker_status(redis, "r1") == "ONLINE"
    await redis.aclose()


async def test_watcher_broadcasts_first_sight_and_changes_only() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    hub = RoomSubtitleHub()
    sub = hub.subscribe("r1", "en-US")
    watcher = SpeakerStatusWatcher(redis_client=redis, hub=hub)
    await redis.hset(room_state_key("r1"), "status", "ACTIVE")
    await redis.set(ingest_online_key("r1"), "owner")

    await watcher.poll_once()
    await watcher.poll_once()
    await redis.delete(ingest_online_key("r1"))
    await watcher.poll_once()

    assert [m["status"] for m in _drain(sub)] == ["ONLINE", "RECONNECTING"]
    await redis.aclose()


async def test_watcher_resends_an_unchanged_status_after_the_refresh_period() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    hub = RoomSubtitleHub()
    sub = hub.subscribe("r1", "en-US")
    watcher = SpeakerStatusWatcher(redis_client=redis, hub=hub, refresh_seconds=0.0)

    await watcher.poll_once()
    await watcher.poll_once()

    # A listener stuck on a stale RECONNECTING from SUBSCRIBED gets corrected.
    assert [m["status"] for m in _drain(sub)] == ["ONLINE", "ONLINE"]
    await redis.aclose()


async def test_watcher_forgets_rooms_without_local_subscribers() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    hub = RoomSubtitleHub()
    sub = hub.subscribe("r1", "en-US")
    watcher = SpeakerStatusWatcher(redis_client=redis, hub=hub)
    await watcher.poll_once()
    hub.unsubscribe("r1", sub)

    await watcher.poll_once()
    again = hub.subscribe("r1", "en-US")
    await watcher.poll_once()

    # Re-subscribing re-announces the status instead of trusting stale memory.
    assert _drain(again) == [{"event": "SPEAKER_STATUS", "roomId": "r1", "status": "ONLINE"}]
    await redis.aclose()


async def test_watcher_skips_a_room_on_redis_error() -> None:
    class _BrokenPipe:
        def exists(self, *_: object) -> None: ...
        def hget(self, *_: object) -> None: ...

        async def execute(self) -> list[object]:
            raise RedisError("down")

    class _BrokenRedis:
        def pipeline(self, **_: object) -> _BrokenPipe:
            return _BrokenPipe()

    hub = RoomSubtitleHub()
    sub = hub.subscribe("r1", "en-US")
    watcher = SpeakerStatusWatcher(redis_client=_BrokenRedis(), hub=hub)  # type: ignore[arg-type]

    await watcher.poll_once()

    assert sub.queue.empty()


async def test_watcher_loop_runs_and_stops() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    hub = RoomSubtitleHub()
    sub = hub.subscribe("r1", "en-US")
    watcher = SpeakerStatusWatcher(redis_client=redis, hub=hub, interval_seconds=0.05)

    await watcher.start()
    await asyncio.sleep(0.15)
    await watcher.stop()

    assert _drain(sub)[0]["event"] == "SPEAKER_STATUS"
    await redis.aclose()


async def test_module_singleton_start_and_stop() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    hub = RoomSubtitleHub()

    first = await start_speaker_status_watcher(redis, hub)
    second = await start_speaker_status_watcher(redis, hub)
    assert first is second
    await stop_speaker_status_watcher()
    assert speaker_presence._watcher is None
    await stop_speaker_status_watcher()
    await redis.aclose()
