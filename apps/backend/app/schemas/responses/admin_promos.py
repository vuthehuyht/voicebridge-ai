"""Response schemas for System Admin Promo Codes CRUD & Analytics (ADM-05 / FR-608)."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class AdminPromoCampaignStats(BaseModel):
    """Aggregated promo grant consumption vs expiration metrics."""

    model_config = ConfigDict(populate_by_name=True)

    total_credits_granted: float = Field(alias="totalCreditsGranted")
    consumed_credits: float = Field(alias="consumedCredits")
    active_remaining_credits: float = Field(alias="activeRemainingCredits")
    expired_credits: float = Field(alias="expiredCredits")
    utilization_rate_pct: float = Field(alias="utilizationRatePct")


class AdminPromoItem(BaseModel):
    """Promo code record with campaign effectiveness statistics."""

    model_config = ConfigDict(populate_by_name=True)

    id: str
    code: str
    promo_type: str = Field(default="CREDIT_GRANT", alias="promoType")
    credit_amount: float = Field(alias="creditAmount")
    discount_type: str | None = Field(default=None, alias="discountType")
    discount_value: float | None = Field(default=None, alias="discountValue")
    applies_to: str | None = Field(default=None, alias="appliesTo")
    min_amount_usd: float | None = Field(default=None, alias="minAmountUsd")
    duration: str | None = None
    duration_in_months: int | None = Field(default=None, alias="durationInMonths")
    stripe_coupon_id: str | None = Field(default=None, alias="stripeCouponId")
    stripe_promotion_code_id: str | None = Field(default=None, alias="stripePromotionCodeId")
    max_redemptions: int = Field(alias="maxRedemptions")
    redemptions_count: int = Field(alias="redemptionsCount")
    expires_at: datetime | None = Field(default=None, alias="expiresAt")
    is_active: bool = Field(alias="isActive")
    created_at: datetime = Field(alias="createdAt")
    stats: AdminPromoCampaignStats


class AdminPromoListResponse(BaseModel):
    """Paginated promo code list for System Admin."""

    model_config = ConfigDict(populate_by_name=True)

    items: list[AdminPromoItem]
    total: int
    page: int
    page_size: int = Field(alias="pageSize")
    total_pages: int = Field(alias="totalPages")
