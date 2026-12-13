"""Unit tests for 3-bucket WalletService (app.services.wallet_service)."""

import asyncio
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import fakeredis.aioredis
import pytest
from redis.exceptions import ResponseError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from tests.conftest import TestSessionFactory

from app.core.exceptions import (
    ConflictException,
    NotFoundException,
    PromoCodeRedemptionLimitReachedException,
    ValidationException,
)
from app.models.plan import CreditLedger
from app.models.user import User
from app.models.wallet import PromoCode, Wallet
from app.repositories.plan_repository import PlanRepository
from app.repositories.wallet_repository import CreditBucket, WalletRepository
from app.services.wallet_service import WalletService, wallet_redis_key, wallet_seed_floor_key
from app.utils.time import ensure_utc


async def _live_buckets(redis: fakeredis.aioredis.FakeRedis, key: str) -> dict[str, str]:
    """Live wallet balances only, without the hash's version bookkeeping fields."""
    live = await redis.hgetall(key)
    return {field: live[field] for field in ("promo", "plan", "topup", "total")}


async def test_wallet_service_promo_redemption(db_session: AsyncSession) -> None:
    wallet_repo = WalletRepository(session=db_session)
    plan_repo = PlanRepository(session=db_session)
    service = WalletService(wallet_repo=wallet_repo, plan_repo=plan_repo)
    host_id = "test-host-wallet-srv-2"

    user = User(id=host_id, email="srv_promo@example.com")
    wallet = Wallet(host_id=host_id)
    promo = PromoCode(
        code="BONUS10",
        credit_amount=Decimal("10.0000"),
        max_redemptions=1,
        redemptions_count=0,
        is_active=True,
    )
    db_session.add_all([user, wallet, promo])
    await db_session.flush()

    credit = await service.redeem_promo(host_id=host_id, code="bonus10")
    assert credit == Decimal("10.0000")

    wallet_check = await service.get_wallet(host_id)
    assert wallet_check.promo_credits == Decimal("10.00")
    assert wallet_check.promo_expires_at is not None
    assert wallet_check.balance == Decimal("10.00")

    ledger = await plan_repo.list_credit_ledger(host_id)
    assert len(ledger) == 1
    assert ledger[0].event_type == "GRANT_PROMO"

    with pytest.raises(ValidationException, match="maximum redemptions limit"):
        await service.redeem_promo(host_id=host_id, code="bonus10")

    with pytest.raises(NotFoundException, match="invalid or expired"):
        await service.redeem_promo(host_id=host_id, code="INVALID_CODE")


async def test_wallet_service_promo_duplicate_user_and_expiry_guards(
    db_session: AsyncSession,
) -> None:
    wallet_repo = WalletRepository(session=db_session)
    service = WalletService(wallet_repo=wallet_repo)
    host_id = "test-host-wallet-srv-3"

    user = User(id=host_id, email="srv_promo_dup@example.com")
    wallet = Wallet(host_id=host_id)
    multi_promo = PromoCode(
        code="MULTI5",
        credit_amount=Decimal("5.0000"),
        max_redemptions=5,
        redemptions_count=0,
        is_active=True,
    )
    expired_promo = PromoCode(
        code="OLD5",
        credit_amount=Decimal("5.0000"),
        max_redemptions=5,
        redemptions_count=0,
        expires_at=datetime.now(UTC) - timedelta(minutes=5),
        is_active=True,
    )
    db_session.add_all([user, wallet, multi_promo, expired_promo])
    await db_session.flush()

    assert await service.redeem_promo(host_id=host_id, code="MULTI5") == Decimal("5.0000")

    with pytest.raises(ConflictException, match="already been redeemed"):
        await service.redeem_promo(host_id=host_id, code="MULTI5")

    refreshed_promo = await wallet_repo.get_promo_code_by_code("MULTI5")
    assert refreshed_promo is not None
    assert refreshed_promo.redemptions_count == 1

    with pytest.raises(NotFoundException, match="invalid or expired"):
        await service.redeem_promo(host_id=host_id, code="OLD5")


def _pg_wallet(
    host_id: str, *, promo: str = "0", plan: str = "0", topup: str = "0", version: int = 1
) -> Wallet:
    """PostgreSQL balances (and row version) right after the change mirrored to Redis."""
    return Wallet(
        host_id=host_id,
        promo_credits=Decimal(promo),
        plan_credits=Decimal(plan),
        topup_credits=Decimal(topup),
        version=version,
    )


