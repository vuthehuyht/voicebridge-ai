"""Unit tests for 3-bucket WalletService (app.services.wallet_service)."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import (
    ConflictException,
    NotFoundException,
    PaymentRequiredException,
    ValidationException,
)
from app.models.plan import CreditLedger
from app.models.user import User
from app.models.wallet import PromoCode, Wallet
from app.repositories.plan_repository import PlanRepository
from app.repositories.wallet_repository import CreditBucket, WalletRepository
from app.services.wallet_service import WalletService


async def test_wallet_service_top_up_and_deduct_usage(db_session: AsyncSession) -> None:
    wallet_repo = WalletRepository(session=db_session)
    plan_repo = PlanRepository(session=db_session)
    service = WalletService(wallet_repo=wallet_repo, plan_repo=plan_repo)
    host_id = "test-host-wallet-srv-1"

    user = User(id=host_id, email="srv_wallet@example.com")
    wallet = Wallet(
        host_id=host_id,
        promo_credits=Decimal("5.00"),
        topup_credits=Decimal("5.00"),
    )
    db_session.add_all([user, wallet])
    await db_session.flush()

    # 1. Top-up credits TOPUP bucket and records credit_ledger
    updated_wallet = await service.top_up(
        host_id=host_id,
        amount=Decimal("20.00"),
        provider="STRIPE",
        transaction_id="stripe_tx_101",
        metadata={"pack": "PACK_S"},
    )
    assert updated_wallet.topup_credits == Decimal("25.00")
    assert updated_wallet.total_credits == Decimal("30.00")

    # 2. Duplicate transaction raises ConflictException (Idempotency)
    with pytest.raises(ConflictException, match="already been processed"):
        await service.top_up(
            host_id=host_id,
            amount=Decimal("20.00"),
            provider="STRIPE",
            transaction_id="stripe_tx_101",
        )

    # 3. Non-positive amount raises ValidationException
    with pytest.raises(ValidationException, match="greater than 0"):
        await service.top_up(
            host_id=host_id,
            amount=Decimal("0.00"),
            provider="STRIPE",
            transaction_id="stripe_tx_102",
        )

    # 4. Deduct usage drains Promo first (5.00) then Top-up (2.50)
    post_deduct_wallet = await service.deduct_usage(
        host_id=host_id,
        cost=Decimal("7.50"),
        room_id="room-test-1",
        interval_index=1,
    )
    assert post_deduct_wallet.promo_credits == Decimal("0.00")
    assert post_deduct_wallet.topup_credits == Decimal("22.50")
    assert post_deduct_wallet.balance == Decimal("22.50")

    # 5. Overdraft attempt raises PaymentRequiredException
    with pytest.raises(PaymentRequiredException, match="Insufficient credits"):
        await service.deduct_usage(
            host_id=host_id,
            cost=Decimal("50.00"),
            room_id="room-test-1",
            interval_index=2,
        )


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


async def test_credit_redis_wallet_delta_avoids_zombie_keys_when_inactive(
    db_session: AsyncSession,
) -> None:
    import fakeredis.aioredis

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    service = WalletService(wallet_repo=WalletRepository(session=db_session), redis_client=redis)

    # Inactive host -> must NOT create a partial zombie hash key in Redis
    await service.credit_redis_wallet_delta_if_active("host-inactive", "TOPUP", Decimal("25.00"))
    assert await redis.exists("wallet:host-inactive:credits") == 0

    # Active host -> increments both target bucket and total cleanly with %.2f formatting
    await redis.hset(
        "wallet:host-active:credits",
        mapping={"promo": "1.00", "plan": "2.00", "topup": "3.00", "total": "6.00"},
    )
    await service.credit_redis_wallet_delta_if_active("host-active", "TOPUP", Decimal("10.30"))
    live = await redis.hgetall("wallet:host-active:credits")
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
