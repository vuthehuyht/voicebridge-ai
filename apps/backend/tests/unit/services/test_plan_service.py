"""Unit tests for PlanService (app.services.plan_service)."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BadRequestException
from app.models.plan import Subscription
from app.models.user import User
from app.repositories.plan_repository import PlanRepository
from app.services.plan_service import PlanService


async def test_plan_service_list_plans_and_credit_packs_bonus(db_session: AsyncSession) -> None:
    plan_repo = PlanRepository(session=db_session)
    service = PlanService(plan_repo=plan_repo)

    plans_resp = await service.list_plans()
    assert [p.code for p in plans_resp.plans] == ["FREE", "PRO", "BUSINESS", "ENTERPRISE"]

    biz_plan = await plan_repo.get_plan_by_code("BUSINESS")
    assert biz_plan is not None
    user = User(id="host-ps-1", email="ps1@example.com")
    db_session.add(user)
    await db_session.flush()
    await plan_repo.create_subscription(
        Subscription(host_id=user.id, plan_id=biz_plan.id, status="ACTIVE")
    )

    packs_resp = await service.list_credit_packs(user.id)
    assert packs_resp.plan_code == "BUSINESS"
    assert packs_resp.topup_bonus_pct == 10
    assert [(p.code, p.bonus_credits, p.total_credits) for p in packs_resp.packs] == [
        ("PACK_S", Decimal("100.00"), Decimal("1100.00")),
        ("PACK_M", Decimal("300.00"), Decimal("3300.00")),
        ("PACK_L", Decimal("1000.00"), Decimal("11000.00")),
    ]


async def test_plan_service_cancel_subscription_rules(db_session: AsyncSession) -> None:
    plan_repo = PlanRepository(session=db_session)
    service = PlanService(plan_repo=plan_repo)

    free_plan = await plan_repo.get_plan_by_code("FREE")
    pro_plan = await plan_repo.get_plan_by_code("PRO")
    assert free_plan is not None and pro_plan is not None

    u_free = User(id="host-ps-free", email="ps_free@example.com")
    u_pro = User(id="host-ps-pro", email="ps_pro@example.com")
    db_session.add_all([u_free, u_pro])
    await db_session.flush()

    await plan_repo.create_subscription(Subscription(host_id=u_free.id, plan_id=free_plan.id))
    await plan_repo.create_subscription(
        Subscription(
            host_id=u_pro.id,
            plan_id=pro_plan.id,
            status="ACTIVE",
            payment_provider="STRIPE",
            current_period_start=datetime.now(UTC),
            current_period_end=datetime.now(UTC) + timedelta(days=30),
        )
    )

    with pytest.raises(BadRequestException, match="FREE"):
        await service.cancel_subscription(u_free.id)

    canceled = await service.cancel_subscription(u_pro.id)
    assert canceled.plan_code == "PRO"
    assert canceled.cancel_at_period_end is True
    assert canceled.scheduled_plan_code == "FREE"

    # Calling cancel a second time is idempotent
    canceled_again = await service.cancel_subscription(u_pro.id)
    assert canceled_again.cancel_at_period_end is True
    assert canceled_again.scheduled_plan_code == "FREE"


async def test_plan_service_cancel_rejects_already_cancelled_subscription(
    db_session: AsyncSession,
) -> None:
    plan_repo = PlanRepository(session=db_session)
    service = PlanService(plan_repo=plan_repo)
    pro_plan = await plan_repo.get_plan_by_code("PRO")
    assert pro_plan is not None

    user = User(id="host-ps-cancelled", email="ps_cancelled@example.com")
    db_session.add(user)
    await db_session.flush()
    await plan_repo.create_subscription(
        Subscription(host_id=user.id, plan_id=pro_plan.id, status="CANCELLED")
    )

    with pytest.raises(BadRequestException, match="already cancelled"):
        await service.cancel_subscription(user.id)


async def test_plan_service_get_my_subscription_normalizes_cancelled_to_clean_free(
    db_session: AsyncSession,
) -> None:
    plan_repo = PlanRepository(session=db_session)
    service = PlanService(plan_repo=plan_repo)
    pro_plan = await plan_repo.get_plan_by_code("PRO")
    assert pro_plan is not None

    user = User(id="host-ps-cancelled-get", email="ps_cancelled_get@example.com")
    db_session.add(user)
    await db_session.flush()
    await plan_repo.create_subscription(
        Subscription(
            host_id=user.id,
            plan_id=pro_plan.id,
            status="CANCELLED",
            payment_provider="STRIPE",
            current_period_end=datetime.now(UTC) - timedelta(days=5),
        )
    )

    resp = await service.get_my_subscription(user.id)
    assert resp.plan_code == "FREE"
    assert resp.status == "ACTIVE"
    assert resp.payment_provider == "SYSTEM"
    assert resp.current_period_end is None
    assert resp.entitlements.allow_tts is False


async def test_plan_service_cancel_propagates_to_stripe_once(
    db_session: AsyncSession,
) -> None:
    from app.integrations.stripe import MockStripeClient

    plan_repo = PlanRepository(session=db_session)
    stripe_mock = MockStripeClient()
    service = PlanService(plan_repo=plan_repo, stripe_client=stripe_mock)
    pro_plan = await plan_repo.get_plan_by_code("PRO")
    assert pro_plan is not None

    user = User(id="host-ps-stripe", email="ps_stripe@example.com")
    db_session.add(user)
    await db_session.flush()
    await plan_repo.create_subscription(
        Subscription(
            host_id=user.id,
            plan_id=pro_plan.id,
            status="ACTIVE",
            payment_provider="STRIPE",
            external_subscription_id="sub_unit_cancel_1",
            current_period_start=datetime.now(UTC),
            current_period_end=datetime.now(UTC) + timedelta(days=30),
        )
    )

    await service.cancel_subscription(user.id)
    assert stripe_mock.cancel_at_period_end_updates == [("sub_unit_cancel_1", True)]

    # Second call is idempotent and does not call Stripe again
    await service.cancel_subscription(user.id)
    assert stripe_mock.cancel_at_period_end_updates == [("sub_unit_cancel_1", True)]


async def _business_stripe_host(
    db_session: AsyncSession,
    host_id: str,
    *,
    provider: str = "STRIPE",
    cancel_at_period_end: bool = False,
) -> PlanRepository:
    plan_repo = PlanRepository(session=db_session)
    biz_plan = await plan_repo.get_plan_by_code("BUSINESS")
    pro_plan = await plan_repo.get_plan_by_code("PRO")
    free_plan = await plan_repo.get_plan_by_code("FREE")
    assert biz_plan is not None and pro_plan is not None and free_plan is not None
    pro_plan.stripe_price_id = "price_pro_monthly"
    db_session.add(User(id=host_id, email=f"{host_id}@example.com"))
    await db_session.flush()
    await plan_repo.create_subscription(
        Subscription(
            host_id=host_id,
            plan_id=biz_plan.id,
            status="ACTIVE",
            payment_provider=provider,
            external_subscription_id=f"sub_{host_id}" if provider == "STRIPE" else None,
            current_period_start=datetime.now(UTC),
            current_period_end=datetime.now(UTC) + timedelta(days=30),
            cancel_at_period_end=cancel_at_period_end,
            scheduled_plan_id=free_plan.id if cancel_at_period_end else None,
        )
    )
    await db_session.commit()
    return plan_repo


async def test_schedule_downgrade_keeps_the_plan_and_swaps_the_stripe_price(
    db_session: AsyncSession,
) -> None:
    from app.integrations.stripe import MockStripeClient

    # Scheduling a lower plan also replaces a pending cancellation to FREE.
    plan_repo = await _business_stripe_host(db_session, "host-down", cancel_at_period_end=True)
    stripe_mock = MockStripeClient()
    service = PlanService(plan_repo=plan_repo, stripe_client=stripe_mock)

    resp = await service.schedule_downgrade("host-down", "PRO")

    assert (resp.plan_code, resp.scheduled_plan_code, resp.cancel_at_period_end) == (
        "BUSINESS",
        "PRO",
        False,
    )
    assert stripe_mock.price_changes == [("sub_host-down", "price_pro_monthly")]


@pytest.mark.parametrize("target", ["BUSINESS", "ENTERPRISE", "FREE"])
async def test_schedule_downgrade_rejects_anything_but_a_lower_paid_plan(
    db_session: AsyncSession, target: str
) -> None:
    from app.core.exceptions import PlanDowngradeNotAvailableException
    from app.integrations.stripe import MockStripeClient

    plan_repo = await _business_stripe_host(db_session, f"host-not-down-{target.lower()}")
    stripe_mock = MockStripeClient()
    service = PlanService(plan_repo=plan_repo, stripe_client=stripe_mock)

    with pytest.raises(PlanDowngradeNotAvailableException):
        await service.schedule_downgrade(f"host-not-down-{target.lower()}", target)
    assert stripe_mock.price_changes == []


async def test_schedule_downgrade_needs_a_stripe_subscription_and_a_stripe_price(
    db_session: AsyncSession,
) -> None:
    from app.core.exceptions import (
        PlanDowngradeNotAvailableException,
        PlanStripePriceNotConfiguredException,
    )
    from app.integrations.stripe import MockStripeClient

    plan_repo = await _business_stripe_host(db_session, "host-vietqr", provider="VIETQR")
    stripe_mock = MockStripeClient()
    service = PlanService(plan_repo=plan_repo, stripe_client=stripe_mock)
    with pytest.raises(PlanDowngradeNotAvailableException):
        await service.schedule_downgrade("host-vietqr", "PRO")

    await _business_stripe_host(db_session, "host-no-price")
    pro_plan = await plan_repo.get_plan_by_code("PRO")
    assert pro_plan is not None
    pro_plan.stripe_price_id = None
    await db_session.commit()
    with pytest.raises(PlanStripePriceNotConfiguredException):
        await service.schedule_downgrade("host-no-price", "PRO")
    assert stripe_mock.price_changes == []


async def test_schedule_downgrade_calls_stripe_only_when_the_schedule_changes(
    db_session: AsyncSession,
) -> None:
    from app.integrations.stripe import MockStripeClient

    plan_repo = await _business_stripe_host(db_session, "host-down-twice")
    stripe_mock = MockStripeClient()
    service = PlanService(plan_repo=plan_repo, stripe_client=stripe_mock)

    await service.schedule_downgrade("host-down-twice", "PRO")
    resp = await service.schedule_downgrade("host-down-twice", "PRO")

    assert resp.scheduled_plan_code == "PRO"
    assert stripe_mock.price_changes == [("sub_host-down-twice", "price_pro_monthly")]


async def test_cancel_scheduled_downgrade_restores_the_current_price(
    db_session: AsyncSession,
) -> None:
    from app.integrations.stripe import MockStripeClient

    plan_repo = await _business_stripe_host(db_session, "host-undo")
    biz_plan = await plan_repo.get_plan_by_code("BUSINESS")
    assert biz_plan is not None
    biz_plan.stripe_price_id = "price_business_monthly"
    await db_session.commit()
    stripe_mock = MockStripeClient()
    service = PlanService(plan_repo=plan_repo, stripe_client=stripe_mock)
    await service.schedule_downgrade("host-undo", "PRO")

    resp = await service.cancel_scheduled_downgrade("host-undo")

    assert (resp.plan_code, resp.scheduled_plan_code, resp.cancel_at_period_end) == (
        "BUSINESS",
        None,
        False,
    )
    assert stripe_mock.price_changes == [
        ("sub_host-undo", "price_pro_monthly"),
        ("sub_host-undo", "price_business_monthly"),
    ]


async def test_cancel_scheduled_downgrade_needs_a_scheduled_paid_plan_and_a_price(
    db_session: AsyncSession,
) -> None:
    from app.core.exceptions import (
        PlanDowngradeNotAvailableException,
        PlanStripePriceNotConfiguredException,
    )
    from app.integrations.stripe import MockStripeClient

    # A pending cancellation (scheduled FREE) is undone by checkout, not by this route.
    plan_repo = await _business_stripe_host(db_session, "host-undo-none", cancel_at_period_end=True)
    stripe_mock = MockStripeClient()
    service = PlanService(plan_repo=plan_repo, stripe_client=stripe_mock)
    with pytest.raises(PlanDowngradeNotAvailableException):
        await service.cancel_scheduled_downgrade("host-undo-none")

    await _business_stripe_host(db_session, "host-undo-no-price")
    await service.schedule_downgrade("host-undo-no-price", "PRO")
    with pytest.raises(PlanStripePriceNotConfiguredException):
        await service.cancel_scheduled_downgrade("host-undo-no-price")
    assert stripe_mock.price_changes == [("sub_host-undo-no-price", "price_pro_monthly")]


async def test_plan_changes_take_the_host_change_lock_before_reading_the_subscription(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.integrations.stripe import MockStripeClient

    plan_repo = await _business_stripe_host(db_session, "host-lock-order")
    biz_plan = await plan_repo.get_plan_by_code("BUSINESS")
    assert biz_plan is not None
    biz_plan.stripe_price_id = "price_business_monthly"
    await db_session.commit()
    calls: list[str] = []
    real_lock = plan_repo.lock_subscription_changes
    real_get = plan_repo.get_subscription_by_host_id

    async def _lock(host_id: str) -> None:
        calls.append("lock")
        await real_lock(host_id)

    async def _get(host_id: str, **kwargs):  # type: ignore[no-untyped-def]
        calls.append("get")
        return await real_get(host_id, **kwargs)

    monkeypatch.setattr(plan_repo, "lock_subscription_changes", _lock)
    monkeypatch.setattr(plan_repo, "get_subscription_by_host_id", _get)
    service = PlanService(plan_repo=plan_repo, stripe_client=MockStripeClient())

    await service.schedule_downgrade("host-lock-order", "PRO")
    await service.cancel_scheduled_downgrade("host-lock-order")
    await service.cancel_subscription("host-lock-order")

    assert calls == ["lock", "get", "get"] * 3
