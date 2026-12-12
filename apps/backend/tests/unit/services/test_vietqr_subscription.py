"""Unit tests for the shared VietQR subscription activation / cycle roll (EP03-S3)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import AsyncMock

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.integrations.stripe import MockStripeClient, StripeResourceMissingError
from app.models.plan import CreditLedger, Plan, Subscription
from app.models.user import User
from app.models.wallet import PaymentTransaction, Wallet
from app.repositories.plan_repository import PlanRepository
from app.repositories.wallet_repository import WalletRepository
from app.services.vietqr_subscription import (
    PENDING_STRIPE_CANCEL_KEY,
    activate_vietqr_subscription,
    cancel_replaced_stripe_subscription,
    roll_vietqr_cycle,
)
from app.utils.time import ensure_utc

NOW = datetime(2026, 12, 13, 12, 0, tzinfo=UTC)


async def _seed(
    db_session: AsyncSession,
    host_id: str,
    *,
    plan_credits: Decimal = Decimal("500.00"),
    credits_expire_at: datetime | None = None,
    period_end: datetime | None = None,
    with_sub: bool = True,
) -> Plan:
    plan = await PlanRepository(db_session).get_plan_by_code("PRO")
    if plan is None:
        plan = Plan(
            code="PRO",
            name="Pro",
            price_usd=Decimal("19.00"),
            monthly_credits=Decimal("2000.00"),
            topup_bonus_pct=5,
            entitlements={},
            is_active=True,
            sort_order=1,
        )
        db_session.add(plan)
        await db_session.flush()
    db_session.add(User(id=host_id, email=f"{host_id}@example.com", role="HOST", status="ACTIVE"))
    db_session.add(
        Wallet(
            host_id=host_id,
            plan_credits=plan_credits,
            plan_credits_expires_at=credits_expire_at,
        )
    )
    if with_sub:
        db_session.add(
            Subscription(
                host_id=host_id,
                plan_id=plan.id,
                status="ACTIVE",
                payment_provider="VIETQR",
                current_period_start=NOW - timedelta(days=20),
                current_period_end=period_end or NOW + timedelta(days=10),
            )
        )
    await db_session.commit()
    return plan


def _tx(host_id: str, plan: Plan, code: str, **meta: object) -> PaymentTransaction:
    return PaymentTransaction(
        host_id=host_id,
        transaction_id=code,
        type="SUBSCRIPTION",
        provider="VIETQR",
        amount=plan.monthly_credits,
        credits_granted=plan.monthly_credits,
        bonus_credits=Decimal("0"),
        bucket="PLAN",
        plan_id=plan.id,
        status="SUCCEEDED",
        metadata_json=dict(meta),
    )


async def _ledger(db_session: AsyncSession, host_id: str) -> list[CreditLedger]:
    stmt = select(CreditLedger).where(CreditLedger.host_id == host_id)
    return list((await db_session.execute(stmt)).scalars().all())


async def test_activate_new_subscription_grants_plan_credits_now(db_session: AsyncSession) -> None:
    plan = await _seed(db_session, "vs-new", plan_credits=Decimal("0"), with_sub=False)
    tx = _tx("vs-new", plan, "TR100001")
    db_session.add(tx)
    await db_session.flush()

    activation = await activate_vietqr_subscription(
        plan_repo=PlanRepository(db_session),
        wallet_repo=WalletRepository(db_session),
        tx=tx,
        plan=plan,
        now=NOW,
        grant_description="test",
    )
    await db_session.commit()

    assert activation.granted_now == plan.monthly_credits
    assert activation.plan_redis_delta == plan.monthly_credits
    assert activation.period_end == NOW + timedelta(days=30)
    sub = await PlanRepository(db_session).get_subscription_by_host_id("vs-new")
    assert sub is not None and sub.payment_provider == "VIETQR"
    assert activation.wallet.plan_credits == plan.monthly_credits


async def test_activate_early_renewal_only_extends_period(db_session: AsyncSession) -> None:
    old_end = NOW + timedelta(days=3)
    plan = await _seed(
        db_session, "vs-early", credits_expire_at=old_end, period_end=old_end
    )
    tx = _tx("vs-early", plan, "TR100002")
    db_session.add(tx)
    await db_session.flush()

    activation = await activate_vietqr_subscription(
        plan_repo=PlanRepository(db_session),
        wallet_repo=WalletRepository(db_session),
        tx=tx,
        plan=plan,
        now=NOW,
        grant_description="test",
    )
    await db_session.commit()

    assert activation.granted_now == Decimal("0")
    assert activation.plan_redis_delta == Decimal("0")
    assert activation.period_end == old_end + timedelta(days=30)
    assert activation.wallet.plan_credits == Decimal("500.00")
    assert activation.wallet.plan_credits_expires_at is not None
    assert ensure_utc(activation.wallet.plan_credits_expires_at) == old_end
    assert await _ledger(db_session, "vs-early") == []


async def test_roll_cycle_not_due_before_credit_expiry(db_session: AsyncSession) -> None:
    await _seed(
        db_session,
        "vs-notdue",
        credits_expire_at=NOW + timedelta(hours=1),
        period_end=NOW + timedelta(days=31),
    )
    rolled = await roll_vietqr_cycle(
        plan_repo=PlanRepository(db_session),
        wallet_repo=WalletRepository(db_session),
        host_id="vs-notdue",
        now=NOW,
    )
    assert rolled is None


async def test_roll_cycle_expires_leftover_and_grants_next_cycle(db_session: AsyncSession) -> None:
    boundary = NOW - timedelta(hours=1)
    plan = await _seed(
        db_session,
        "vs-roll",
        credits_expire_at=boundary,
        period_end=boundary + timedelta(days=30),
    )
    rolled = await roll_vietqr_cycle(
        plan_repo=PlanRepository(db_session),
        wallet_repo=WalletRepository(db_session),
        host_id="vs-roll",
        now=NOW,
    )
    assert rolled is not None
    await db_session.commit()
    wallet, plan_delta = rolled

    # The next cycle's grant minus the 500 leftover that expired (no rollover).
    assert plan_delta == plan.monthly_credits - Decimal("500.00")
    assert wallet.plan_credits == plan.monthly_credits
    assert wallet.plan_credits_expires_at is not None
    assert ensure_utc(wallet.plan_credits_expires_at) == boundary + timedelta(days=30)
    sub = await PlanRepository(db_session).get_subscription_by_host_id("vs-roll")
    assert sub is not None and sub.current_period_start is not None
    assert ensure_utc(sub.current_period_start) == boundary
    events = sorted(entry.event_type for entry in await _ledger(db_session, "vs-roll"))
    assert events == ["CREDIT_EXPIRED", "GRANT_PLAN"]

    # Running again in the same cycle grants nothing more.
    assert (
        await roll_vietqr_cycle(
            plan_repo=PlanRepository(db_session),
            wallet_repo=WalletRepository(db_session),
            host_id="vs-roll",
            now=NOW,
        )
        is None
    )


async def test_roll_cycle_skips_missed_cycles_and_caps_at_period_end(
    db_session: AsyncSession,
) -> None:
    # Two cycles prepaid; the sweep missed the first boundary by 31 days.
    boundary = NOW - timedelta(days=31)
    period_end = boundary + timedelta(days=45)
    await _seed(
        db_session, "vs-skip", credits_expire_at=boundary, period_end=period_end
    )
    rolled = await roll_vietqr_cycle(
        plan_repo=PlanRepository(db_session),
        wallet_repo=WalletRepository(db_session),
        host_id="vs-skip",
        now=NOW,
    )
    assert rolled is not None
    wallet, _ = rolled
    assert wallet.plan_credits_expires_at is not None
    assert ensure_utc(wallet.plan_credits_expires_at) == period_end


async def test_cancel_replaced_stripe_subscription_outcomes(db_session: AsyncSession) -> None:
    plan = await _seed(db_session, "vs-cancel")
    ok_tx = _tx("vs-cancel", plan, "TR100003", **{PENDING_STRIPE_CANCEL_KEY: "sub_a"})
    gone_tx = _tx("vs-cancel", plan, "TR100004", **{PENDING_STRIPE_CANCEL_KEY: "sub_b"})
    fail_tx = _tx("vs-cancel", plan, "TR100005", **{PENDING_STRIPE_CANCEL_KEY: "sub_c"})
    db_session.add_all([ok_tx, gone_tx, fail_tx])
    await db_session.commit()

    stripe = MockStripeClient()
    assert await cancel_replaced_stripe_subscription(
        tx=ok_tx, session=db_session, stripe_client=stripe
    )
    assert PENDING_STRIPE_CANCEL_KEY not in ok_tx.metadata_json

    stripe.cancel_subscription = AsyncMock(  # type: ignore[method-assign]
        side_effect=StripeResourceMissingError("No such subscription")
    )
    assert await cancel_replaced_stripe_subscription(
        tx=gone_tx, session=db_session, stripe_client=stripe
    )
    assert PENDING_STRIPE_CANCEL_KEY not in gone_tx.metadata_json

    stripe.cancel_subscription = AsyncMock(side_effect=RuntimeError("down"))  # type: ignore[method-assign]
    assert not await cancel_replaced_stripe_subscription(
        tx=fail_tx, session=db_session, stripe_client=stripe
    )
    assert fail_tx.metadata_json[PENDING_STRIPE_CANCEL_KEY] == "sub_c"

    no_marker = _tx("vs-cancel", plan, "TR100006")
    assert await cancel_replaced_stripe_subscription(
        tx=no_marker, session=db_session, stripe_client=stripe
    )


async def test_activate_early_renewal_sets_missing_credit_expiry_to_current_period_end(
    db_session: AsyncSession,
) -> None:
    old_end = NOW + timedelta(days=3)
    plan = await _seed(db_session, "vs-noexp", credits_expire_at=None, period_end=old_end)
    tx = _tx("vs-noexp", plan, "TR100007")
    db_session.add(tx)
    await db_session.flush()

    activation = await activate_vietqr_subscription(
        plan_repo=PlanRepository(db_session),
        wallet_repo=WalletRepository(db_session),
        tx=tx,
        plan=plan,
        now=NOW,
        grant_description="test",
    )
    await db_session.commit()

    # Without an expiry the sweep would never grant the prepaid next cycle.
    assert activation.wallet.plan_credits_expires_at is not None
    assert ensure_utc(activation.wallet.plan_credits_expires_at) == old_end


async def test_second_early_renewal_keeps_current_cycle_expiry(db_session: AsyncSession) -> None:
    old_end = NOW + timedelta(days=3)
    plan = await _seed(db_session, "vs-twice", credits_expire_at=old_end, period_end=old_end)
    for code in ("TR100008", "TR100009"):
        tx = _tx("vs-twice", plan, code)
        db_session.add(tx)
        await db_session.flush()
        activation = await activate_vietqr_subscription(
            plan_repo=PlanRepository(db_session),
            wallet_repo=WalletRepository(db_session),
            tx=tx,
            plan=plan,
            now=NOW,
            grant_description="test",
        )
        await db_session.commit()

    assert activation.period_end == old_end + timedelta(days=60)
    assert activation.wallet.plan_credits_expires_at is not None
    assert ensure_utc(activation.wallet.plan_credits_expires_at) == old_end
