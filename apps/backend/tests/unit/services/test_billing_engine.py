"""Unit tests for EPIC-07 Per-Second Credit Metering, Redis Deduction & ACID Flush."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from decimal import Decimal
from typing import Any

import fakeredis.aioredis
import pytest
from redis.exceptions import ResponseError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from tests.conftest import TestSessionFactory

from app.core.config import BillingConfig
from app.integrations.s3 import MockS3Client
from app.integrations.tts import MockTTSClient
from app.models.plan import CreditLedger
from app.models.room import Room, UsageLedger
from app.models.user import User
from app.models.wallet import Wallet
from app.repositories.room_repository import RoomRepository
from app.repositories.wallet_repository import WalletRepository
from app.services.billing_engine import (
    LISTENER_TTL_SECONDS,
    RedisWalletLedger,
    RoomBillingSession,
    RoomUsageAccumulator,
    UsageSnapshot,
    commit_journal_claim,
    compute_room_rate_per_min,
    compute_usage_cost,
    compute_warning_level,
    write_room_usage_credit_ledger,
)
from app.services.tts_pipeline import RealtimeTtsPipeline
from app.services.usage_journal import JournalBatch, UsageJournal
from app.services.wallet_service import (
    WalletService,
    wallet_active_rooms_key,
    wallet_redis_key,
    wallet_seed_floor_key,
)
from app.utils.credits import ZERO_CREDITS as ZERO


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


def _batch_snapshot(batch: JournalBatch) -> UsageSnapshot:
    return UsageSnapshot(
        start_time=batch.started_at,
        end_time=batch.ended_at,
        duration_seconds=Decimal("1.00"),
        audio_seconds=batch.audio_seconds,
        mt_chars=batch.mt_chars,
        tts_chars=batch.tts_chars,
        listener_seconds=batch.listener_seconds,
        fanout_events=batch.fanout_events,
        mt_partial_chars=batch.mt_partial_chars,
    )


def test_compute_room_rate_per_min_scales_by_target_language_count() -> None:
    pricing = BillingConfig()
    assert compute_room_rate_per_min(1, pricing) == Decimal("5.00")
    assert compute_room_rate_per_min(2, pricing) == Decimal("7.00")
    assert compute_room_rate_per_min(3, pricing) == Decimal("9.00")
    assert compute_room_rate_per_min(5, pricing) == Decimal("13.00")


def test_sixty_live_ticks_bill_exact_per_minute_rate_with_zero_drift() -> None:
    pricing = BillingConfig()
    for langs, expected_total in ((1, Decimal("5.00")), (2, Decimal("7.00"))):
        acc = RoomUsageAccumulator(
            pricing=pricing,
            baseline_burn_rate_per_min=expected_total,
            target_lang_count=langs,
            monotonic_now=100.0,
        )
        deducted_sum = ZERO
        for i in range(60):
            deductible, burn = acc.consume_tick_delta(
                active_listeners=0,
                monotonic_now=101.0 + i,
            )
            deducted_sum += deductible
            assert burn == expected_total
        assert deducted_sum == expected_total
        assert acc.session_credits_used == expected_total
        assert acc.unjournaled_credits == expected_total


def test_accumulator_per_second_formula_and_subcent_carry_over() -> None:
    pricing = BillingConfig()
    acc = RoomUsageAccumulator(
        pricing=pricing,
        baseline_burn_rate_per_min=Decimal("5.00"),
        monotonic_now=100.0,
    )

    # 30 ticks of 1s wall-clock at 5.00 Cr/min -> 2.50 Cr exact (0.08 Cr/tick + 0.01 every 3rd tick)
    for i in range(30):
        acc.record_audio_seconds(Decimal("0.1"))
        deductible, burn = acc.consume_tick_delta(
            active_listeners=0,
            monotonic_now=101.0 + i,
        )
        assert deductible >= Decimal("0.00")
        assert burn == Decimal("5.00")

    assert acc.session_credits_used == Decimal("2.50")
    assert acc.unjournaled_credits == Decimal("2.50")
    batch = acc.take_journal_batch(seq=1, final=True)
    assert batch is not None
    assert batch.seq == 1
    assert batch.audio_seconds == Decimal("3.0")
    assert batch.credits == Decimal("2.50")
    assert acc.unjournaled_credits == ZERO
    cost = compute_usage_cost(_batch_snapshot(batch), pricing)
    assert cost.credits_rounded == Decimal("0.08")
    assert cost.total_cost_usd > Decimal("0")


def test_journal_batch_hands_over_the_window_and_starts_the_next_one() -> None:
    acc = RoomUsageAccumulator(
        pricing=BillingConfig(),
        baseline_burn_rate_per_min=Decimal("5.00"),
        monotonic_now=100.0,
    )
    acc.record_audio_seconds(Decimal("6.0"))
    acc.record_mt_chars(100)
    acc.consume_tick_delta(active_listeners=2, fanout_events=3, monotonic_now=101.0)
    first = acc.take_journal_batch(seq=1)
    assert first is not None
    assert (first.audio_seconds, first.mt_chars, first.listener_seconds, first.fanout_events) == (
        Decimal("6.0"),
        100,
        2,
        3,
    )
    # 1s tick at 5.00 Cr/min = 0.083333 Cr -> 0.08 Cr deducted, 0.003333 carry
    assert first.credits == Decimal("0.08")

    acc.record_tts_chars(50)
    acc.consume_tick_delta(active_listeners=1, monotonic_now=102.0)
    second = acc.take_journal_batch(seq=2)
    assert second is not None
    # Each batch only carries what was metered after the previous one.
    assert second.started_at == first.ended_at
    assert (second.audio_seconds, second.mt_chars, second.tts_chars) == (Decimal("0.00"), 0, 50)
    assert second.listener_seconds == 1
    assert acc.take_journal_batch(seq=3) is None


def test_partial_mt_chars_count_as_cogs_but_are_never_billed() -> None:
    pricing = BillingConfig()
    acc = RoomUsageAccumulator(
        pricing=pricing,
        baseline_burn_rate_per_min=Decimal("5.00"),
        monotonic_now=100.0,
    )
    acc.record_mt_partial_chars(2000)
    deductible1, _ = acc.consume_tick_delta(active_listeners=0, monotonic_now=101.0)
    assert deductible1 == Decimal("0.08")

    acc.record_mt_chars(1000)
    deductible2, _ = acc.consume_tick_delta(active_listeners=0, monotonic_now=102.0)
    assert deductible2 == Decimal("0.08")
    batch = acc.take_journal_batch(seq=1, final=True)
    assert batch is not None

    assert batch.mt_chars == 1000
    assert batch.mt_partial_chars == 2000
    # Time-based billing: 2 ticks = 0.166666 -> 0.17 Cr regardless of MT char count.
    assert batch.credits == Decimal("0.17")
    cost = compute_usage_cost(_batch_snapshot(batch), pricing)
    assert cost.credits_rounded == Decimal("0.08")
    # COGS: every character actually sent to Amazon Translate ($0.015 / 1k).
    assert cost.mt_cost_usd == Decimal("0.045000")


def test_partial_only_window_is_still_journaled_for_cogs() -> None:
    acc = RoomUsageAccumulator(
        pricing=BillingConfig(),
        baseline_burn_rate_per_min=Decimal("5.00"),
        monotonic_now=100.0,
    )
    acc.record_mt_partial_chars(500)
    batch = acc.take_journal_batch(seq=1)
    assert batch is not None
    assert batch.credits == ZERO
    assert batch.mt_partial_chars == 500


def test_sub_cent_carry_is_only_rounded_into_the_final_batch() -> None:
    acc = RoomUsageAccumulator(
        pricing=BillingConfig(base_credits_per_min=Decimal("0.30")),
        baseline_burn_rate_per_min=Decimal("0.30"),
        monotonic_now=100.0,
    )
    # 1s at 0.30 Cr/min = 0.005 Cr: nothing deducted per second, all of it is carry.
    acc.record_audio_seconds(Decimal("0.1"))
    acc.consume_tick_delta(active_listeners=0, monotonic_now=101.0)
    periodic = acc.take_journal_batch(seq=1)
    assert periodic is not None
    assert periodic.credits == ZERO

    final = acc.take_journal_batch(seq=2, final=True)
    assert final is not None
    assert final.credits == Decimal("0.01")
    assert acc.take_journal_batch(seq=3, final=True) is None


def test_accumulator_burn_rate_falls_back_during_warmup_and_silence() -> None:
    pricing = BillingConfig()
    acc = RoomUsageAccumulator(
        pricing=pricing,
        baseline_burn_rate_per_min=Decimal("9.00"),
        target_lang_count=3,
        monotonic_now=10.0,
    )
    acc.record_audio_seconds(Decimal("0.1"))
    _, burn_warmup = acc.consume_tick_delta(active_listeners=0, monotonic_now=15.0)
    assert burn_warmup == Decimal("9.00")

    _, burn_silent = acc.consume_tick_delta(active_listeners=0, monotonic_now=50.0)
    assert burn_silent == Decimal("9.00")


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
        version=0,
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
        version=0,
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
        "room:{rm-acid}:listeners",
        {"lst-live": now_ts - 5, "lst-stale": now_ts - 120},
    )

    session = RoomBillingSession(
        room_id="rm-acid",
        host_id="host-acid",
        redis_client=redis_client,
        session_factory=TestSessionFactory,
        baseline_burn_rate_per_min=Decimal("5.00"),
    )
    await session.initialize(
        promo_credits=Decimal("0.50"),
        plan_credits=Decimal("2.00"),
        topup_credits=Decimal("50.00"),
        version=0,
    )

    # Record speech/MT/TTS counters (COGS) and advance 7 ticks (~0.58 Cr -> promo 0.50 + plan 0.08)
    session.record_audio_seconds(Decimal("6.0"))
    session.record_mt_chars(100)
    session.record_tts_chars(100)
    for _ in range(6):
        await session.tick_once()
    tick = await session.tick_once()

    assert tick["event"] == "BILLING_TICK"
    assert tick["sessionCreditsUsed"] == 0.58
    assert tick["totalCredits"] == 51.92
    assert tick["warningLevel"] == "NONE"

    # Flush to PG -> deducts promo (0.50) + plan (0.08) = 0.58 Cr
    ledger_row = await session.flush_to_db(cap_to_balance=True)
    assert ledger_row is not None
    assert ledger_row.listener_seconds == 7  # 1 live listener * 7 ticks
    assert ledger_row.credits_deducted == Decimal("0.58")

    async with TestSessionFactory() as db:
        wallet = await WalletRepository(session=db).get_by_host_id("host-acid")
        assert wallet is not None
        assert wallet.promo_credits == Decimal("0.00")
        assert wallet.plan_credits == Decimal("1.92")
        assert wallet.topup_credits == Decimal("50.00")

        room = (await db.execute(select(Room).where(Room.id == "rm-acid"))).scalar_one()
        assert room.total_credits_used == Decimal("0.58")

        room.status = "ENDED"
        await db.commit()

    await session.release()

    # Verify idempotent ROOM_USAGE credit_ledger entry matches SUM(usage_ledger) 100%
    async with TestSessionFactory() as db:
        await write_room_usage_credit_ledger(db, room_id="rm-acid", host_id="host-acid")
        await db.commit()
        entries = (
            (
                await db.execute(
                    select(CreditLedger).where(
                        CreditLedger.host_id == "host-acid",
                        CreditLedger.event_type == "ROOM_USAGE",
                        CreditLedger.reference_id == "rm-acid",
                    )
                )
            )
            .scalars()
            .all()
        )
        assert len(entries) == 1
        assert entries[0].credits_delta == Decimal("-0.58")
        usage_rows = (
            (await db.execute(select(UsageLedger).where(UsageLedger.room_id == "rm-acid")))
            .scalars()
            .all()
        )
        assert sum(r.credits_deducted for r in usage_rows) == Decimal("0.58")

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
        version=0,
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
        # Write the grant so the wallet row version moves past the seed's version.
        await db.flush()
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
        "room:{rm-c2}:listeners",
        {f"l-{i}": now_ts - 5 for i in range(60)},
    )

    session = RoomBillingSession(
        room_id="rm-c2",
        host_id="host-c2",
        redis_client=redis_client,
        session_factory=TestSessionFactory,
        baseline_burn_rate_per_min=Decimal("0.30"),
        pricing=BillingConfig(base_credits_per_min=Decimal("0.30")),
    )
    await session.initialize(
        promo_credits=Decimal("0.00"),
        plan_credits=Decimal("20.00"),
        topup_credits=Decimal("0.00"),
        version=0,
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
    await redis_client.hset("room:{rm-c2}:state", mapping={"status": "ENDED"})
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


async def _start_flush_failure_session(
    host_id: str, room_id: str
) -> tuple[RoomBillingSession, fakeredis.aioredis.FakeRedis]:
    await _seed_host_and_room(
        host_id=host_id,
        room_id=room_id,
        promo=Decimal("0.00"),
        plan=Decimal("20.00"),
        topup=Decimal("0.00"),
    )
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    session = RoomBillingSession(
        room_id=room_id,
        host_id=host_id,
        redis_client=redis_client,
        session_factory=TestSessionFactory,
        baseline_burn_rate_per_min=Decimal("6.90"),
    )
    await session.initialize(
        promo_credits=Decimal("0.00"),
        plan_credits=Decimal("20.00"),
        topup_credits=Decimal("0.00"),
        version=0,
    )
    return session, redis_client


async def _usage_rows(room_id: str) -> list[UsageLedger]:
    async with TestSessionFactory() as db:
        rows = await db.execute(select(UsageLedger).where(UsageLedger.room_id == room_id))
        return list(rows.scalars())


@pytest.mark.asyncio
async def test_failed_pg_flush_keeps_the_window_for_the_next_flush(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, _ = await _start_flush_failure_session("host-b2-pg", "rm-b2-pg")
    session.record_audio_seconds(Decimal("6.0"))
    await session.tick_once()  # 0.08 Cr

    async def _commit_fails(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("database unavailable")

    with monkeypatch.context() as patched:
        patched.setattr(
            "app.services.billing_engine.RoomRepository.record_usage_ledger", _commit_fails
        )
        with pytest.raises(RuntimeError, match="database unavailable"):
            await session.flush_to_db(cap_to_balance=True)
    assert await _usage_rows("rm-b2-pg") == []

    session.record_mt_chars(100)
    await session.tick_once()  # 0.08 Cr, metered after the failed flush
    ledger_row = await session.flush_to_db(cap_to_balance=True)

    # The failed window is written first (it stayed claimed in Redis), then the new usage.
    assert ledger_row is not None
    assert ledger_row.credits_deducted == Decimal("0.08")
    rows = sorted(await _usage_rows("rm-b2-pg"), key=lambda row: row.interval_index)
    assert [row.credits_deducted for row in rows] == [Decimal("0.08"), Decimal("0.08")]
    assert [row.audio_seconds for row in rows] == [Decimal("6.00"), Decimal("0.00")]
    assert [row.mt_character_count for row in rows] == [0, 100]
    async with TestSessionFactory() as db:
        wallet = await WalletRepository(session=db).get_by_host_id("host-b2-pg")
        assert wallet is not None
        assert wallet.plan_credits == Decimal("19.84")


@pytest.mark.asyncio
async def test_cancel_after_the_pg_commit_does_not_bill_the_window_twice(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, _ = await _start_flush_failure_session("host-b2-cancel", "rm-b2-cancel")
    session.record_audio_seconds(Decimal("6.0"))
    await session.tick_once()  # 0.08 Cr
    real_close = AsyncSession.close

    async def _cancelled_while_closing(self: AsyncSession) -> None:
        # SQLAlchemy shields close() and re-raises a pending cancel once it finishes.
        await real_close(self)
        raise asyncio.CancelledError

    with monkeypatch.context() as patched:
        patched.setattr(AsyncSession, "close", _cancelled_while_closing)
        with pytest.raises(asyncio.CancelledError):
            await session.flush_to_db(cap_to_balance=True)

    assert await session.flush_to_db(cap_to_balance=True, final=True) is None
    rows = await _usage_rows("rm-b2-cancel")
    assert [row.credits_deducted for row in rows] == [Decimal("0.08")]
    async with TestSessionFactory() as db:
        wallet = await WalletRepository(session=db).get_by_host_id("host-b2-cancel")
        assert wallet is not None
        assert wallet.plan_credits == Decimal("19.92")


@pytest.mark.asyncio
async def test_failed_final_flush_logs_the_credits_postgres_never_received(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    session, _ = await _start_flush_failure_session("host-b2-final", "rm-b2-final")
    session.record_audio_seconds(Decimal("6.0"))
    await session.tick_once()  # 0.08 Cr

    async def _commit_fails(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("database unavailable")

    monkeypatch.setattr(
        "app.services.billing_engine.RoomRepository.record_usage_ledger", _commit_fails
    )
    with caplog.at_level(logging.ERROR), pytest.raises(RuntimeError):
        await session.release()

    assert any(
        "rm-b2-final" in record.getMessage() and "0.08" in record.getMessage()
        for record in caplog.records
        if record.levelno == logging.ERROR
    )


@pytest.mark.asyncio
async def test_failed_final_carry_deduction_is_retried_once_by_the_next_final_flush(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await _seed_host_and_room(
        host_id="host-b2-carry",
        room_id="rm-b2-carry",
        promo=Decimal("0.00"),
        plan=Decimal("20.00"),
        topup=Decimal("0.00"),
    )
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    session = RoomBillingSession(
        room_id="rm-b2-carry",
        host_id="host-b2-carry",
        redis_client=redis_client,
        session_factory=TestSessionFactory,
        baseline_burn_rate_per_min=Decimal("0.30"),
        pricing=BillingConfig(base_credits_per_min=Decimal("0.30")),
    )
    await session.initialize(
        promo_credits=Decimal("0.00"),
        plan_credits=Decimal("20.00"),
        topup_credits=Decimal("0.00"),
        version=0,
    )
    session.record_audio_seconds(Decimal("0.1"))
    await session.tick_once()  # 0.005 Cr -> all of it is sub-cent carry

    async def _redis_fails(*_args: object, **_kwargs: object) -> None:
        raise ConnectionError("redis unavailable")

    with monkeypatch.context() as patched:
        patched.setattr(RedisWalletLedger, "deduct_and_journal", _redis_fails)
        with pytest.raises(ConnectionError):
            await session.flush_to_db(cap_to_balance=True, final=True)

    ledger_row = await session.flush_to_db(cap_to_balance=True, final=True)

    assert ledger_row is not None
    assert ledger_row.credits_deducted == Decimal("0.01")
    live = await RedisWalletLedger(redis_client).read_state("host-b2-carry")
    assert live is not None
    assert live.plan == Decimal("19.99")


async def _start_auto_topup_session(
    host_id: str, room_id: str, *, retry_cooldown_seconds: float
) -> RoomBillingSession:
    """A session whose live balance (20 Cr) sits below its 100 Cr auto top-up threshold."""
    await _seed_host_and_room(
        host_id=host_id,
        room_id=room_id,
        promo=Decimal("0.00"),
        plan=Decimal("20.00"),
        topup=Decimal("0.00"),
    )
    async with TestSessionFactory() as db:
        wallet = await WalletRepository(session=db).get_by_host_id(host_id)
        assert wallet is not None
        wallet.auto_topup_enabled = True
        wallet.auto_topup_threshold_credits = Decimal("100.00")
        await db.commit()
    session = RoomBillingSession(
        room_id=room_id,
        host_id=host_id,
        redis_client=fakeredis.aioredis.FakeRedis(decode_responses=True),
        session_factory=TestSessionFactory,
        baseline_burn_rate_per_min=Decimal("6.90"),
        allow_auto_topup=True,
        auto_topup_enabled=True,
        auto_topup_threshold_credits=Decimal("100.00"),
        auto_topup_retry_cooldown_seconds=retry_cooldown_seconds,
    )
    await session.initialize(
        promo_credits=Decimal("0.00"),
        plan_credits=Decimal("20.00"),
        topup_credits=Decimal("0.00"),
        version=0,
    )
    return session


async def _tick_below_threshold(session: RoomBillingSession, ticks: int) -> None:
    for _ in range(ticks):
        session.record_audio_seconds(Decimal("1.0"))
        await session.tick_once()
        # No public hook exists for the background attempt; awaiting it keeps the test
        # deterministic instead of racing the next tick.
        task = session._auto_topup_task
        if task is not None:
            await task


@pytest.mark.asyncio
async def test_unanswered_auto_topup_is_retried_at_most_once_per_cooldown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = await _start_auto_topup_session(
        "host-b3-cool", "rm-b3-cool", retry_cooldown_seconds=60.0
    )
    calls: list[str] = []

    async def _lock_held(_worker: object, host_id: str) -> bool:
        calls.append(host_id)  # e.g. another room's charge still holds the 5-minute lock
        return False

    monkeypatch.setattr(
        "app.workers.auto_topup_worker.AutoTopupWorker.trigger_if_needed", _lock_held
    )
    await _tick_below_threshold(session, 5)

    assert calls == ["host-b3-cool"]
    assert len(await _usage_rows("rm-b3-cool")) == 1  # one pre-flush, not one per tick


class _FakeClock:
    """Stands in for the `time` module inside billing_engine so a test can skip ahead."""

    def __init__(self) -> None:
        self.offset = 0.0

    def monotonic(self) -> float:
        return time.monotonic() + self.offset

    def time(self) -> float:
        return time.time() + self.offset


@pytest.mark.asyncio
async def test_auto_topup_is_retried_after_the_cooldown_once_the_host_fixes_the_card(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clock = _FakeClock()
    monkeypatch.setattr("app.services.billing_engine.time", clock)
    session = await _start_auto_topup_session(
        "host-b3-retry", "rm-b3-retry", retry_cooldown_seconds=60.0
    )
    calls: list[str] = []

    async def _declined_then_paid(_worker: object, host_id: str) -> bool:
        calls.append(host_id)
        return len(calls) > 1  # the card is declined first, then the host replaces it

    monkeypatch.setattr(
        "app.workers.auto_topup_worker.AutoTopupWorker.trigger_if_needed", _declined_then_paid
    )
    await _tick_below_threshold(session, 3)
    assert calls == ["host-b3-retry"]

    clock.offset = 61.0
    await _tick_below_threshold(session, 1)
    assert calls == ["host-b3-retry", "host-b3-retry"]


@pytest.mark.asyncio
async def test_failing_auto_topup_attempt_still_waits_for_the_cooldown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = await _start_auto_topup_session(
        "host-b3-err", "rm-b3-err", retry_cooldown_seconds=60.0
    )
    calls: list[str] = []

    async def _stripe_down(_worker: object, host_id: str) -> bool:
        calls.append(host_id)
        raise RuntimeError("stripe unavailable")

    monkeypatch.setattr(
        "app.workers.auto_topup_worker.AutoTopupWorker.trigger_if_needed", _stripe_down
    )
    await _tick_below_threshold(session, 5)

    assert calls == ["host-b3-err"]


def _record_call_order(monkeypatch: pytest.MonkeyPatch, *names: str) -> list[str]:
    """Spy on repository methods so a test can assert the room lock comes first."""
    order: list[str] = []
    for name in names:
        owner = RoomRepository if hasattr(RoomRepository, name) else WalletRepository
        real = getattr(owner, name)

        def _spy(*args: object, _real: object = real, _name: str = name, **kwargs: object):  # type: ignore[no-untyped-def]
            order.append(_name)
            return _real(*args, **kwargs)  # type: ignore[operator]

        monkeypatch.setattr(owner, name, _spy)
    return order


@pytest.mark.asyncio
async def test_room_usage_ledger_locks_the_room_before_summing_usage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # REST END_ROOM and the WS release() both write ROOM_USAGE; locking the room row makes the
    # second writer wait, then see and update the first one's row instead of inserting another.
    session, _ = await _start_flush_failure_session("host-b4-end", "rm-b4-end")
    session.record_audio_seconds(Decimal("6.0"))
    await session.tick_once()
    await session.flush_to_db(cap_to_balance=True)
    order = _record_call_order(monkeypatch, "lock_for_update", "sum_usage_ledgers_for_room")

    async with TestSessionFactory() as db:
        entry = await write_room_usage_credit_ledger(db, room_id="rm-b4-end", host_id="host-b4-end")
        await db.commit()

    assert entry is not None
    assert order == ["lock_for_update", "sum_usage_ledgers_for_room"]


@pytest.mark.asyncio
async def test_flush_locks_the_room_before_picking_the_interval_index(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Two sessions of one room (e.g. during a handover) must not both take max + 1.
    session, _ = await _start_flush_failure_session("host-b4-idx", "rm-b4-idx")
    session.record_audio_seconds(Decimal("6.0"))
    await session.tick_once()
    order = _record_call_order(
        monkeypatch, "deduct_credits_atomic", "lock_for_update", "get_next_usage_interval_index"
    )

    await session.flush_to_db(cap_to_balance=True)

    # Wallet before room: the order every flush has always locked in, so no deadlock cycle.
    assert order == ["deduct_credits_atomic", "lock_for_update", "get_next_usage_interval_index"]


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
    await redis_client.hset("room:{rm-deg}:tts_count", mapping={"en-US": 1})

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
        version=0,
    )

    # 4.00 / 6.90 = 0.6 min (< 1.0 min) -> GRACEFUL_DEGRADATION sets ttsDegraded=1 and clears count
    tick1 = await session.tick_once()
    assert tick1["warningLevel"] == "GRACEFUL_DEGRADATION"
    assert session.is_tts_degraded is True
    assert await redis_client.hget("room:{rm-deg}:state", "ttsDegraded") == "1"
    assert await redis_client.exists("room:{rm-deg}:tts_count") == 0

    # Simulating Host top-up clears ttsDegraded=0
    await redis_client.hset(
        wallet_redis_key("host-deg"), mapping={"topup": "50.00", "total": "54.00"}
    )
    session._prior_duration_seconds = 0  # keep duration below cap for recovery check
    tick2 = await session.tick_once()
    assert tick2["warningLevel"] == "NONE"
    assert session.is_tts_degraded is False
    assert await redis_client.hget("room:{rm-deg}:state", "ttsDegraded") == "0"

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
        version=0,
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
        version=0,
    )

    # 1s tick = 0.08 Cr deducted in Redis but not yet flushed to PG.
    session.record_audio_seconds(Decimal("6.0"))
    first = await session.tick_once()
    assert first["totalCredits"] == 9.92

    # ElastiCache node replacement wipes every key mid-session.
    await redis_client.flushall()

    tick = await session.tick_once()

    assert tick["warningLevel"] != "QUOTA_EXHAUSTED"
    assert session.exhausted_reason is None
    # PG still holds 10.00; the unflushed 0.08 + new tick 0.08 (0.16) must be applied.
    assert tick["totalCredits"] == 9.84
    assert tick["buckets"] == {"promo": 0.0, "plan": 2.84, "topup": 7.0}
    assert await redis_client.ttl(wallet_redis_key("host-reseed")) > 3600
    assert await redis_client.sismember(wallet_active_rooms_key("host-reseed"), "rm-reseed")

    # The unflushed usage still reaches PG exactly once.
    ledger_row = await session.flush_to_db(cap_to_balance=True)
    assert ledger_row is not None and ledger_row.credits_deducted == Decimal("0.16")
    async with TestSessionFactory() as db:
        wallet = await WalletRepository(session=db).get_by_host_id("host-reseed")
        assert wallet is not None
        assert wallet.plan_credits == Decimal("2.84")
    state = await RedisWalletLedger(redis_client).read_state("host-reseed")
    assert state is not None and state.total == Decimal("9.84")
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
        version=0,
    )
    await redis_client.expire(wallet_redis_key("h-fb"), 5)
    state = await ledger.deduct_atomic("h-fb", Decimal("0.40"))
    assert state is not None and state.promo == Decimal("0.60")
    assert await redis_client.ttl(wallet_redis_key("h-fb")) > 3600
    await redis_client.aclose()


async def _commit_topup_grant(host_id: str, amount: Decimal) -> Wallet:
    """Commit a top-up grant to PostgreSQL and return the wallet a webhook handler holds."""
    async with TestSessionFactory() as db:
        wallet = await WalletService(wallet_repo=WalletRepository(session=db)).grant_bucket_credits(
            host_id=host_id,
            bucket="TOPUP",
            amount=amount,
            event_type="GRANT_TOPUP",
            reference_id=f"race_{host_id}",
            description="Race test top-up",
        )
        await db.commit()
        return wallet


async def _load_wallet(host_id: str) -> Wallet:
    async with TestSessionFactory() as db:
        wallet = await WalletRepository(session=db).get_by_host_id(host_id)
        assert wallet is not None
        return wallet


def _billing_session(
    redis_client: fakeredis.aioredis.FakeRedis, host_id: str
) -> RoomBillingSession:
    return RoomBillingSession(
        room_id=f"rm-{host_id}",
        host_id=host_id,
        redis_client=redis_client,
        session_factory=TestSessionFactory,
        baseline_burn_rate_per_min=Decimal("6.90"),
    )


async def _seed_room_from(session: RoomBillingSession, wallet: Wallet) -> None:
    await session.initialize(
        promo_credits=wallet.promo_credits,
        plan_credits=wallet.plan_credits,
        topup_credits=wallet.topup_credits,
        version=wallet.version,
    )


async def test_ensure_initialized_records_seed_version_and_refuses_a_stale_snapshot() -> None:
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    ledger = RedisWalletLedger(redis_client)
    # A delta for wallet version 4 already found no live wallet and left its floor behind.
    await redis_client.set(wallet_seed_floor_key("host-floor"), "4")

    stale = await ledger.ensure_initialized(
        host_id="host-floor",
        room_id="rm-floor",
        promo=ZERO,
        plan=Decimal("10.00"),
        topup=ZERO,
        version=3,
    )
    assert stale is False
    assert await redis_client.exists(wallet_redis_key("host-floor")) == 0

    seeded = await ledger.ensure_initialized(
        host_id="host-floor",
        room_id="rm-floor",
        promo=ZERO,
        plan=Decimal("60.00"),
        topup=ZERO,
        version=4,
    )
    assert seeded is True
    assert await redis_client.hget(wallet_redis_key("host-floor"), "version") == "4"
    await redis_client.aclose()


async def test_delta_committed_before_the_seed_is_not_counted_twice() -> None:
    await _seed_host_and_room(host_id="host-race-dup", room_id="rm-host-race-dup")
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    committed = await _commit_topup_grant("host-race-dup", Decimal("50.00"))

    # A room starts between the commit and the webhook's Redis delta: its PG snapshot
    # already holds the 50.00 Cr grant.
    await _seed_room_from(
        _billing_session(redis_client, "host-race-dup"), await _load_wallet("host-race-dup")
    )
    async with TestSessionFactory() as db:
        svc = WalletService(wallet_repo=WalletRepository(session=db), redis_client=redis_client)
        await svc.credit_redis_wallet_delta_if_active(committed, "TOPUP", Decimal("50.00"))

    live = await RedisWalletLedger(redis_client).read_state("host-race-dup")
    assert live is not None
    assert live.topup == Decimal("70.00")
    assert live.total == Decimal("85.00")
    await redis_client.aclose()


async def test_delta_missed_by_a_stale_seed_is_recovered_from_postgres() -> None:
    await _seed_host_and_room(host_id="host-race-lost", room_id="rm-host-race-lost")
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    # The room reads its PG snapshot before the grant commits...
    snapshot = await _load_wallet("host-race-lost")
    committed = await _commit_topup_grant("host-race-lost", Decimal("50.00"))
    # ...the webhook's delta finds no live wallet yet...
    async with TestSessionFactory() as db:
        svc = WalletService(wallet_repo=WalletRepository(session=db), redis_client=redis_client)
        await svc.credit_redis_wallet_delta_if_active(committed, "TOPUP", Decimal("50.00"))
    assert await redis_client.exists(wallet_redis_key("host-race-lost")) == 0

    # ...and only then does the room seed from its outdated snapshot.
    await _seed_room_from(_billing_session(redis_client, "host-race-lost"), snapshot)

    live = await RedisWalletLedger(redis_client).read_state("host-race-lost")
    assert live is not None
    assert live.topup == Decimal("70.00")
    assert await redis_client.hget(wallet_redis_key("host-race-lost"), "version") == str(
        committed.version
    )
    await redis_client.aclose()


def _without_eval(
    redis_client: fakeredis.aioredis.FakeRedis, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Force the WATCH/MULTI fallbacks used when Redis has no EVAL."""

    async def no_eval(*_args: object, **_kwargs: object) -> None:
        raise ResponseError("unknown command 'EVAL'")

    monkeypatch.setattr(redis_client, "eval", no_eval)