async def test_credit_redis_wallet_delta_avoids_zombie_keys_when_inactive(
    db_session: AsyncSession,
) -> None:
    import fakeredis.aioredis

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    service = WalletService(wallet_repo=WalletRepository(session=db_session), redis_client=redis)

    # Inactive host -> must NOT create a partial zombie hash key in Redis
    await service.credit_redis_wallet_delta_if_active(
        _pg_wallet("host-inactive", topup="25.00"), "TOPUP", Decimal("25.00")
    )
    assert await redis.exists("wallet:{host-inactive}:credits") == 0

    # Active host -> increments both target bucket and total cleanly with %.2f formatting
    await redis.hset(
        "wallet:{host-active}:credits",
        mapping={"promo": "1.00", "plan": "2.00", "topup": "3.00", "total": "6.00"},
    )
    await service.credit_redis_wallet_delta_if_active(
        _pg_wallet("host-active", promo="1.00", plan="2.00", topup="13.30"),
        "TOPUP",
        Decimal("10.30"),
    )
    live = await redis.hgetall("wallet:{host-active}:credits")
    assert live["topup"] == "13.30"
    assert live["total"] == "16.30"
    await redis.aclose()


@pytest.mark.parametrize(
    ("bucket", "expected_breakdown"),
    [
        ("TOPUP", {"promo": "0.00", "plan": "0.00", "topup": "12.50"}),
        ("PROMO", {"promo": "12.50", "plan": "0.00", "topup": "0.00"}),
    ],
)
async def test_grant_bucket_credits_credits_bucket_and_writes_matching_ledger_row(
    db_session: AsyncSession, bucket: CreditBucket, expected_breakdown: dict[str, str]
) -> None:
    host_id = f"grant-host-{bucket.lower()}"
    db_session.add_all(
        [
            User(id=host_id, email=f"{host_id}@example.com"),
            Wallet(host_id=host_id, plan_credits=Decimal("100.00")),
        ]
    )
    await db_session.flush()
    service = WalletService(wallet_repo=WalletRepository(session=db_session))

    wallet = await service.grant_bucket_credits(
        host_id=host_id,
        bucket=bucket,
        amount=Decimal("12.50"),
        event_type="GRANT_TEST",
        reference_id=f"ref-{bucket}",
        description="Granted in test",
        expires_at=datetime.now(UTC) + timedelta(days=30) if bucket == "PROMO" else None,
    )

    assert wallet.total_credits == Decimal("112.50")
    ledger = (
        await db_session.execute(
            select(CreditLedger).where(CreditLedger.reference_id == f"ref-{bucket}")
        )
    ).scalar_one()
    assert ledger.host_id == host_id
    assert ledger.event_type == "GRANT_TEST"
    assert ledger.description == "Granted in test"
    assert ledger.credits_delta == Decimal("12.50")
    assert ledger.bucket_breakdown == expected_breakdown
    assert ledger.balance_after == Decimal("112.50")


async def _live_wallet_redis(
    monkeypatch: pytest.MonkeyPatch, *, lua: bool
) -> fakeredis.aioredis.FakeRedis:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    if not lua:
        # Exercise the WATCH/MULTI fallback used when EVAL is unavailable.
        async def no_eval(*_args: object, **_kwargs: object) -> None:
            raise ResponseError("unknown command 'EVAL'")

        monkeypatch.setattr(redis, "eval", no_eval)
    return redis


@pytest.mark.parametrize("lua", [True, False], ids=["lua", "watch-fallback"])
async def test_apply_bucket_deltas_keeps_unflushed_deductions(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch, lua: bool
) -> None:
    redis = await _live_wallet_redis(monkeypatch, lua=lua)
    service = WalletService(wallet_repo=WalletRepository(session=db_session), redis_client=redis)
    key = "wallet:{host-renew}:credits"
    # PG plan=400.00 but a live room already spent 100.00 Cr that is not flushed yet.
    await redis.hset(
        key, mapping={"promo": "0.00", "plan": "300.00", "topup": "50.00", "total": "350.00"}
    )
    await redis.expire(key, 3600)

    # Plan renewal moves PG plan 400.00 -> 6000.00.
    await service.apply_bucket_deltas_to_redis(
        _pg_wallet("host-renew", plan="6000.00", topup="50.00"), plan=Decimal("5600.00")
    )

    live = await _live_buckets(redis, key)
    assert live == {"promo": "0.00", "plan": "5900.00", "topup": "50.00", "total": "5950.00"}
    assert await redis.ttl(key) > 0
    await redis.aclose()


