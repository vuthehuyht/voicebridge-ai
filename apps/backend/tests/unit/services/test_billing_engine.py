"""Unit tests for EPIC-07 Per-Second Credit Metering, Redis Deduction & ACID Flush."""

from __future__ import annotations

import time
from decimal import Decimal

import fakeredis.aioredis
import pytest
from sqlalchemy import select
from tests.conftest import TestSessionFactory

from app.core.config import BillingConfig
from app.models.plan import CreditLedger
from app.models.room import Room, UsageLedger
from app.models.user import User
from app.models.wallet import Wallet
from app.repositories.wallet_repository import WalletRepository
from app.services.billing_engine import (
    RedisWalletLedger,
    RoomBillingSession,
    RoomUsageAccumulator,
    compute_usage_cost,
    write_room_usage_credit_ledger,
)
from app.services.wallet_service import WalletService, wallet_active_rooms_key, wallet_redis_key


async def _seed_host_and_room(
    *,
    host_id: str = "host-bill-1",
    room_id: str = "rm-bill-1",
    promo: Decimal = Decimal("5.00"),
    plan: Decimal = Decimal("10.00"),
    topup: Decimal = Decimal("20.00"),
    status: str = "ACTIVE",
) -> None:
    async with TestSessionFactory() as db:
        user = User(
            id=host_id,
            email=f"{host_id}@example.com",
            role="HOST",
            status="ACTIVE",
        )
        wallet = Wallet(
            host_id=host_id,
            promo_credits=promo,
            plan_credits=plan,
            topup_credits=topup,
        )
        room = Room(
            id=room_id,
            host_id=host_id,
            room_code="777-888",
            title="Billing Test Room",
            mode="BROADCAST",
            source_language="vi-VN",
            target_languages=["en-US"],
            host_token_hash="test_hash",
            max_listeners=100,
            status=status,
        )
        db.add_all([user, wallet, room])
        await db.commit()


def test_accumulator_per_second_formula_and_subcent_carry_over() -> None:
    pricing = BillingConfig()
    acc = RoomUsageAccumulator(
        pricing=pricing,
        baseline_burn_rate_per_min=Decimal("6.90"),
        monotonic_now=100.0,
    )

    # 30 ticks of 0.1s speech (3.0s -> 5.5 * 3 / 60 = 0.275 Cr): 0.27 Cr deducted, 0.005 carry
    for i in range(30):
        acc.record_audio_seconds(Decimal("0.1"))
        deductible, burn = acc.consume_tick_delta(
            active_listeners=0,
            monotonic_now=101.0 + i,
        )
        assert deductible >= Decimal("0.00")
        assert burn > Decimal("0.00")

    assert acc.session_credits_used == Decimal("0.28")
    popped = acc.pop_flush_snapshot(final=True, monotonic_now=130.0)
    assert popped is not None
    snap, credits_to_flush, final_carry = popped
    assert snap.audio_seconds == Decimal("3.00")
    assert credits_to_flush == Decimal("0.28")
    assert final_carry == Decimal("0.01")
    cost = compute_usage_cost(snap, pricing)
    assert cost.credits_rounded == Decimal("0.28")
    assert cost.total_cost_usd > Decimal("0")


def test_accumulator_burn_rate_falls_back_during_warmup_and_silence() -> None:
    pricing = BillingConfig()
    acc = RoomUsageAccumulator(
        pricing=pricing,
        baseline_burn_rate_per_min=Decimal("13.80"),
        monotonic_now=10.0,
    )
    # Warmup (< 15s) returns baseline even with small usage
    acc.record_audio_seconds(Decimal("0.1"))
    _, burn_warmup = acc.consume_tick_delta(active_listeners=0, monotonic_now=15.0)
    assert burn_warmup == Decimal("13.80")

    # After >30s with zero recent usage, falls back to baseline instead of 0.00
    _, burn_silent = acc.consume_tick_delta(active_listeners=0, monotonic_now=50.0)
    assert burn_silent == Decimal("13.80")


