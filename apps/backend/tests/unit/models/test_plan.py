"""Unit tests for Plan, Subscription, CreditPack, CreditLedger, and 3-bucket Wallet ORM models."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.plan import CreditLedger, CreditPack, Plan, Subscription
from app.models.user import User
from app.models.wallet import Wallet


async def test_wallet_three_buckets_total_and_non_negative_constraint(
    db_session: AsyncSession,
) -> None:
    user = User(id="usr-bucket-1", email="bucket@example.com")
    db_session.add(user)
    await db_session.flush()

    wallet = Wallet(
        host_id=user.id,
        promo_credits=Decimal("200.00"),
        promo_expires_at=datetime.now(UTC) + timedelta(days=30),
        plan_credits=Decimal("1800.00"),
        topup_credits=Decimal("1000.00"),
    )
    db_session.add(wallet)
    await db_session.flush()

    assert wallet.total_credits == Decimal("3000.00")
    assert wallet.balance == Decimal("3000.00")

    bad_user = User(id="usr-bucket-bad", email="bad@example.com")
    db_session.add(bad_user)
    await db_session.flush()

    bad_wallet = Wallet(host_id=bad_user.id, promo_credits=Decimal("-1.00"))
    db_session.add(bad_wallet)
    with pytest.raises(IntegrityError):
        await db_session.flush()
    await db_session.rollback()


async def test_plan_subscription_credit_pack_and_ledger_persistence(
    db_session: AsyncSession,
) -> None:
    plan = Plan(
        code="TEST_PRO",
        name="Test Pro",
        price_usd=Decimal("19.00"),
        monthly_credits=Decimal("1800.00"),
        topup_bonus_pct=5,
        entitlements={"allowTts": True},
        sort_order=2,
    )
    pack = CreditPack(
        code="TEST_PACK_S",
        name="Test Starter",
        price_usd=Decimal("10.00"),
        base_credits=Decimal("1000.00"),
        sort_order=1,
    )
    user = User(id="usr-plan-1", email="plan@example.com")
    db_session.add_all([plan, pack, user])
    await db_session.flush()

    sub = Subscription(
        host_id=user.id,
        plan_id=plan.id,
        status="ACTIVE",
        payment_provider="STRIPE",
        current_period_start=datetime.now(UTC),
        current_period_end=datetime.now(UTC) + timedelta(days=30),
    )
    ledger = CreditLedger(
        host_id=user.id,
        event_type="GRANT_SUBSCRIPTION",
        reference_id="sub_tx_1",
        description="PRO monthly credit grant",
        credits_delta=Decimal("1800.00"),
        bucket_breakdown={"promo": "0.00", "plan": "1800.00", "topup": "0.00"},
        balance_after=Decimal("1800.00"),
    )
    db_session.add_all([sub, ledger])
    await db_session.flush()

    assert sub.plan_id == plan.id
    assert ledger.credits_delta == Decimal("1800.00")


async def test_credit_ledger_allows_one_room_usage_row_per_room(
    db_session: AsyncSession,
) -> None:
    user = User(id="usr-room-usage-uq", email="room_usage_uq@example.com")
    db_session.add(user)
    await db_session.flush()

    def _entry(event_type: str, reference_id: str) -> CreditLedger:
        return CreditLedger(
            host_id=user.id,
            event_type=event_type,
            reference_id=reference_id,
            description="test",
            credits_delta=Decimal("-1.00"),
            balance_after=Decimal("10.00"),
        )

    # Other event types may repeat a reference; ROOM_USAGE for another room is fine.
    db_session.add_all(
        [
            _entry("ROOM_USAGE", "rm-uq-1"),
            _entry("ROOM_USAGE", "rm-uq-2"),
            _entry("ADMIN_ADJUSTMENT", "rm-uq-1"),
            _entry("ADMIN_ADJUSTMENT", "rm-uq-1"),
        ]
    )
    await db_session.flush()

    db_session.add(_entry("ROOM_USAGE", "rm-uq-1"))
    with pytest.raises(IntegrityError):
        await db_session.flush()
    await db_session.rollback()