@pytest.mark.parametrize("lua", [True, False], ids=["lua", "watch-fallback"])
async def test_apply_bucket_deltas_carries_a_negative_bucket_into_the_next_one(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch, lua: bool
) -> None:
    redis = await _live_wallet_redis(monkeypatch, lua=lua)
    service = WalletService(wallet_repo=WalletRepository(session=db_session), redis_client=redis)
    key = "wallet:{host-expire}:credits"
    # PG promo=50.00, 20.00 of it already spent live; plan=100.00, topup=5.00.
    await redis.hset(
        key, mapping={"promo": "30.00", "plan": "100.00", "topup": "5.00", "total": "135.00"}
    )

    # Promo expiry zeroes PG promo. The 20.00 unflushed spend will be flushed against plan
    # (promo is empty in PG by then), so Redis must take it from plan too.
    await service.apply_bucket_deltas_to_redis(
        _pg_wallet("host-expire", plan="100.00", topup="5.00"), promo=Decimal("-50.00")
    )
    assert await _live_buckets(redis, key) == {
        "promo": "0.00",
        "plan": "80.00",
        "topup": "5.00",
        "total": "85.00",
    }

    # Plan downgrade zeroes PG plan 100.00 -> 0: the 20.00 spend now lands on topup.
    await service.apply_bucket_deltas_to_redis(
        _pg_wallet("host-expire", topup="5.00"), plan=Decimal("-100.00")
    )
    assert await _live_buckets(redis, key) == {
        "promo": "0.00",
        "plan": "0.00",
        "topup": "0.00",
        "total": "0.00",
    }
    await redis.aclose()


@pytest.mark.parametrize("lua", [True, False], ids=["lua", "watch-fallback"])
async def test_apply_bucket_deltas_never_creates_a_missing_wallet_key(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch, lua: bool
) -> None:
    redis = await _live_wallet_redis(monkeypatch, lua=lua)
    service = WalletService(wallet_repo=WalletRepository(session=db_session), redis_client=redis)

    # No active room: the next room seeds the hash from PostgreSQL with its TTL.
    await service.apply_bucket_deltas_to_redis(
        _pg_wallet("host-idle", plan="6000.00"), plan=Decimal("6000.00")
    )

    assert await redis.exists("wallet:{host-idle}:credits") == 0
    await redis.aclose()


@pytest.mark.parametrize("lua", [True, False], ids=["lua", "watch-fallback"])
async def test_apply_bucket_deltas_splits_unflushed_usage_like_the_next_flush(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch, lua: bool
) -> None:
    redis = await _live_wallet_redis(monkeypatch, lua=lua)
    service = WalletService(wallet_repo=WalletRepository(session=db_session), redis_client=redis)
    key = "wallet:{host-split}:credits"
    # PG promo=10, plan=0, topup=100; a live room spent 30.00 Cr (10 promo + 20 topup).
    await redis.hset(
        key, mapping={"promo": "0.00", "plan": "0.00", "topup": "80.00", "total": "80.00"}
    )

    # A plan grant lands: the next flush will take the 30.00 from promo then plan, leaving
    # topup untouched, so the live buckets must already show that split.
    await service.apply_bucket_deltas_to_redis(
        _pg_wallet("host-split", promo="10.00", plan="6000.00", topup="100.00"),
        plan=Decimal("6000.00"),
    )

    assert await _live_buckets(redis, key) == {
        "promo": "0.00",
        "plan": "5980.00",
        "topup": "100.00",
        "total": "6080.00",
    }
    await redis.aclose()