@pytest.mark.asyncio
async def test_redis_wallet_ledger_deducts_promo_plan_topup_and_shares_across_rooms() -> None:
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    ledger = RedisWalletLedger(redis_client)

    await ledger.ensure_initialized(
        host_id="h1",
        room_id="r1",
        promo=Decimal("1.00"),
        plan=Decimal("2.00"),
        topup=Decimal("5.00"),
    )
    # Second concurrent room must not reset live deductions of first room
    s1 = await ledger.deduct_atomic("h1", Decimal("1.50"))
    assert (s1.promo, s1.plan, s1.topup, s1.total) == (
        Decimal("0.00"),
        Decimal("1.50"),
        Decimal("5.00"),
        Decimal("6.50"),
    )
    await ledger.ensure_initialized(
        host_id="h1",
        room_id="r2",
        promo=Decimal("99.00"),
        plan=Decimal("99.00"),
        topup=Decimal("99.00"),
    )
    s2 = await ledger.read_state("h1")
    assert s2 is not None and s2.total == Decimal("6.50")

    # Over-deduction clamps at 0.00 without negative buckets
    s3 = await ledger.deduct_atomic("h1", Decimal("20.00"))
    assert (s3.promo, s3.plan, s3.topup, s3.total) == (
        Decimal("0.00"),
        Decimal("0.00"),
        Decimal("0.00"),
        Decimal("0.00"),
    )

    # Releasing r1 keeps wallet in Redis while r2 is still active
    await ledger.release_room("h1", "r1")
    assert await redis_client.exists(wallet_redis_key("h1")) == 1
    assert await redis_client.scard(wallet_active_rooms_key("h1")) == 1

    # Releasing last room r2 cleans up Redis wallet keys
    await ledger.release_room("h1", "r2")
    assert await redis_client.exists(wallet_redis_key("h1")) == 0
    await redis_client.aclose()


@pytest.mark.asyncio
async def test_billing_session_ticks_flushes_acid_and_writes_matching_credit_ledger() -> None:
    await _seed_host_and_room(
        host_id="host-acid",
        room_id="rm-acid",
        promo=Decimal("0.50"),
        plan=Decimal("2.00"),
        topup=Decimal("50.00"),
    )
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    # Seed 1 live listener (within 45s) and 1 stale listener (>45s ago)
    now_ts = time.time()
    await redis_client.zadd(
        "room:rm-acid:listeners",
        {"lst-live": now_ts - 5, "lst-stale": now_ts - 120},
    )

    session = RoomBillingSession(
        room_id="rm-acid",
        host_id="host-acid",
        redis_client=redis_client,
        session_factory=TestSessionFactory,
        baseline_burn_rate_per_min=Decimal("6.90"),
    )
    await session.initialize(
        promo_credits=Decimal("0.50"),
        plan_credits=Decimal("2.00"),
        topup_credits=Decimal("50.00"),
    )

    # Record 6.0s of speech (0.55 Cr), 100 MT chars (0.35 Cr), 100 TTS chars (0.40 Cr)
    session.record_audio_seconds(Decimal("6.0"))
    session.record_mt_chars(100)
    session.record_tts_chars(100)
    tick = await session.tick_once()

    assert tick["event"] == "BILLING_TICK"
    assert tick["sessionCreditsUsed"] == 1.3
    assert tick["totalCredits"] == 51.2
    assert tick["warningLevel"] == "NONE"

    # Flush to PG -> deducts promo (0.50) + plan (0.80) = 1.30 Cr
    ledger_row = await session.flush_to_db(cap_to_balance=True)
    assert ledger_row is not None
    assert ledger_row.listener_seconds == 1  # only lst-live counted
    assert ledger_row.credits_deducted == Decimal("1.30")

    async with TestSessionFactory() as db:
        wallet = await WalletRepository(session=db).get_by_host_id("host-acid")
        assert wallet is not None
        assert wallet.promo_credits == Decimal("0.00")
        assert wallet.plan_credits == Decimal("1.20")
        assert wallet.topup_credits == Decimal("50.00")

        room = (await db.execute(select(Room).where(Room.id == "rm-acid"))).scalar_one()
        assert room.total_credits_used == Decimal("1.30")

        room.status = "ENDED"
        await db.commit()

    await session.release()

    # Verify idempotent ROOM_USAGE credit_ledger entry matches SUM(usage_ledger) 100%
    async with TestSessionFactory() as db:
        await write_room_usage_credit_ledger(db, room_id="rm-acid", host_id="host-acid")
        await db.commit()
        entries = (
            await db.execute(
                select(CreditLedger).where(
                    CreditLedger.host_id == "host-acid",
                    CreditLedger.event_type == "ROOM_USAGE",
                    CreditLedger.reference_id == "rm-acid",
                )
            )
        ).scalars().all()
        assert len(entries) == 1
        assert entries[0].credits_delta == Decimal("-1.30")
        usage_rows = (
            await db.execute(select(UsageLedger).where(UsageLedger.room_id == "rm-acid"))
        ).scalars().all()
        assert sum(r.credits_deducted for r in usage_rows) == Decimal("1.30")

    await redis_client.aclose()


