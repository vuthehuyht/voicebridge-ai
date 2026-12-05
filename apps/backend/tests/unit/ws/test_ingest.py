"""Unit tests for audio ingest endpoint helpers (app.ws.v1.ingest)."""

from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import fakeredis.aioredis
import pytest

from app.ws.v1.ingest import _prior_duration_seconds, _start_billing_session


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


async def test_start_billing_session_releases_billing_on_initialize_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from unittest.mock import AsyncMock

    from app.services.billing_engine import RoomBillingSession
    from app.services.entitlement_guard import PlanEntitlements
    from app.services.wallet_service import wallet_active_rooms_key, wallet_seed_floor_key

    async def _failing_seed(self: RoomBillingSession) -> None:
        raise RuntimeError("DB failure during wallet seed")

    monkeypatch.setattr(RoomBillingSession, "_seed_redis_wallet_from_db", _failing_seed)
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    # Seed floor > 0 so ensure_initialized returns False (after SADD to active_rooms)
    # and triggers _seed_redis_wallet_from_db().
    await redis.set(wallet_seed_floor_key("host-1"), "5")

    ctx = SimpleNamespace(
        room=SimpleNamespace(id="rm-init-fail", mode="BROADCAST", target_languages=["en-US"]),
        entitlements=PlanEntitlements(
            max_concurrent_rooms=1,
            max_listeners=10,
            max_target_languages=1,
            max_room_duration_minutes=15,
            allow_tts=False,
            allow_duplex=False,
            allow_auto_topup=False,
            allow_auto_degrade_tts=False,
            allow_listener_download=False,
            allow_ai_summary=False,
            allow_custom_vocabulary=False,
            allow_vat_invoice=False,
        ),
        wallet=None,
        prior_duration_seconds=0,
    )
    with pytest.raises(RuntimeError, match="DB failure during wallet seed"):
        await _start_billing_session(
            ctx,  # type: ignore[arg-type]
            "host-1",
            redis,
            AsyncMock(),
        )
    assert await redis.sismember(wallet_active_rooms_key("host-1"), "rm-init-fail") == 0
    await redis.aclose()