@pytest.mark.parametrize("lua", [True, False], ids=["lua", "watch-fallback"])
async def test_apply_bucket_deltas_skips_a_change_the_seed_already_contains(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch, lua: bool
) -> None:
    redis = await _live_wallet_redis(monkeypatch, lua=lua)
    service = WalletService(wallet_repo=WalletRepository(session=db_session), redis_client=redis)
    key = "wallet:{host-seeded}:credits"
    # Seeded from wallet version 7, which already holds the 50.00 Cr top-up.
    seeded = {"promo": "0.00", "plan": "0.00", "topup": "70.00", "total": "70.00"}
    await redis.hset(key, mapping={**seeded, "version": "7"})

    await service.credit_redis_wallet_delta_if_active(
        _pg_wallet("host-seeded", topup="70.00", version=7), "TOPUP", Decimal("50.00")
    )
    assert await redis.hgetall(key) == {**seeded, "version": "7"}

    # A later change (version 8) is still applied, and the seed version is kept.
    await service.credit_redis_wallet_delta_if_active(
        _pg_wallet("host-seeded", topup="80.00", version=8), "TOPUP", Decimal("10.00")
    )
    assert await redis.hgetall(key) == {
        "promo": "0.00",
        "plan": "0.00",
        "topup": "80.00",
        "total": "80.00",
        "version": "7",
        "applied": "8",
    }
    await redis.aclose()


@pytest.mark.parametrize("lua", [True, False], ids=["lua", "watch-fallback"])
async def test_apply_bucket_deltas_leaves_a_seed_floor_when_no_room_is_live(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch, lua: bool
) -> None:
    redis = await _live_wallet_redis(monkeypatch, lua=lua)
    service = WalletService(wallet_repo=WalletRepository(session=db_session), redis_client=redis)
    floor_key = wallet_seed_floor_key("host-floor")

    await service.apply_bucket_deltas_to_redis(
        _pg_wallet("host-floor", plan="10.00", version=5), plan=Decimal("10.00")
    )
    # An older change arriving late never lowers the floor.
    await service.apply_bucket_deltas_to_redis(
        _pg_wallet("host-floor", plan="4.00", version=3), plan=Decimal("-6.00")
    )

    assert await redis.get(floor_key) == "5"
    assert 0 < await redis.ttl(floor_key) <= 300
    assert await redis.exists("wallet:{host-floor}:credits") == 0
    await redis.aclose()


async def _seed_promo_host(redis: fakeredis.aioredis.FakeRedis, host_id: str, code: str) -> str:
    async with TestSessionFactory() as setup:
        setup.add_all(
            [
                User(id=host_id, email=f"{host_id}@example.com"),
                Wallet(host_id=host_id, topup_credits=Decimal("20.00")),
                PromoCode(
                    code=code,
                    credit_amount=Decimal("10.0000"),
                    max_redemptions=5,
                    redemptions_count=0,
                    is_active=True,
                ),
            ]
        )
        await setup.commit()
    key = f"wallet:{{{host_id}}}:credits"
    live = {"promo": "0.00", "plan": "0.00", "topup": "20.00", "total": "20.00"}
    await redis.hset(key, mapping={**live, "version": "0"})
    return key


async def test_redeem_promo_reaches_the_live_wallet_only_after_commit() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    pending_key = await _seed_promo_host(redis, "host-promo-pending", "PENDING10")
    live_key = await _seed_promo_host(redis, "host-promo-live", "LIVE10")

    # redeem_promo does not commit, so it must leave the live wallet untouched.
    async with TestSessionFactory() as db:
        service = WalletService(wallet_repo=WalletRepository(session=db), redis_client=redis)
        await service.redeem_promo("host-promo-pending", "PENDING10")
    assert (await redis.hgetall(pending_key))["promo"] == "0.00"

    async with TestSessionFactory() as db:
        service = WalletService(wallet_repo=WalletRepository(session=db), redis_client=redis)
        response = await service.redeem_promo_endpoint("host-promo-live", "live10")

    assert response.credits_granted == Decimal("10.00")
    assert await _live_buckets(redis, live_key) == {
        "promo": "10.00",
        "plan": "0.00",
        "topup": "20.00",
        "total": "30.00",
    }
    await redis.aclose()