@pytest.mark.parametrize("lua", [True, False], ids=["lua", "watch-fallback"])
async def test_releasing_the_last_room_keeps_the_versions_it_held_as_seed_floor(
    monkeypatch: pytest.MonkeyPatch, lua: bool
) -> None:
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    if not lua:
        _without_eval(redis_client, monkeypatch)
    ledger = RedisWalletLedger(redis_client)
    wallet_key = wallet_redis_key("host-release")
    await redis_client.sadd(wallet_active_rooms_key("host-release"), "r1", "r2")
    # Seeded at version 6, then a delta for version 8 was applied.
    balances = {"promo": "0", "plan": "0", "topup": "9", "total": "9"}
    await redis_client.hset(wallet_key, mapping={**balances, "version": "6", "applied": "8"})

    await ledger.release_room("host-release", "r1")
    assert await redis_client.exists(wallet_key) == 1
    assert await redis_client.get(wallet_seed_floor_key("host-release")) is None

    await ledger.release_room("host-release", "r2")
    assert await redis_client.exists(wallet_key) == 0
    assert await redis_client.exists(wallet_active_rooms_key("host-release")) == 0
    assert await redis_client.get(wallet_seed_floor_key("host-release")) == "8"
    assert not await ledger.ensure_initialized(
        host_id="host-release", room_id="r3", promo=ZERO, plan=ZERO, topup=ZERO, version=7
    )
    await redis_client.aclose()


