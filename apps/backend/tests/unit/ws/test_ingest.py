"""Unit tests for audio ingest endpoint helpers (app.ws.v1.ingest)."""

from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import fakeredis.aioredis

from app.ws.v1.ingest import _prior_duration_seconds


def _room(
    *,
    total_duration_sec: int | None = 0,
    started_at: datetime | None = None,
) -> Any:
    return SimpleNamespace(
        id="room-1",
        total_duration_sec=total_duration_sec,
        started_at=started_at,
    )


async def test_prior_duration_adds_live_segment_from_redis_marker() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    await redis.hset("room:{room-1}:state", "segmentStartedAt", "1000.0")

    result = await _prior_duration_seconds(redis, _room(total_duration_sec=60), now=1030.9)

    assert result == 90


async def test_prior_duration_falls_back_to_room_started_at_without_marker() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    started = datetime(2026, 1, 1, 0, 0, 0)  # naive values are treated as UTC

    result = await _prior_duration_seconds(
        redis,
        _room(total_duration_sec=None, started_at=started),
        now=datetime(2026, 1, 1, 0, 2, 0, tzinfo=UTC).timestamp(),
    )

    assert result == 120


async def test_prior_duration_ignores_unparseable_marker_and_never_goes_negative() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    await redis.hset("room:{room-1}:state", "segmentStartedAt", "not-a-number")
    started = datetime(2026, 1, 1, tzinfo=UTC)

    result = await _prior_duration_seconds(
        redis,
        _room(total_duration_sec=15, started_at=started),
        now=started.timestamp() - 5,
    )

    assert result == 15


async def test_prior_duration_without_any_segment_start_returns_stored_total() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)

    assert await _prior_duration_seconds(redis, _room(total_duration_sec=42), now=1e9) == 42