@pytest.mark.asyncio
async def test_wallet_delta_redis_sync_preserves_unflushed_deductions() -> None:
    await _seed_host_and_room(
        host_id="host-delta",
        room_id="rm-delta",
        promo=Decimal("0.00"),
        plan=Decimal("10.00"),
        topup=Decimal("5.00"),
    )
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    ledger = RedisWalletLedger(redis_client)
    await ledger.ensure_initialized(
        host_id="host-delta",
        room_id="rm-delta",
        promo=Decimal("0.00"),
        plan=Decimal("10.00"),
        topup=Decimal("5.00"),
    )
    # Simulate 2.00 Cr deducted in Redis before PG 15s flush
    await ledger.deduct_atomic("host-delta", Decimal("2.00"))

    async with TestSessionFactory() as db:
        svc = WalletService(
            wallet_repo=WalletRepository(session=db),
            redis_client=redis_client,
        )
        wallet = await svc.get_wallet("host-delta")
        # PG after the grant: plan=10.00, topup=55.00 (the 2.00 deduction is not flushed).
        wallet.topup_credits = Decimal("55.00")
        await svc.credit_redis_wallet_delta_if_active(wallet, "TOPUP", Decimal("50.00"))

    live = await ledger.read_state("host-delta")
    assert live is not None
    # Plan retains its 2.00 Cr deduction (8.00) while topup increases by +50.00 -> 55.00
    assert live.plan == Decimal("8.00")
    assert live.topup == Decimal("55.00")
    assert live.total == Decimal("63.00")
    await redis_client.aclose()


@pytest.mark.asyncio
async def test_multi_window_flush_has_zero_rounding_drift_and_credit_ledger_upserts() -> None:
    await _seed_host_and_room(
        host_id="host-c2",
        room_id="rm-c2",
        promo=Decimal("0.00"),
        plan=Decimal("20.00"),
        topup=Decimal("0.00"),
    )
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    now_ts = time.time()
    # 60 live listeners: each 1s tick costs 60 / 6000 * 0.50 = 0.005 Cr; 15s = 0.075 Cr
    await redis_client.zadd(
        "room:rm-c2:listeners",
        {f"l-{i}": now_ts - 5 for i in range(60)},
    )

    session = RoomBillingSession(
        room_id="rm-c2",
        host_id="host-c2",
        redis_client=redis_client,
        session_factory=TestSessionFactory,
        baseline_burn_rate_per_min=Decimal("6.90"),
    )
    await session.initialize(
        promo_credits=Decimal("0.00"),
        plan_credits=Decimal("20.00"),
        topup_credits=Decimal("0.00"),
    )

    # Window 1 (15s -> 0.075 Cr exact -> Redis deducts 0.07 Cr, carries 0.005)
    for _ in range(15):
        await session.tick_once()
    l1 = await session.flush_to_db(cap_to_balance=True, final=False)
    assert l1 is not None
    assert l1.credits_deducted == Decimal("0.07")

    # Window 2 (15s -> +0.075 Cr = 0.15 Cr exact -> Redis deducts 0.08 Cr)
    for _ in range(15):
        await session.tick_once()
    l2 = await session.flush_to_db(cap_to_balance=True, final=False)
    assert l2 is not None
    assert l2.credits_deducted == Decimal("0.08")

    # Simulate REST END_ROOM writing credit_ledger before WS final flush
    async with TestSessionFactory() as db:
        await write_room_usage_credit_ledger(db, room_id="rm-c2", host_id="host-c2")
        await db.commit()

    # Window 3 (1s -> 0.005 Cr, final=True rounds carry 0.005 -> 0.01 Cr)
    await session.tick_once()
    await redis_client.hset("room:rm-c2:state", mapping={"status": "ENDED"})
    await session.release()

    async with TestSessionFactory() as db:
        entry = (
            await db.execute(
                select(CreditLedger).where(
                    CreditLedger.host_id == "host-c2",
                    CreditLedger.event_type == "ROOM_USAGE",
                    CreditLedger.reference_id == "rm-c2",
                )
            )
        ).scalar_one()
        # 0.07 + 0.08 + 0.01 = 0.16 Cr; upsert updated existing ROOM_USAGE entry cleanly
        assert entry.credits_delta == Decimal("-0.16")

    await redis_client.aclose()