async def test_delta_applied_before_the_last_room_ends_survives_a_stale_seed() -> None:
    await _seed_host_and_room(host_id="host-race-end", room_id="rm-host-race-end")
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    room_a = _billing_session(redis_client, "host-race-end")
    await _seed_room_from(room_a, await _load_wallet("host-race-end"))
    # Room B reads its PG snapshot...
    snapshot = await _load_wallet("host-race-end")
    # ...a top-up commits and lands on room A's live wallet...
    committed = await _commit_topup_grant("host-race-end", Decimal("50.00"))
    async with TestSessionFactory() as db:
        svc = WalletService(wallet_repo=WalletRepository(session=db), redis_client=redis_client)
        await svc.credit_redis_wallet_delta_if_active(committed, "TOPUP", Decimal("50.00"))
    # ...room A ends and deletes the live wallet before room B seeds.
    await RedisWalletLedger(redis_client).release_room("host-race-end", "rm-host-race-end")

    room_b = RoomBillingSession(
        room_id="rm-host-race-end-b",
        host_id="host-race-end",
        redis_client=redis_client,
        session_factory=TestSessionFactory,
        baseline_burn_rate_per_min=Decimal("6.90"),
    )
    await _seed_room_from(room_b, snapshot)

    live = await RedisWalletLedger(redis_client).read_state("host-race-end")
    assert live is not None
    assert live.topup == Decimal("70.00")
    await redis_client.aclose()


