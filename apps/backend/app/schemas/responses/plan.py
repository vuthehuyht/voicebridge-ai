"""Response Schemas for Plans, Credit Packs, and Host Subscriptions."""

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.entitlements import PlanEntitlements


class PlanResponse(BaseModel):
    """Public representation of a fixed monthly subscription plan."""

    code: str
    name: str
    price_usd: Decimal = Field(..., alias="priceUsd")
    monthly_credits: Decimal = Field(..., alias="monthlyCredits")
    topup_bonus_pct: int = Field(..., alias="topupBonusPct")
    entitlements: PlanEntitlements
    sort_order: int = Field(..., alias="sortOrder")

    model_config = ConfigDict(populate_by_name=True)


class PlanListResponse(BaseModel):
    """Collection of active subscription plans."""

    plans: list[PlanResponse]


class CreditPackResponse(BaseModel):
    """Fixed top-up credit pack with host-specific tier bonus pre-calculated."""

    code: str
    name: str
    price_usd: Decimal = Field(..., alias="priceUsd")
    base_credits: Decimal = Field(..., alias="baseCredits")
    bonus_pct: int = Field(..., alias="bonusPct")
    bonus_credits: Decimal = Field(..., alias="bonusCredits")
    total_credits: Decimal = Field(..., alias="totalCredits")
    sort_order: int = Field(..., alias="sortOrder")

    model_config = ConfigDict(populate_by_name=True)


class CreditPackListResponse(BaseModel):
    """Collection of active credit packs tailored to the authenticated host's plan."""

    plan_code: str = Field(..., alias="planCode")
    topup_bonus_pct: int = Field(..., alias="topupBonusPct")
    packs: list[CreditPackResponse]

    model_config = ConfigDict(populate_by_name=True)


class SubscriptionSummaryResponse(BaseModel):
    """Compact subscription summary embedded inside GET /api/v1/users/me."""

    plan_code: str = Field(..., alias="planCode")
    plan_name: str = Field(..., alias="planName")
    status: str
    payment_provider: str = Field(..., alias="paymentProvider")
    current_period_end: datetime | None = Field(default=None, alias="currentPeriodEnd")
    cancel_at_period_end: bool = Field(default=False, alias="cancelAtPeriodEnd")

    model_config = ConfigDict(populate_by_name=True)


class SubscriptionResponse(BaseModel):
    """Full subscription state returned by GET/POST /api/v1/subscriptions/*."""

    plan_code: str = Field(..., alias="planCode")
    plan_name: str = Field(..., alias="planName")
    status: str
    payment_provider: str = Field(..., alias="paymentProvider")
    current_period_start: datetime | None = Field(default=None, alias="currentPeriodStart")
    current_period_end: datetime | None = Field(default=None, alias="currentPeriodEnd")
    past_due_since: datetime | None = Field(default=None, alias="pastDueSince")
    cancel_at_period_end: bool = Field(default=False, alias="cancelAtPeriodEnd")
    scheduled_plan_code: str | None = Field(default=None, alias="scheduledPlanCode")
    entitlements: PlanEntitlements

    model_config = ConfigDict(populate_by_name=True)