def test_compute_warning_level_with_zero_burn_rate_never_warns_when_positive() -> None:
    from app.services.billing_engine import compute_warning_level

    assert (
        compute_warning_level(
            total_credits=Decimal("100.00"),
            estimated_remaining_minutes=float("inf"),
            allow_auto_degrade_tts=True,
            auto_degrade_tts=True,
        )
        == "NONE"
    )
    assert (
        compute_warning_level(
            total_credits=Decimal("0.00"),
            estimated_remaining_minutes=float("inf"),
            allow_auto_degrade_tts=True,
            auto_degrade_tts=True,
        )
        == "QUOTA_EXHAUSTED"
    )


@pytest.mark.asyncio
async def test_billing_session_sets_and_clears_tts_degraded_and_enforces_duration_cap() -> None:
    await _seed_host_and_room(
        host_id="host-deg",
        room_id="rm-deg",
        promo=Decimal("0.00"),
        plan=Decimal("4.00"),
        topup=Decimal("0.00"),
    )
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    await redis_client.hset("room:rm-deg:tts_count", mapping={"en-US": 1})

    session = RoomBillingSession(
        room_id="rm-deg",
        host_id="host-deg",
        redis_client=redis_client,
        session_factory=TestSessionFactory,
        baseline_burn_rate_per_min=Decimal("6.90"),
        allow_auto_degrade_tts=True,
        auto_degrade_tts=True,
        max_duration_seconds=900,
        prior_duration_seconds=899,
    )
    await session.initialize(
        promo_credits=Decimal("0.00"),
        plan_credits=Decimal("4.00"),
        topup_credits=Decimal("0.00"),
    )

    # 4.00 / 6.90 = 0.6 min (< 1.0 min) -> GRACEFUL_DEGRADATION sets ttsDegraded=1 and clears count
    tick1 = await session.tick_once()
    assert tick1["warningLevel"] == "GRACEFUL_DEGRADATION"
    assert session.is_tts_degraded is True
    assert await redis_client.hget("room:rm-deg:state", "ttsDegraded") == "1"
    assert await redis_client.exists("room:rm-deg:tts_count") == 0

    # Simulating Host top-up clears ttsDegraded=0
    await redis_client.hset(
        wallet_redis_key("host-deg"), mapping={"topup": "50.00", "total": "54.00"}
    )
    session._prior_duration_seconds = 0  # keep duration below cap for recovery check
    tick2 = await session.tick_once()
    assert tick2["warningLevel"] == "NONE"
    assert session.is_tts_degraded is False
    assert await redis_client.hget("room:rm-deg:state", "ttsDegraded") == "0"

    # Duration cap reached -> QUOTA_EXHAUSTED with DURATION_LIMIT
    session._prior_duration_seconds = 900
    tick3 = await session.tick_once()
    assert tick3["warningLevel"] == "QUOTA_EXHAUSTED"
    assert session.exhausted_reason == "DURATION_LIMIT"

    await redis_client.aclose()


@pytest.mark.asyncio
async def test_redis_wallet_ledger_deduct_on_missing_key_returns_none_and_creates_nothing() -> None:
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    ledger = RedisWalletLedger(redis_client)

    # A lost/evicted wallet cache must not be mistaken for a genuine 0.00 Cr balance.
    assert await ledger.deduct_atomic("h-missing", Decimal("0.25")) is None
    assert await ledger.deduct_atomic("h-missing", Decimal("0.00")) is None
    assert await redis_client.exists(wallet_redis_key("h-missing")) == 0
    await redis_client.aclose()