async def test_seed_falls_back_to_postgres_when_the_floor_is_never_reached(
    caplog: pytest.LogCaptureFixture,
) -> None:
    await _seed_host_and_room(host_id="host-floor-stuck", room_id="rm-host-floor-stuck")
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    # A floor no committed wallet version reaches (e.g. the wallet row was recreated).
    await redis_client.set(wallet_seed_floor_key("host-floor-stuck"), "999")

    with caplog.at_level(logging.ERROR):
        await _seed_room_from(
            _billing_session(redis_client, "host-floor-stuck"),
            await _load_wallet("host-floor-stuck"),
        )

    # Seeded from PostgreSQL rather than left empty (which would close the room as 0 Cr).
    live = await RedisWalletLedger(redis_client).read_state("host-floor-stuck")
    assert live is not None
    assert live.total == Decimal("35.00")
    assert "never reached" in caplog.text
    await redis_client.aclose()


async def test_tick_reseed_rereads_postgres_past_a_seed_floor() -> None:
    await _seed_host_and_room(host_id="host-tick-floor", room_id="rm-host-tick-floor")
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    session = _billing_session(redis_client, "host-tick-floor")
    await _seed_room_from(session, await _load_wallet("host-tick-floor"))
    # The live wallet is lost (eviction) while a top-up commits: its delta only leaves a floor.
    await redis_client.delete(wallet_redis_key("host-tick-floor"))
    committed = await _commit_topup_grant("host-tick-floor", Decimal("50.00"))
    async with TestSessionFactory() as db:
        svc = WalletService(wallet_repo=WalletRepository(session=db), redis_client=redis_client)
        await svc.credit_redis_wallet_delta_if_active(committed, "TOPUP", Decimal("50.00"))

    await session.tick_once()

    live = await redis_client.hgetall(wallet_redis_key("host-tick-floor"))
    assert Decimal(live["topup"]) == Decimal("70.00")
    assert live["version"] == str(committed.version)
    await redis_client.aclose()


@pytest.mark.asyncio
async def test_billing_tick_prunes_stale_listeners_and_stops_tts_when_all_leave() -> None:
    """Regression R6: expired listeners are pruned on billing tick so tts_count drops to 0."""
    host_id = "host-r6-prune"
    room_id = f"rm-{host_id}"
    await _seed_host_and_room(host_id=host_id, room_id=room_id)
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    session = _billing_session(redis_client, host_id)
    await _seed_room_from(session, await _load_wallet(host_id))

    stale_ts = time.time() - LISTENER_TTL_SECONDS - 5
    await redis_client.zadd(f"room:{{{room_id}}}:listeners", {"lst-gone": stale_ts})
    await redis_client.hset(
        f"room:{{{room_id}}}:listener_meta",
        "lst-gone",
        json.dumps({"displayName": "Guest", "preferredLang": "en-US", "ttsEnabled": True}),
    )
    await redis_client.hset(f"room:{{{room_id}}}:tts_count", mapping={"en-US": "1"})

    await session.tick_once()

    assert await redis_client.zcard(f"room:{{{room_id}}}:listeners") == 0
    assert await redis_client.hlen(f"room:{{{room_id}}}:listener_meta") == 0
    assert await redis_client.hget(f"room:{{{room_id}}}:tts_count", "en-US") == "0"

    tts_client = MockTTSClient()
    pipeline = RealtimeTtsPipeline(
        tts_client=tts_client,
        s3_client=MockS3Client(),
        redis_client=redis_client,
    )
    urls = await pipeline.synthesize_segment(
        room_id=room_id,
        segment_id="seg-r6",
        translations={"en-US": "Hello world"},
        is_final=True,
    )
    assert urls == {}
    assert tts_client.calls == []
    await redis_client.aclose()


def test_compute_warning_level_hysteresis_prevents_degradation_flapping() -> None:
    kwargs = {
        "total_credits": Decimal("10.00"),
        "allow_auto_degrade_tts": True,
        "auto_degrade_tts": True,
    }
    assert (
        compute_warning_level(estimated_remaining_minutes=0.9, currently_degraded=False, **kwargs)
        == "GRACEFUL_DEGRADATION"
    )
    assert (
        compute_warning_level(estimated_remaining_minutes=1.0, currently_degraded=False, **kwargs)
        == "LOW_BALANCE_WARNING"
    )
    # While already degraded, remain degraded in [1.0, 2.0) to absorb burn-rate drops.
    assert (
        compute_warning_level(estimated_remaining_minutes=1.0, currently_degraded=True, **kwargs)
        == "GRACEFUL_DEGRADATION"
    )
    assert (
        compute_warning_level(estimated_remaining_minutes=1.5, currently_degraded=True, **kwargs)
        == "GRACEFUL_DEGRADATION"
    )
    assert (
        compute_warning_level(estimated_remaining_minutes=2.0, currently_degraded=True, **kwargs)
        == "LOW_BALANCE_WARNING"
    )
    assert (
        compute_warning_level(estimated_remaining_minutes=5.0, currently_degraded=True, **kwargs)
        == "NONE"
    )
    assert (
        compute_warning_level(
            total_credits=Decimal("0.00"),
            estimated_remaining_minutes=0.0,
            allow_auto_degrade_tts=True,
            auto_degrade_tts=True,
            currently_degraded=True,
        )
        == "QUOTA_EXHAUSTED"
    )
    assert (
        compute_warning_level(
            total_credits=Decimal("10.00"),
            estimated_remaining_minutes=1.5,
            allow_auto_degrade_tts=True,
            auto_degrade_tts=False,
            currently_degraded=True,
        )
        == "LOW_BALANCE_WARNING"
    )