async def test_session_breakdown_uses_retail_credit_rates_not_internal_cogs() -> None:
    from datetime import UTC, datetime, timedelta

    from app.models.room import Room, UsageLedger
    from app.models.user import User

    async with TestSessionFactory() as db:
        host = User(id="host-bd-retail", email="bd-retail@example.com")
        room = Room(
            id="rm-bd-retail",
            host_id=host.id,
            room_code="BD-RET",
            title="Retail Breakdown",
            mode="BROADCAST",
            source_language="vi-VN",
            target_languages=["en-US"],
            host_token_hash="h-bd",
            status="ENDED",
        )
        now = datetime.now(UTC)
        # Quantities: 60s audio (5.50 Cr), 1000 mt (3.50 Cr), 1000 tts (4.00 Cr), 6000 lsec
        # Internal COGS USD columns ($0.024 + $0.015 + $0.016 + $0.002) must NOT be exposed.
        ledger = UsageLedger(
            room_id=room.id,
            interval_index=1,
            start_time=now - timedelta(seconds=60),
            end_time=now,
            duration_seconds=Decimal("60.00"),
            listener_seconds=6000,
            audio_seconds=Decimal("60.00"),
            stt_cost=Decimal("0.024000"),
            mt_character_count=1000,
            mt_cost=Decimal("0.015000"),
            tts_character_count=1000,
            tts_cost=Decimal("0.016000"),
            fanout_event_count=10,
            fanout_cost=Decimal("0.002000"),
            total_cost=Decimal("0.057000"),
            credits_deducted=Decimal("13.50"),
            deducted_breakdown={"promo": "13.50", "plan": "0.00", "topup": "0.00"},
        )
        db.add_all([host, room, ledger])
        await db.commit()

        svc = WalletService(wallet_repo=WalletRepository(session=db), redis_client=None)
        bd = await svc.get_session_breakdown(host.id, room.id)

    assert bd.stt_credits == Decimal("13.50")
    assert bd.mt_credits == Decimal("0.00")
    assert bd.tts_credits == Decimal("0.00")
    assert bd.listener_credits == Decimal("0.00")
    assert bd.total_credits == Decimal("13.50")
    assert (
        bd.stt_credits + bd.mt_credits + bd.tts_credits + bd.listener_credits
    ) == bd.total_credits


async def test_stacked_promos_keep_independent_expirations_and_fefo_order(
    db_session: AsyncSession,
) -> None:
    wallet_repo = WalletRepository(session=db_session)
    plan_repo = PlanRepository(session=db_session)
    service = WalletService(wallet_repo=wallet_repo, plan_repo=plan_repo)
    host_id = "promo_fefo_host"
    now = datetime.now(UTC)
    exp_early = now + timedelta(days=5)
    exp_late = now + timedelta(days=30)

    db_session.add_all([User(id=host_id, email="fefo@example.com"), Wallet(host_id=host_id)])
    await db_session.flush()

    await service.grant_bucket_credits(
        host_id=host_id,
        bucket="PROMO",
        amount=Decimal("100.00"),
        event_type="GRANT_PROMO",
        reference_id="promo_1",
        description="Early promo",
        expires_at=exp_early,
    )
    wallet = await service.grant_bucket_credits(
        host_id=host_id,
        bucket="PROMO",
        amount=Decimal("200.00"),
        event_type="GRANT_PROMO",
        reference_id="promo_2",
        description="Late promo",
        expires_at=exp_late,
    )
    assert wallet.promo_credits == Decimal("300.00")
    # Stacking a later promo must NOT extend the earlier promo's expiration date.
    assert wallet.promo_expires_at is not None
    assert abs((ensure_utc(wallet.promo_expires_at) - exp_early).total_seconds()) < 1

    # Deduct 40 Cr -> consumes from the earlier-expiring tranche first (60 left at exp_early).
    await wallet_repo.deduct_credits_atomic(host_id, Decimal("40.00"))
    # Expire at exp_early + 1s -> only the remaining 60 Cr from promo_1 expires; promo_2 stays!
    expired = await wallet_repo.expire_due_promo_grants(wallet, exp_early + timedelta(seconds=1))
    assert expired == Decimal("60.00")
    assert wallet.promo_credits == Decimal("200.00")
    assert wallet.promo_expires_at is not None
    assert abs((ensure_utc(wallet.promo_expires_at) - exp_late).total_seconds()) < 1