@pytest.mark.asyncio
async def test_redis_wallet_ledger_deduct_refreshes_wallet_ttl() -> None:
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    ledger = RedisWalletLedger(redis_client)
    await ledger.ensure_initialized(
        host_id="h-ttl",
        room_id="r-ttl",
        promo=Decimal("0.00"),
        plan=Decimal("0.00"),
        topup=Decimal("5.00"),
    )
    # Simulate a session that outlived the seed TTL window.
    await redis_client.expire(wallet_redis_key("h-ttl"), 5)

    state = await ledger.deduct_atomic("h-ttl", Decimal("0.10"))

    assert state is not None and state.total == Decimal("4.90")
    assert await redis_client.ttl(wallet_redis_key("h-ttl")) > 3600
    await redis_client.aclose()


@pytest.mark.asyncio
async def test_billing_session_reseeds_lost_redis_wallet_from_pg_instead_of_exhausting() -> None:
    await _seed_host_and_room(
        host_id="host-reseed",
        room_id="rm-reseed",
        promo=Decimal("0.00"),
        plan=Decimal("3.00"),
        topup=Decimal("7.00"),
    )
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    session = RoomBillingSession(
        room_id="rm-reseed",
        host_id="host-reseed",
        redis_client=redis_client,
        session_factory=TestSessionFactory,
        baseline_burn_rate_per_min=Decimal("6.90"),
    )
    await session.initialize(
        promo_credits=Decimal("0.00"),
        plan_credits=Decimal("3.00"),
        topup_credits=Decimal("7.00"),
    )

    # 6.0s speech = 0.55 Cr deducted in Redis but not yet flushed to PG.
    session.record_audio_seconds(Decimal("6.0"))
    first = await session.tick_once()
    assert first["totalCredits"] == 9.45

    # ElastiCache node replacement wipes every key mid-session.
    await redis_client.flushall()

    tick = await session.tick_once()

    assert tick["warningLevel"] != "QUOTA_EXHAUSTED"
    assert session.exhausted_reason is None
    # PG still holds 10.00; the unflushed 0.55 must be re-applied (plan bucket first).
    assert tick["totalCredits"] == 9.45
    assert tick["buckets"] == {"promo": 0.0, "plan": 2.45, "topup": 7.0}
    assert await redis_client.ttl(wallet_redis_key("host-reseed")) > 3600
    assert await redis_client.sismember(wallet_active_rooms_key("host-reseed"), "rm-reseed")

    # The unflushed usage still reaches PG exactly once.
    ledger_row = await session.flush_to_db(cap_to_balance=True)
    assert ledger_row is not None and ledger_row.credits_deducted == Decimal("0.55")
    async with TestSessionFactory() as db:
        wallet = await WalletRepository(session=db).get_by_host_id("host-reseed")
        assert wallet is not None
        assert wallet.plan_credits == Decimal("2.45")
    state = await RedisWalletLedger(redis_client).read_state("host-reseed")
    assert state is not None and state.total == Decimal("9.45")
    await redis_client.aclose()


@pytest.mark.asyncio
async def test_redis_wallet_ledger_watch_fallback_handles_missing_key_and_refreshes_ttl(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from redis.exceptions import ResponseError

    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)

    async def _no_eval(*_args: object, **_kwargs: object) -> object:
        raise ResponseError("unknown command 'EVAL'")

    monkeypatch.setattr(redis_client, "eval", _no_eval)
    ledger = RedisWalletLedger(redis_client)

    assert await ledger.deduct_atomic("h-fb", Decimal("0.10")) is None
    assert await redis_client.exists(wallet_redis_key("h-fb")) == 0

    await ledger.ensure_initialized(
        host_id="h-fb",
        room_id="r-fb",
        promo=Decimal("1.00"),
        plan=Decimal("0.00"),
        topup=Decimal("0.00"),
    )
    await redis_client.expire(wallet_redis_key("h-fb"), 5)
    state = await ledger.deduct_atomic("h-fb", Decimal("0.40"))
    assert state is not None and state.promo == Decimal("0.60")
    assert await redis_client.ttl(wallet_redis_key("h-fb")) > 3600
    await redis_client.aclose()