@pytest.mark.asyncio
async def test_tts_degradation_hysteresis_and_topup_recovery_rebuilds_tts_count() -> None:
    host_id = "host-deg-recover"
    room_id = f"rm-{host_id}"
    await _seed_host_and_room(
        host_id=host_id,
        room_id=room_id,
        promo=Decimal("0.00"),
        plan=Decimal("4.00"),
        topup=Decimal("0.00"),
    )
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    now_ts = time.time()
    await redis_client.zadd(f"room:{{{room_id}}}:listeners", {"lst-1": now_ts})
    await redis_client.hset(
        f"room:{{{room_id}}}:listener_meta",
        "lst-1",
        json.dumps({"displayName": "Guest", "preferredLang": "en-US", "ttsEnabled": True}),
    )
    await redis_client.hset(f"room:{{{room_id}}}:tts_count", mapping={"en-US": "1"})

    session = RoomBillingSession(
        room_id=room_id,
        host_id=host_id,
        redis_client=redis_client,
        session_factory=TestSessionFactory,
        baseline_burn_rate_per_min=Decimal("5.00"),
        allow_auto_degrade_tts=True,
        auto_degrade_tts=True,
    )
    await session.initialize(
        promo_credits=Decimal("0.00"),
        plan_credits=Decimal("4.00"),
        topup_credits=Decimal("0.00"),
        version=0,
    )

    tts_client = MockTTSClient()
    pipeline = RealtimeTtsPipeline(
        tts_client=tts_client,
        s3_client=MockS3Client(),
        redis_client=redis_client,
    )

    # 4.00 / 6.90 = 0.6 min (< 1.0) -> enters GRACEFUL_DEGRADATION and deletes tts_count
    tick1 = await session.tick_once()
    assert tick1["warningLevel"] == "GRACEFUL_DEGRADATION"
    assert session.is_tts_degraded is True
    assert await redis_client.hget(f"room:{{{room_id}}}:state", "ttsDegraded") == "1"
    assert await redis_client.exists(f"room:{{{room_id}}}:tts_count") == 0
    assert (
        await pipeline.synthesize_segment(
            room_id=room_id,
            segment_id="seg-deg",
            translations={"en-US": "Muted"},
            is_final=True,
        )
        == {}
    )
    assert tts_client.calls == []

    # 7.50 / 5.00 = 1.5 min (inside [1.0, 2.0) hysteresis band) -> stays degraded
    await redis_client.hset(wallet_redis_key(host_id), mapping={"topup": "3.58", "total": "7.50"})
    tick2 = await session.tick_once()
    assert tick2["warningLevel"] == "GRACEFUL_DEGRADATION"
    assert session.is_tts_degraded is True
    assert await redis_client.hget(f"room:{{{room_id}}}:state", "ttsDegraded") == "1"
    assert await redis_client.exists(f"room:{{{room_id}}}:tts_count") == 0

    # Top-up to 54.00 Cr (7.8 min >= 2.0) -> exits degradation and rebuilds tts_count
    await redis_client.hset(wallet_redis_key(host_id), mapping={"topup": "50.00", "total": "54.00"})
    tick3 = await session.tick_once()
    assert tick3["warningLevel"] == "NONE"
    assert session.is_tts_degraded is False
    assert await redis_client.hget(f"room:{{{room_id}}}:state", "ttsDegraded") == "0"
    assert await redis_client.hget(f"room:{{{room_id}}}:tts_count", "en-US") == "1"

    resumed_urls = await pipeline.synthesize_segment(
        room_id=room_id,
        segment_id="seg-resumed",
        translations={"en-US": "Back online"},
        is_final=True,
    )
    assert set(resumed_urls.keys()) == {"en-US"}
    assert len(tts_client.calls) == 1
    await redis_client.aclose()


