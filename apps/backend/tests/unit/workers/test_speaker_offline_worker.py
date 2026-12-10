"""Unit tests for SpeakerOfflineWorker (app.workers.speaker_offline_worker, spec 03 §2.6.5)."""

from __future__ import annotations

import time
from decimal import Decimal

import fakeredis.aioredis
import pytest
from redis.exceptions import RedisError
from tests.conftest import TestSessionFactory

from app.models.plan import Subscription
from app.models.room import Room
from app.models.user import User
from app.models.wallet import Wallet
from app.repositories.plan_repository import PlanRepository
from app.workers.speaker_offline_worker import (
    SPEAKER_OFFLINE_LOCK_KEY,
    SpeakerOfflineWorker,
    _parse_ms,
)
from app.ws.audio_ingest import ingest_state_hash_key
from app.ws.backfill_gaps import room_state_key
from app.ws.speaker_presence import ingest_online_key

NOW_MS = int(time.time() * 1000)
THRESHOLD_MS = 900_000


async def _seed_active_rooms(host_id: str, room_ids: list[str]) -> None:
    async with TestSessionFactory() as session:
        plan_repo = PlanRepository(session)
        await plan_repo.seed_default_catalog()
        plan = await plan_repo.get_plan_by_code("PRO")
        assert plan is not None
        session.add(User(id=host_id, email=f"{host_id}@example.com", role="HOST"))
        await session.flush()
        session.add_all(
            [
                Subscription(
                    host_id=host_id,
                    plan_id=plan.id,
                    status="ACTIVE",
                    payment_provider="SYSTEM",
                    cancel_at_period_end=False,
                ),
                Wallet(host_id=host_id, promo_credits=Decimal("500.00")),
                *(
                    Room(
                        id=room_id,
                        host_id=host_id,
                        title=room_id,
                        source_language="vi-VN",
                        target_languages=["en-US"],
                        status="ACTIVE",
                        host_token_hash=f"hash-{room_id}",
                    )
                    for room_id in room_ids
                ),
            ]
        )
        await session.commit()


async def _status(room_id: str) -> str:
    async with TestSessionFactory() as session:
        room = await session.get(Room, room_id)
        assert room is not None
        return room.status


async def test_pauses_only_rooms_whose_speaker_stayed_offline_past_the_threshold() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    gone, recent, online, never, no_ref = (
        "so-gone",
        "so-recent",
        "so-online",
        "so-never",
        "so-noref",
    )
    await _seed_active_rooms("so-host", [gone, recent, online, never, no_ref])
    old_ms = NOW_MS - THRESHOLD_MS - 1_000
    # Seen long ago; the segment started even earlier.
    await redis.hset(ingest_state_hash_key(gone), "ingest_seen_at_ms", str(old_ms))
    await redis.hset(room_state_key(gone), "segmentStartedAt", str((old_ms - 5_000) / 1000))
    # Seen long ago but RESUMEd recently: the fresh segment start wins.
    await redis.hset(ingest_state_hash_key(recent), "ingest_seen_at_ms", str(old_ms))
    await redis.hset(room_state_key(recent), "segmentStartedAt", str((NOW_MS - 60_000) / 1000))
    # Old marker, but the online key says the speaker is connected right now.
    await redis.hset(ingest_state_hash_key(online), "ingest_seen_at_ms", str(old_ms))
    await redis.set(ingest_online_key(online), "owner")
    # Started long ago and the speaker never connected.
    await redis.hset(room_state_key(never), "segmentStartedAt", str(old_ms / 1000))

    summary = await SpeakerOfflineWorker(TestSessionFactory, redis).run_once(now_ms=NOW_MS)

    assert summary.paused == 2
    assert summary.scanned >= 5
    assert await _status(gone) == "PAUSED"
    assert await _status(never) == "PAUSED"
    for room_id in (recent, online, no_ref):
        assert await _status(room_id) == "ACTIVE"
    assert await redis.hget(room_state_key(gone), "pausedAtMs") is not None
    # The lock is kept for the whole interval so other tasks skip this cycle.
    assert await redis.ttl(SPEAKER_OFFLINE_LOCK_KEY) > 0
    again = await SpeakerOfflineWorker(TestSessionFactory, redis).run_once(now_ms=NOW_MS)
    assert again.skipped_lock_held is True
    await redis.aclose()


async def test_a_room_paused_by_the_host_meanwhile_is_skipped_without_error() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    await _seed_active_rooms("so-host-race", ["so-race"])
    worker = SpeakerOfflineWorker(TestSessionFactory, redis)
    async with TestSessionFactory() as session:
        room = await session.get(Room, "so-race")
        assert room is not None
        room.status = "PAUSED"
        await session.commit()

    assert await worker._pause_room("so-race", "so-host-race") is False
    assert await worker._pause_room("so-race", "so-missing-host") is False
    await redis.aclose()


async def test_a_speaker_who_reconnected_after_the_scan_is_not_paused() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    await _seed_active_rooms("so-host-back", ["so-back"])
    await redis.set(ingest_online_key("so-back"), "owner")

    assert await SpeakerOfflineWorker(TestSessionFactory, redis)._pause_room(
        "so-back", "so-host-back"
    ) is False
    assert await _status("so-back") == "ACTIVE"
    await redis.aclose()


async def test_one_failing_room_does_not_stop_the_scan(monkeypatch: pytest.MonkeyPatch) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    await _seed_active_rooms("so-host-err", ["so-err-a", "so-err-b"])
    old_s = str((NOW_MS - THRESHOLD_MS - 1_000) / 1000)
    for room_id in ("so-err-a", "so-err-b"):
        await redis.hset(room_state_key(room_id), "segmentStartedAt", old_s)
    worker = SpeakerOfflineWorker(TestSessionFactory, redis)
    real_pause = worker._pause_room

    async def _flaky(room_id: str, host_id: str) -> bool:
        if room_id == "so-err-a":
            raise RuntimeError("db down")
        return await real_pause(room_id, host_id)

    monkeypatch.setattr(worker, "_pause_room", _flaky)

    summary = await worker.run_once(now_ms=NOW_MS)

    assert summary.paused >= 1
    assert await _status("so-err-a") == "ACTIVE"
    assert await _status("so-err-b") == "PAUSED"
    await redis.aclose()


async def test_offline_check_treats_a_redis_error_as_unknown() -> None:
    class _BrokenPipe:
        def exists(self, *_: object) -> None: ...
        def hget(self, *_: object) -> None: ...

        async def execute(self) -> list[object]:
            raise RedisError("down")

    class _BrokenRedis:
        def pipeline(self, **_: object) -> _BrokenPipe:
            return _BrokenPipe()

    worker = SpeakerOfflineWorker(TestSessionFactory, _BrokenRedis())  # type: ignore[arg-type]

    assert await worker._offline_since_ms(["a", "b"]) == [None, None]


async def test_scan_is_skipped_while_another_task_holds_the_lock() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    await redis.set(SPEAKER_OFFLINE_LOCK_KEY, "other-task")

    summary = await SpeakerOfflineWorker(TestSessionFactory, redis).run_once(now_ms=NOW_MS)

    assert summary.skipped_lock_held is True
    assert await redis.get(SPEAKER_OFFLINE_LOCK_KEY) == "other-task"
    await redis.aclose()


def test_parse_ms_handles_seconds_and_garbage() -> None:
    assert _parse_ms(None) is None
    assert _parse_ms("abc") is None
    assert _parse_ms("1700000000.5", scale=1000.0) == 1_700_000_000_500
    assert _parse_ms("42") == 42