@pytest.mark.asyncio
@pytest.mark.parametrize("lua", [True, False], ids=["lua", "watch-fallback"])
async def test_apply_bucket_deltas_out_of_order_versions_preserves_total(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    lua: bool,
) -> None:
    redis = await _live_wallet_redis(monkeypatch, lua=lua)
    host_id = f"host-ooo-{lua}"
    key = wallet_redis_key(host_id)
    await redis.hset(
        key,
        mapping={
            "promo": "0.00",
            "plan": "10.00",
            "topup": "0.00",
            "total": "10.00",
            "version": "0",
        },
    )
    svc = WalletService(wallet_repo=WalletRepository(session=db_session), redis_client=redis)

    # Grant v2 arrives at Redis before grant v1 (both already committed in PG).
    pg_v2 = _pg_wallet(host_id, promo="5.00", plan="10.00", topup="20.00", version=2)
    await svc.apply_bucket_deltas_to_redis(pg_v2, topup=Decimal("20.00"))
    pg_v1 = _pg_wallet(host_id, promo="5.00", plan="10.00", topup="0.00", version=1)
    await svc.apply_bucket_deltas_to_redis(pg_v1, promo=Decimal("5.00"))

    buckets = await _live_buckets(redis, key)
    assert Decimal(buckets["total"]) == Decimal("35.00")
    await redis.aclose()


@pytest.mark.asyncio
@pytest.mark.parametrize("lua", [True, False], ids=["lua", "watch-fallback"])
async def test_apply_bucket_deltas_after_redis_clamped_to_zero(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    lua: bool,
) -> None:
    redis = await _live_wallet_redis(monkeypatch, lua=lua)
    host_id = f"host-clamp0-{lua}"
    key = wallet_redis_key(host_id)
    await redis.hset(
        key,
        mapping={"promo": "0.00", "plan": "0.00", "topup": "0.00", "total": "0.00", "version": "0"},
    )
    svc = WalletService(wallet_repo=WalletRepository(session=db_session), redis_client=redis)

    pg_wallet = _pg_wallet(host_id, promo="0.00", plan="0.00", topup="50.00", version=1)
    await svc.apply_bucket_deltas_to_redis(pg_wallet, topup=Decimal("50.00"))

    buckets = await _live_buckets(redis, key)
    assert Decimal(buckets["total"]) == Decimal("50.00")
    assert Decimal(buckets["topup"]) == Decimal("50.00")
    await redis.aclose()


@pytest.mark.asyncio
async def test_promo_redeem_concurrent_at_max_redemptions_minus_one() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    code = "LASTSLOT50"
    async with TestSessionFactory() as db:
        await PlanRepository(db).seed_default_catalog()
        for uid in ("u-promo-1", "u-promo-2"):
            db.add(User(id=uid, email=f"{uid}@example.com", role="HOST", status="ACTIVE"))
            db.add(
                Wallet(
                    host_id=uid,
                    promo_credits=Decimal("0.00"),
                    plan_credits=Decimal("0.00"),
                    topup_credits=Decimal("0.00"),
                )
            )
        db.add(
            PromoCode(
                code=code,
                credit_amount=Decimal("50.0000"),
                max_redemptions=2,
                redemptions_count=1,
                is_active=True,
                expires_at=datetime.now(UTC) + timedelta(days=7),
            )
        )
        await db.commit()

    async def _attempt(uid: str) -> str:
        async with TestSessionFactory() as session:
            wallet_repo = WalletRepository(session)
            plan_repo = PlanRepository(session)
            svc = WalletService(
                wallet_repo=wallet_repo,
                plan_repo=plan_repo,
                redis_client=redis,
            )
            try:
                await svc.redeem_promo(uid, code)
                return "ok"
            except PromoCodeRedemptionLimitReachedException:
                return "limit"

    r1, r2 = await asyncio.gather(_attempt("u-promo-1"), _attempt("u-promo-2"))
    assert sorted([r1, r2]) == ["limit", "ok"]

    async with TestSessionFactory() as db:
        promo = await WalletRepository(db).get_promo_code_by_code(code, active_only=False)
        assert promo is not None
        assert promo.redemptions_count == 2
    await redis.aclose()


@pytest.mark.asyncio
async def test_promo_redeem_exact_expiry_boundary_is_rejected(db_session: AsyncSession) -> None:
    exact_now = datetime(2026, 12, 5, 12, 0, 0, tzinfo=UTC)
    db_session.add(
        PromoCode(
            code="EXACTNOW10",
            credit_amount=Decimal("10.0000"),
            max_redemptions=5,
            redemptions_count=0,
            is_active=True,
            expires_at=exact_now,
        )
    )
    await db_session.flush()

    wallet_repo = WalletRepository(db_session)
    claimed = await wallet_repo.claim_promo_code_atomic("EXACTNOW10", now=exact_now)
    assert claimed is None