@pytest.mark.asyncio
async def test_tts_degradation_recovery_retries_on_next_tick_when_rebuild_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    host_id = "host-deg-retry"
    room_id = f"rm-{host_id}"
    await _seed_host_and_room(
        host_id=host_id,
        room_id=room_id,
        promo=Decimal("0.00"),
        plan=Decimal("4.00"),
        topup=Decimal("0.00"),
    )
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    await redis_client.zadd(f"room:{{{room_id}}}:listeners", {"lst-1": time.time()})
    await redis_client.hset(
        f"room:{{{room_id}}}:listener_meta",
        "lst-1",
        json.dumps({"displayName": "Guest", "preferredLang": "en-US", "ttsEnabled": True}),
    )

    session = RoomBillingSession(
        room_id=room_id,
        host_id=host_id,
        redis_client=redis_client,
        session_factory=TestSessionFactory,
        baseline_burn_rate_per_min=Decimal("5.00"),
        allow_auto_degrade_tts=True,
        auto_degrade_tts=True,
    )
    await session.initialize(
        promo_credits=Decimal("0.00"),
        plan_credits=Decimal("4.00"),
        topup_credits=Decimal("0.00"),
        version=0,
    )

    await session.tick_once()
    assert session.is_tts_degraded is True
    assert await redis_client.hget(f"room:{{{room_id}}}:state", "ttsDegraded") == "1"

    await redis_client.hset(wallet_redis_key(host_id), mapping={"topup": "50.00", "total": "54.00"})

    import app.services.billing_engine as billing_mod

    real_rebuild = billing_mod.rebuild_tts_count_from_listeners
    calls = 0

    async def flaky_rebuild(*args: object, **kwargs: object) -> int | None:
        nonlocal calls
        calls += 1
        if calls == 1:
            return None
        return await real_rebuild(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(billing_mod, "rebuild_tts_count_from_listeners", flaky_rebuild)

    # First recovery attempt fails rebuild -> stays degraded so next tick retries
    await session.tick_once()
    assert session.is_tts_degraded is True
    assert await redis_client.hget(f"room:{{{room_id}}}:state", "ttsDegraded") == "1"

    # Next tick succeeds -> clears ttsDegraded and restores tts_count
    await session.tick_once()
    assert session.is_tts_degraded is False
    assert await redis_client.hget(f"room:{{{room_id}}}:state", "ttsDegraded") == "0"
    assert await redis_client.hget(f"room:{{{room_id}}}:tts_count", "en-US") == "1"
    await redis_client.aclose()


@pytest.mark.asyncio
async def test_billing_session_initialize_hydrates_tts_degraded_and_recovers_after_reconnect() -> (
    None
):
    host_id = "host-deg-reconn"
    room_id = f"rm-{host_id}"
    await _seed_host_and_room(
        host_id=host_id,
        room_id=room_id,
        promo=Decimal("0.00"),
        plan=Decimal("0.00"),
        topup=Decimal("50.00"),
    )
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    await redis_client.hset(f"room:{{{room_id}}}:state", mapping={"ttsDegraded": "1"})
    await redis_client.zadd(f"room:{{{room_id}}}:listeners", {"lst-1": time.time()})
    await redis_client.hset(
        f"room:{{{room_id}}}:listener_meta",
        "lst-1",
        json.dumps({"displayName": "Guest", "preferredLang": "en-US", "ttsEnabled": True}),
    )

    reconnected = RoomBillingSession(
        room_id=room_id,
        host_id=host_id,
        redis_client=redis_client,
        session_factory=TestSessionFactory,
        baseline_burn_rate_per_min=Decimal("6.90"),
        allow_auto_degrade_tts=True,
        auto_degrade_tts=True,
    )
    await reconnected.initialize(
        promo_credits=Decimal("0.00"),
        plan_credits=Decimal("0.00"),
        topup_credits=Decimal("50.00"),
        version=0,
    )
    assert reconnected.is_tts_degraded is True

    tick = await reconnected.tick_once()
    assert tick["warningLevel"] == "NONE"
    assert reconnected.is_tts_degraded is False
    assert await redis_client.hget(f"room:{{{room_id}}}:state", "ttsDegraded") == "0"
    assert await redis_client.hget(f"room:{{{room_id}}}:tts_count", "en-US") == "1"
    await redis_client.aclose()


@pytest.mark.asyncio
async def test_release_reads_pg_room_status_when_redis_state_key_expired() -> None:
    from sqlalchemy import select

    from app.models.plan import CreditLedger
    from app.models.room import Room

    host_id = "host-pg-release"
    room_id = f"rm-{host_id}"
    await _seed_host_and_room(
        host_id=host_id,
        room_id=room_id,
        promo=Decimal("0.00"),
        plan=Decimal("0.00"),
        topup=Decimal("50.00"),
    )
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    session = RoomBillingSession(
        room_id=room_id,
        host_id=host_id,
        redis_client=redis_client,
        session_factory=TestSessionFactory,
        baseline_burn_rate_per_min=Decimal("6.90"),
    )
    await session.initialize(
        promo_credits=Decimal("0.00"),
        plan_credits=Decimal("0.00"),
        topup_credits=Decimal("50.00"),
        version=0,
    )
    session.record_audio_seconds(10)
    await session.tick_once()

    async with TestSessionFactory() as db:
        room = await db.get(Room, room_id)
        assert room is not None
        room.status = "ENDED"
        await db.commit()

    await redis_client.delete(f"room:{{{room_id}}}:state")
    await session.release()

    async with TestSessionFactory() as db:
        rows = (
            (
                await db.execute(
                    select(CreditLedger).where(
                        CreditLedger.host_id == host_id,
                        CreditLedger.event_type == "ROOM_USAGE",
                    )
                )
            )
            .scalars()
            .all()
        )
        assert len(rows) == 1

    assert await redis_client.sismember(wallet_active_rooms_key(host_id), room_id) == 0
    await redis_client.aclose()


@pytest.mark.asyncio
async def test_tick_once_returns_none_remaining_minutes_when_burn_rate_is_zero() -> None:
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    session = RoomBillingSession(
        room_id="rm-zero-burn",
        host_id="host-zero-burn",
        redis_client=redis_client,
        session_factory=TestSessionFactory,
        baseline_burn_rate_per_min=Decimal("0.00"),
        pricing=BillingConfig(base_credits_per_min=Decimal("0.00")),
    )
    await session.initialize(
        promo_credits=Decimal("50.00"),
        plan_credits=Decimal("0.00"),
        topup_credits=Decimal("0.00"),
        version=0,
    )
    # No audio, no MT/TTS, no listeners -> burn rate is 0.00 Cr/min while balance > 0.
    tick = await session.tick_once()
    assert tick["burnRatePerMinCredits"] == 0.0
    assert tick["estimatedRemainingMinutes"] is None
    assert tick["warningLevel"] == "NONE"
    await redis_client.aclose()


@pytest.mark.asyncio
async def test_release_force_release_room_without_lifecycle_check_removes_active_room() -> None:
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    session = RoomBillingSession(
        room_id="rm-force-rel",
        host_id="host-force-rel",
        redis_client=redis_client,
        session_factory=TestSessionFactory,
        baseline_burn_rate_per_min=Decimal("0.00"),
    )
    await session.initialize(
        promo_credits=Decimal("10.00"),
        plan_credits=Decimal("0.00"),
        topup_credits=Decimal("0.00"),
        version=0,
    )
    active_key = wallet_active_rooms_key("host-force-rel")
    assert await redis_client.sismember(active_key, "rm-force-rel") == 1

    await session.release(check_room_lifecycle=False, force_release_room=True)
    assert await redis_client.sismember(active_key, "rm-force-rel") == 0
    await redis_client.aclose()


@pytest.mark.asyncio
async def test_release_redis_if_inactive_cleans_ended_room_and_keeps_active_room() -> None:
    await _seed_host_and_room(
        host_id="host-rel-if-1",
        room_id="rm-rel-if-1",
        status="ACTIVE",
    )
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    session = RoomBillingSession(
        room_id="rm-rel-if-1",
        host_id="host-rel-if-1",
        redis_client=redis_client,
        session_factory=TestSessionFactory,
        baseline_burn_rate_per_min=Decimal("1.00"),
    )
    await session.initialize(
        promo_credits=Decimal("5.00"),
        plan_credits=Decimal("10.00"),
        topup_credits=Decimal("20.00"),
        version=0,
    )

    # While ACTIVE in both PG and Redis, release_redis_if_inactive must keep the room registered.
    await session.release_redis_if_inactive()
    assert (
        await redis_client.sismember(wallet_active_rooms_key("host-rel-if-1"), "rm-rel-if-1") == 1
    )

    # Once REST END_ROOM commits ENDED in PG, release_redis_if_inactive cleans Redis.
    async with TestSessionFactory() as db:
        room = await db.get(Room, "rm-rel-if-1")
        assert room is not None
        room.status = "ENDED"
        await db.commit()

    await session.release_redis_if_inactive()
    assert (
        await redis_client.sismember(wallet_active_rooms_key("host-rel-if-1"), "rm-rel-if-1") == 0
    )
    assert await redis_client.exists(wallet_redis_key("host-rel-if-1")) == 0
    await redis_client.aclose()


@pytest.mark.asyncio
async def test_release_cleans_active_rooms_when_final_flush_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await _seed_host_and_room(
        host_id="host-rel-fail-2a",
        room_id="rm-rel-fail-2a",
        status="ACTIVE",
    )
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    await redis_client.hset("room:{rm-rel-fail-2a}:state", mapping={"status": "ENDED"})
    session = RoomBillingSession(
        room_id="rm-rel-fail-2a",
        host_id="host-rel-fail-2a",
        redis_client=redis_client,
        session_factory=TestSessionFactory,
        baseline_burn_rate_per_min=Decimal("1.00"),
    )
    await session.initialize(
        promo_credits=Decimal("5.00"),
        plan_credits=Decimal("10.00"),
        topup_credits=Decimal("20.00"),
        version=0,
    )

    async def _boom(**_kwargs: object) -> None:
        raise RuntimeError("pg transient failure")

    monkeypatch.setattr(session, "flush_to_db", _boom)

    with pytest.raises(RuntimeError, match="pg transient failure"):
        await session.release()

    assert (
        await redis_client.sismember(wallet_active_rooms_key("host-rel-fail-2a"), "rm-rel-fail-2a")
        == 0
    )
    assert await redis_client.exists(wallet_redis_key("host-rel-fail-2a")) == 0
    await redis_client.aclose()


@pytest.mark.asyncio
async def test_flush_to_db_restores_snapshot_when_commit_raises_and_retries_cleanly() -> None:
    await _seed_host_and_room(
        host_id="host-commit-fail",
        room_id="rm-commit-fail",
        promo=Decimal("5.00"),
        plan=Decimal("0.00"),
        topup=Decimal("0.00"),
        status="ACTIVE",
    )
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)

    commit_calls = 0

    class _FailFirstCommitFactory:
        def __call__(self) -> Any:
            return self

        async def __aenter__(self) -> Any:
            self._ctx = TestSessionFactory()
            self._session = await self._ctx.__aenter__()
            orig_commit = self._session.commit

            async def _wrapped_commit() -> None:
                nonlocal commit_calls
                commit_calls += 1
                if commit_calls == 1:
                    raise RuntimeError("simulated commit failure")
                await orig_commit()

            self._session.commit = _wrapped_commit  # type: ignore[method-assign]
            return self._session

        async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> Any:
            return await self._ctx.__aexit__(exc_type, exc, tb)

    session = RoomBillingSession(
        room_id="rm-commit-fail",
        host_id="host-commit-fail",
        redis_client=redis_client,
        session_factory=_FailFirstCommitFactory(),  # type: ignore[arg-type]
        baseline_burn_rate_per_min=Decimal("1.00"),
    )
    await session.initialize(
        promo_credits=Decimal("5.00"),
        plan_credits=Decimal("0.00"),
        topup_credits=Decimal("0.00"),
        version=0,
    )
    await session.tick_once()
    session.record_mt_chars(1000)

    # First flush fails inside db.commit() -> transaction rolls back and snapshot is restored.
    with pytest.raises(RuntimeError, match="simulated commit failure"):
        await session.flush_to_db(cap_to_balance=True)

    # Second flush succeeds cleanly with interval_index=1 (no orphaned index or double-deduction).
    saved = await session.flush_to_db(cap_to_balance=True)
    assert saved is not None
    assert saved.interval_index == 1

    async with TestSessionFactory() as db:
        ledgers = (
            (await db.execute(select(UsageLedger).where(UsageLedger.room_id == "rm-commit-fail")))
            .scalars()
            .all()
        )
        assert len(ledgers) == 1
        assert ledgers[0].interval_index == 1

    await redis_client.aclose()


@pytest.mark.asyncio
async def test_room_billing_session_clears_auto_topup_enabled_after_card_decline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await _seed_host_and_room(
        host_id="host-at-decline",
        room_id="rm-at-decline",
        promo=Decimal("0.00"),
        plan=Decimal("0.00"),
        topup=Decimal("10.00"),
        status="ACTIVE",
    )
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)

    class _DeclinedWorker:
        def __init__(self, **_kwargs: object) -> None:
            self.auto_topup_disabled = False

        async def trigger_if_needed(self, _host_id: str) -> bool:
            self.auto_topup_disabled = True
            return False

    import app.workers.auto_topup_worker as worker_mod

    monkeypatch.setattr(worker_mod, "AutoTopupWorker", _DeclinedWorker)

    session = RoomBillingSession(
        room_id="rm-at-decline",
        host_id="host-at-decline",
        redis_client=redis_client,
        session_factory=TestSessionFactory,
        baseline_burn_rate_per_min=Decimal("1.00"),
        allow_auto_topup=True,
        auto_topup_enabled=True,
        auto_topup_threshold_credits=Decimal("20.00"),
    )
    await session.initialize(
        promo_credits=Decimal("0.00"),
        plan_credits=Decimal("0.00"),
        topup_credits=Decimal("10.00"),
        version=0,
    )
    await session._run_auto_topup_with_preflush()
    assert session._auto_topup_enabled is False
    await redis_client.aclose()


@pytest.mark.asyncio
async def test_mid_session_auto_topup_credits_redis_and_avoids_quota_exhausted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await _seed_host_and_room(
        host_id="host-at-live",
        room_id="rm-at-live",
        promo=Decimal("0.00"),
        plan=Decimal("0.00"),
        topup=Decimal("5.00"),
        status="ACTIVE",
    )
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)

    class _CreditingWorker:
        def __init__(self, **_kwargs: object) -> None:
            self.auto_topup_disabled = False

        async def trigger_if_needed(self, host_id: str) -> bool:
            await redis_client.hincrbyfloat(wallet_redis_key(host_id), "topup", 100.0)
            await redis_client.hincrbyfloat(wallet_redis_key(host_id), "total", 100.0)
            return True

    import app.workers.auto_topup_worker as worker_mod

    monkeypatch.setattr(worker_mod, "AutoTopupWorker", _CreditingWorker)

    session = RoomBillingSession(
        room_id="rm-at-live",
        host_id="host-at-live",
        redis_client=redis_client,
        session_factory=TestSessionFactory,
        baseline_burn_rate_per_min=Decimal("1.00"),
        allow_auto_topup=True,
        auto_topup_enabled=True,
        auto_topup_threshold_credits=Decimal("20.00"),
    )
    await session.initialize(
        promo_credits=Decimal("0.00"),
        plan_credits=Decimal("0.00"),
        topup_credits=Decimal("5.00"),
        version=0,
    )
    await session._run_auto_topup_with_preflush()
    tick = await session.tick_once()
    assert tick["warningLevel"] != "QUOTA_EXHAUSTED"
    assert Decimal(str(tick["totalCredits"])) >= Decimal("100.00")
    await redis_client.aclose()


