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
