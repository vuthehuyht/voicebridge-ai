"""Unit tests for Plan, CreditPack, and Subscription response schemas."""

from datetime import UTC, datetime
from decimal import Decimal

from app.schemas.entitlements import PlanEntitlements
from app.schemas.responses.plan import (
    CreditPackListResponse,
    CreditPackResponse,
    PlanListResponse,
    PlanResponse,
    SubscriptionResponse,
    SubscriptionSummaryResponse,
)


def test_plan_and_credit_pack_response_camel_case_serialization() -> None:
    plan_resp = PlanResponse(
        code="PRO",
        name="Pro",
        price_usd=Decimal("19.00"),
        monthly_credits=Decimal("1800.00"),
        topup_bonus_pct=5,
        entitlements=PlanEntitlements(allow_tts=True),
        sort_order=2,
    )
    dumped = PlanListResponse(plans=[plan_resp]).model_dump(by_alias=True)
    assert dumped["plans"][0]["priceUsd"] == Decimal("19.00")
    assert dumped["plans"][0]["monthlyCredits"] == Decimal("1800.00")
    assert dumped["plans"][0]["topupBonusPct"] == 5
    assert dumped["plans"][0]["entitlements"]["allowTts"] is True

    pack = CreditPackResponse(
        code="PACK_M",
        name="Growth Pack",
        price_usd=Decimal("30.00"),
        base_credits=Decimal("3000.00"),
        bonus_pct=10,
        bonus_credits=Decimal("300.00"),
        total_credits=Decimal("3300.00"),
        sort_order=2,
    )
    packs_dumped = CreditPackListResponse(
        plan_code="BUSINESS",
        topup_bonus_pct=10,
        packs=[pack],
    ).model_dump(by_alias=True)
    assert packs_dumped["planCode"] == "BUSINESS"
    assert packs_dumped["packs"][0]["totalCredits"] == Decimal("3300.00")


def test_subscription_response_and_summary_serialization() -> None:
    now = datetime.now(UTC)
    summary = SubscriptionSummaryResponse(
        plan_code="BUSINESS",
        plan_name="Business",
        status="ACTIVE",
        payment_provider="STRIPE",
        current_period_end=now,
        cancel_at_period_end=True,
    ).model_dump(by_alias=True)
    assert summary["planCode"] == "BUSINESS"
    assert summary["cancelAtPeriodEnd"] is True

    full = SubscriptionResponse(
        plan_code="BUSINESS",
        plan_name="Business",
        status="PAST_DUE",
        payment_provider="STRIPE",
        current_period_start=now,
        current_period_end=now,
        past_due_since=now,
        cancel_at_period_end=False,
        scheduled_plan_code="FREE",
        entitlements=PlanEntitlements(allow_auto_topup=True),
    ).model_dump(by_alias=True)
    assert full["pastDueSince"] == now
    assert full["scheduledPlanCode"] == "FREE"
    assert full["entitlements"]["allowAutoTopup"] is True