@pytest.mark.asyncio
async def test_multi_room_near_zero_deduction_reconciles_redis_and_postgres() -> None:
    """Two concurrent rooms sharing 1.00 Cr must not over-deduct PG and must clean Redis."""
    host_id = "host-multi-near0"
    async with TestSessionFactory() as db:
        db.add(User(id=host_id, email="near0@example.com", role="HOST", status="ACTIVE"))
        db.add(
            Wallet(
                host_id=host_id,
                promo_credits=Decimal("1.00"),
                plan_credits=Decimal("0.00"),
                topup_credits=Decimal("0.00"),
            )
        )
        db.add(
            Room(
                id="rm-near0-a",
                host_id=host_id,
                room_code="801-801",
                title="Near Zero Room A",
                mode="BROADCAST",
                source_language="en-US",
                target_languages=["vi-VN"],
                host_token_hash="hash-near0-a",
                max_listeners=100,
                status="ACTIVE",
            )
        )
        db.add(
            Room(
                id="rm-near0-b",
                host_id=host_id,
                room_code="802-802",
                title="Near Zero Room B",
                mode="BROADCAST",
                source_language="en-US",
                target_languages=["vi-VN"],
                host_token_hash="hash-near0-b",
                max_listeners=100,
                status="ACTIVE",
            )
        )
        await db.commit()

    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    session_a = RoomBillingSession(
        room_id="rm-near0-a",
        host_id=host_id,
        redis_client=redis_client,
        session_factory=TestSessionFactory,
        baseline_burn_rate_per_min=Decimal("1.00"),
    )
    session_b = RoomBillingSession(
        room_id="rm-near0-b",
        host_id=host_id,
        redis_client=redis_client,
        session_factory=TestSessionFactory,
        baseline_burn_rate_per_min=Decimal("1.00"),
    )
    await session_a.initialize(
        promo_credits=Decimal("1.00"),
        plan_credits=Decimal("0.00"),
        topup_credits=Decimal("0.00"),
        version=0,
    )
    await session_b.initialize(
        promo_credits=Decimal("1.00"),
        plan_credits=Decimal("0.00"),
        topup_credits=Decimal("0.00"),
        version=0,
    )

    for _ in range(10):
        await asyncio.gather(session_a.tick_once(), session_b.tick_once())
        session_a.record_mt_chars(1000)
        session_b.record_mt_chars(1000)

    async with TestSessionFactory() as db:
        for rid in ("rm-near0-a", "rm-near0-b"):
            r = await db.get(Room, rid)
            assert r is not None
            r.status = "ENDED"
        await db.commit()

    await session_a.release()
    await session_b.release()

    async with TestSessionFactory() as db:
        wallet = (await db.execute(select(Wallet).where(Wallet.host_id == host_id))).scalar_one()
        room_a = await db.get(Room, "rm-near0-a")
        room_b = await db.get(Room, "rm-near0-b")
        ledgers = (
            (
                await db.execute(
                    select(UsageLedger).where(UsageLedger.room_id.in_(["rm-near0-a", "rm-near0-b"]))
                )
            )
            .scalars()
            .all()
        )
        assert room_a is not None and room_b is not None
        assert wallet.total_credits == Decimal("0.00")
        assert sum(Decimal(ledger.credits_deducted) for ledger in ledgers) == Decimal("1.00")
        assert Decimal(room_a.total_credits_used) + Decimal(room_b.total_credits_used) == Decimal(
            "1.00"
        )

    assert await redis_client.exists(wallet_active_rooms_key(host_id)) == 0
    assert await redis_client.exists(wallet_redis_key(host_id)) == 0
    await redis_client.aclose()


@pytest.mark.asyncio
async def test_sequential_and_locked_flushes_assign_unique_interval_indices(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Two billing sessions flushing one room lock the room row and assign sequential indices."""
    await _seed_host_and_room(
        host_id="host-idx-uniq",
        room_id="rm-idx-uniq",
        promo=Decimal("50.00"),
        plan=Decimal("0.00"),
        topup=Decimal("0.00"),
        status="ACTIVE",
    )
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    call_order: list[str] = []
    orig_lock = RoomRepository.lock_for_update
    orig_next = WalletRepository.get_next_usage_interval_index

    async def _spy_lock(self: RoomRepository, room_id: str) -> None:
        call_order.append(f"lock:{room_id}")
        await orig_lock(self, room_id)

    async def _spy_next(self: WalletRepository, room_id: str) -> int:
        call_order.append(f"next:{room_id}")
        return await orig_next(self, room_id)

    monkeypatch.setattr(RoomRepository, "lock_for_update", _spy_lock)
    monkeypatch.setattr(WalletRepository, "get_next_usage_interval_index", _spy_next)

    s1 = RoomBillingSession(
        room_id="rm-idx-uniq",
        host_id="host-idx-uniq",
        redis_client=redis_client,
        session_factory=TestSessionFactory,
        baseline_burn_rate_per_min=Decimal("1.00"),
    )
    s2 = RoomBillingSession(
        room_id="rm-idx-uniq",
        host_id="host-idx-uniq",
        redis_client=redis_client,
        session_factory=TestSessionFactory,
        baseline_burn_rate_per_min=Decimal("1.00"),
    )
    await s1.initialize(
        promo_credits=Decimal("50.00"), plan_credits=ZERO, topup_credits=ZERO, version=0
    )
    await s2.initialize(
        promo_credits=Decimal("50.00"), plan_credits=ZERO, topup_credits=ZERO, version=0
    )
    # Sessions of one room share its journal, so each flush claims what was journaled before it.
    s1.record_mt_chars(100)
    await s1.tick_once()
    l1 = await s1.flush_to_db(cap_to_balance=True)
    s2.record_mt_chars(100)
    await s2.tick_once()
    l2 = await s2.flush_to_db(cap_to_balance=True)
    assert l1 is not None and l2 is not None
    assert [l1.interval_index, l2.interval_index] == [1, 2]
    assert call_order == [
        "lock:rm-idx-uniq",
        "next:rm-idx-uniq",
        "lock:rm-idx-uniq",
        "next:rm-idx-uniq",
    ]
    await redis_client.aclose()


def _journal_session(room_id: str, host_id: str, redis_client: Any) -> RoomBillingSession:
    return RoomBillingSession(
        room_id=room_id,
        host_id=host_id,
        redis_client=redis_client,
        session_factory=TestSessionFactory,
        baseline_burn_rate_per_min=Decimal("6.90"),
    )


@pytest.mark.asyncio
async def test_next_session_recovers_usage_a_crashed_session_never_flushed() -> None:
    session, redis_client = await _start_flush_failure_session("host-crash", "rm-crash")
    session.record_audio_seconds(Decimal("6.0"))
    await session.tick_once()  # 0.08 Cr
    # The task dies here: no flush, no release. The usage only lives in the Redis journal.
    del session

    successor = _journal_session("rm-crash", "host-crash", redis_client)
    # Stale balances read before the recovery: the cache must be seeded from PG instead.
    await successor.initialize(
        promo_credits=ZERO, plan_credits=Decimal("20.00"), topup_credits=ZERO, version=0
    )

    rows = await _usage_rows("rm-crash")
    assert [row.credits_deducted for row in rows] == [Decimal("0.08")]
    assert rows[0].audio_seconds == Decimal("6.00")
    assert rows[0].flush_token is not None
    async with TestSessionFactory() as db:
        wallet = await WalletRepository(session=db).get_by_host_id("host-crash")
        assert wallet is not None and wallet.plan_credits == Decimal("19.92")
    live = await RedisWalletLedger(redis_client).read_state("host-crash")
    assert live is not None and live.plan == Decimal("19.92")

    # Nothing is left to bill twice.
    assert await successor.flush_to_db(cap_to_balance=True) is None
    assert len(await _usage_rows("rm-crash")) == 1
    await redis_client.aclose()


@pytest.mark.asyncio
async def test_two_tasks_flushing_the_same_claim_bill_it_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, redis_client = await _start_flush_failure_session("host-race", "rm-race")
    session.record_audio_seconds(Decimal("6.0"))  # 0.55 Cr
    await session.tick_once()
    journal = UsageJournal(redis_client)
    claim = await journal.claim("host-race", "rm-race")
    assert claim is not None
    kwargs: dict[str, Any] = {
        "host_id": "host-race",
        "room_id": "rm-race",
        "pricing": BillingConfig(),
        "cap_to_balance": True,
    }
    first = await commit_journal_claim(journal, TestSessionFactory, claim, **kwargs)
    assert first is not None

    # The other task checked before the first one committed, so it reaches the unique index.
    real_exists = RoomRepository.usage_ledger_exists_for_flush_token
    checks = 0

    async def _stale_first_check(self: RoomRepository, token: str) -> bool:
        nonlocal checks
        checks += 1
        return False if checks == 1 else await real_exists(self, token)

    monkeypatch.setattr(RoomRepository, "usage_ledger_exists_for_flush_token", _stale_first_check)
    second = await commit_journal_claim(journal, TestSessionFactory, claim, **kwargs)

    assert second is None
    assert [row.credits_deducted for row in await _usage_rows("rm-race")] == [Decimal("0.08")]
    async with TestSessionFactory() as db:
        wallet = await WalletRepository(session=db).get_by_host_id("host-race")
        assert wallet is not None and wallet.plan_credits == Decimal("19.92")
    await redis_client.aclose()


@pytest.mark.asyncio
async def test_losing_only_the_wallet_key_does_not_rewrite_the_journal() -> None:
    session, redis_client = await _start_flush_failure_session("host-evict", "rm-evict")
    session.record_audio_seconds(Decimal("6.0"))
    await session.tick_once()  # 0.08 Cr

    # Only the wallet cache disappears (e.g. evicted); the journal is intact.
    await redis_client.delete(wallet_redis_key("host-evict"))
    tick = await session.tick_once()  # +0.08 Cr = 0.16 Cr
    assert tick["totalCredits"] == 19.84

    await session.flush_to_db(cap_to_balance=True)
    assert [row.credits_deducted for row in await _usage_rows("rm-evict")] == [Decimal("0.16")]
    await redis_client.aclose()


@pytest.mark.asyncio
async def test_journal_lost_with_redis_is_rewritten_when_the_next_tick_has_usage() -> None:
    session, redis_client = await _start_flush_failure_session("host-wipe-busy", "rm-wipe-busy")
    session.record_audio_seconds(Decimal("6.0"))
    await session.tick_once()  # 0.08 Cr

    await redis_client.flushall()
    session.record_mt_chars(100)
    tick = await session.tick_once()  # +0.08 Cr = 0.16 Cr

    # PG holds 20.00; both the lost 0.08 and the new 0.08 are still owed.
    assert tick["totalCredits"] == 19.84
    await session.flush_to_db(cap_to_balance=True)
    rows = await _usage_rows("rm-wipe-busy")
    assert sum((row.credits_deducted for row in rows), ZERO) == Decimal("0.16")
    async with TestSessionFactory() as db:
        wallet = await WalletRepository(session=db).get_by_host_id("host-wipe-busy")
        assert wallet is not None and wallet.plan_credits == Decimal("19.84")
    await redis_client.aclose()


@pytest.mark.asyncio
async def test_batches_claimed_elsewhere_are_not_rewritten_after_redis_data_loss() -> None:
    session, redis_client = await _start_flush_failure_session("host-wipe-claim", "rm-wipe-claim")
    session.record_audio_seconds(Decimal("6.0"))  # 0.55 Cr
    await session.tick_once()

    # Another task (REST END_ROOM, the room's next ingest session) claims the journal and is
    # still writing it to PostgreSQL when Redis loses its data.
    journal = UsageJournal(redis_client)
    claim = await journal.claim("host-wipe-claim", "rm-wipe-claim")
    assert claim is not None
    session.record_mt_chars(100)  # 0.35 Cr; this tick's reply reports the claim
    await session.tick_once()
    await redis_client.flushall()
    session.record_tts_chars(100)  # 0.40 Cr metered after the data loss
    await session.tick_once()

    await commit_journal_claim(
        journal,
        TestSessionFactory,
        claim,
        host_id="host-wipe-claim",
        room_id="rm-wipe-claim",
        pricing=BillingConfig(),
        cap_to_balance=True,
    )
    await session.flush_to_db(cap_to_balance=True)

    # 0.08 billed once by the claimer, plus 0.08 + 0.09 (3 ticks = 0.25 Cr exact).
    rows = await _usage_rows("rm-wipe-claim")
    assert sum((row.credits_deducted for row in rows), ZERO) == Decimal("0.25")
    async with TestSessionFactory() as db:
        wallet = await WalletRepository(session=db).get_by_host_id("host-wipe-claim")
        assert wallet is not None and wallet.plan_credits == Decimal("19.75")
    await redis_client.aclose()


@pytest.mark.asyncio
async def test_batches_a_committed_claim_billed_are_not_rewritten_after_redis_data_loss() -> None:
    session, redis_client = await _start_flush_failure_session("host-wipe-pg", "rm-wipe-pg")
    session.record_audio_seconds(Decimal("6.0"))  # 0.55 Cr
    await session.tick_once()

    # Another task claims and commits the journal, then Redis loses its data before the
    # session's next tick could read the `claimed:` marker.
    journal = UsageJournal(redis_client)
    claim = await journal.claim("host-wipe-pg", "rm-wipe-pg")
    assert claim is not None
    row = await commit_journal_claim(
        journal,
        TestSessionFactory,
        claim,
        host_id="host-wipe-pg",
        room_id="rm-wipe-pg",
        pricing=BillingConfig(),
        cap_to_balance=True,
    )
    assert row is not None and row.journal_seqs == claim.session_seqs
    await redis_client.flushall()
    session.record_mt_chars(100)  # 0.35 Cr metered after the data loss
    tick = await session.tick_once()

    # PostgreSQL shows the 0.08 is billed, so only the new 0.08 is still owed.
    assert tick["totalCredits"] == 19.84
    await session.flush_to_db(cap_to_balance=True)
    rows = await _usage_rows("rm-wipe-pg")
    assert sum((row.credits_deducted for row in rows), ZERO) == Decimal("0.16")
    async with TestSessionFactory() as db:
        wallet = await WalletRepository(session=db).get_by_host_id("host-wipe-pg")
        assert wallet is not None and wallet.plan_credits == Decimal("19.84")
    await redis_client.aclose()


@pytest.mark.asyncio
async def test_journal_repair_retries_when_the_postgres_check_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, redis_client = await _start_flush_failure_session("host-wipe-retry", "rm-wipe-retry")
    session.record_audio_seconds(Decimal("6.0"))  # 0.55 Cr
    await session.tick_once()

    real_check = RoomRepository.max_flushed_journal_seq
    calls = 0

    async def _flaky_check(self: RoomRepository, *args: Any, **kwargs: Any) -> int:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise ConnectionError("postgres unavailable")
        return await real_check(self, *args, **kwargs)

    monkeypatch.setattr(RoomRepository, "max_flushed_journal_seq", _flaky_check)
    await redis_client.flushall()
    session.record_mt_chars(100)  # 0.35 Cr, journaled although the repair has to wait
    await session.tick_once()
    session.record_tts_chars(100)  # 0.40 Cr; this batch retries the repair first
    await session.tick_once()
    await session.flush_to_db(cap_to_balance=True)

    assert calls == 2
    # Lost 0.08 is rewritten once; post-loss batches are never rewritten (3 ticks = 0.25 Cr).
    rows = await _usage_rows("rm-wipe-retry")
    assert sum((row.credits_deducted for row in rows), ZERO) == Decimal("0.25")
    async with TestSessionFactory() as db:
        wallet = await WalletRepository(session=db).get_by_host_id("host-wipe-retry")
        assert wallet is not None and wallet.plan_credits == Decimal("19.75")
    await redis_client.aclose()


@pytest.mark.asyncio
async def test_billing_session_flushes_peak_listeners_and_language_seconds() -> None:
    host_id = "host-analytics-flush"
    room_id = f"rm-{host_id}"
    await _seed_host_and_room(
        host_id=host_id,
        room_id=room_id,
        promo=Decimal("0.00"),
        plan=Decimal("20.00"),
        topup=Decimal("0.00"),
    )
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    now = time.time()
    await redis_client.zadd(
        f"room:{{{room_id}}}:listeners",
        {"lst-1": now, "lst-2": now, "lst-3": now},
    )
    await redis_client.hset(
        f"room:{{{room_id}}}:listener_meta",
        mapping={
            "lst-1": json.dumps({"preferredLang": "en-US", "ttsEnabled": True}),
            "lst-2": json.dumps({"preferredLang": "en-US", "ttsEnabled": False}),
            "lst-3": json.dumps({"preferredLang": "ja-JP", "ttsEnabled": False}),
        },
    )

    session = RoomBillingSession(
        room_id=room_id,
        host_id=host_id,
        redis_client=redis_client,
        session_factory=TestSessionFactory,
        baseline_burn_rate_per_min=Decimal("1.00"),
    )
    await session.initialize(
        promo_credits=Decimal("0.00"),
        plan_credits=Decimal("20.00"),
        topup_credits=Decimal("0.00"),
        version=0,
    )
    await session.tick_once()

    # Expire lst-3 before second tick -> prune decrements lang_count, peak stays 3.
    await redis_client.zadd(f"room:{{{room_id}}}:listeners", {"lst-3": now - 100.0})
    await session.tick_once()
    await session.flush_to_db(cap_to_balance=True)

    rows = await _usage_rows(room_id)
    assert len(rows) == 1
    assert rows[0].peak_listeners == 3
    assert rows[0].listener_seconds == 5
    assert rows[0].language_listener_seconds == {"en-US": 4, "ja-JP": 1}
    await redis_client.aclose()


async def test_billing_session_emits_error_metrics_on_tick_and_release_failures() -> None:
    from unittest.mock import AsyncMock, patch

    from redis.exceptions import RedisError

    from app.core.metrics import (
        METRIC_BILLING_ERRORS,
        MetricsEmitter,
        reset_metrics_emitter,
        set_metrics_emitter,
    )

    captured: list[dict[str, Any]] = []
    set_metrics_emitter(
        MetricsEmitter(
            enabled=True,
            namespace="VoiceBridgeAI",
            environment="test",
            sink=captured.append,
        )
    )
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    session = RoomBillingSession(
        room_id="rm_err_metric",
        host_id="host_err_metric",
        redis_client=redis_client,
        session_factory=TestSessionFactory,
        baseline_burn_rate_per_min=Decimal("1.00"),
    )
    await session.initialize(
        promo_credits=Decimal("10.00"),
        plan_credits=Decimal("0.00"),
        topup_credits=Decimal("0.00"),
        version=0,
    )
    try:
        with patch.object(session, "_journal_usage", side_effect=RedisError("Redis down")):
            with pytest.raises(RedisError):
                await session.tick_once()

        with (
            patch.object(session, "flush_to_db", side_effect=RuntimeError("PG down")),
            patch.object(session, "_release_redis_on_flush_error", new=AsyncMock()),
        ):
            with pytest.raises(RuntimeError):
                await session.release()
    finally:
        reset_metrics_emitter()
        await redis_client.aclose()

    stages = [payload["stage"] for payload in captured if METRIC_BILLING_ERRORS in payload]
    assert stages == ["tick", "final_flush"]


def test_usage_accumulator_pause_for_ai_error() -> None:
    from app.core.config import get_settings
    from app.services.billing_engine import RoomUsageAccumulator

    acc = RoomUsageAccumulator(
        pricing=get_settings().billing,
        baseline_burn_rate_per_min=Decimal("5.00"),
        target_lang_count=1,
    )
    acc.record_audio_seconds(0.8)
    # Normal tick increments _live_ticks and bills ~0.08 Cr (5.00 / 60).
    deducted_ok, rate = acc.consume_tick_delta(active_listeners=1)
    assert deducted_ok == Decimal("0.08")
    assert rate == Decimal("5.00")

    # Paused tick for AI 5xx records listener presence but bills 0.00 Cr.
    deducted_paused, _ = acc.consume_tick_delta(
        active_listeners=2, pause_billing_for_ai_error=True
    )
    assert deducted_paused == Decimal("0.00")

    batch = acc.take_journal_batch(seq=1, final=True)
    assert batch is not None
    assert batch.audio_seconds == Decimal("0.80")
    assert batch.listener_seconds == 3
    assert batch.peak_listeners == 2
    assert batch.credits == Decimal("0.08")
