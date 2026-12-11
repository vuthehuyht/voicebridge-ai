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
    credit_amount: float = Field(alias="creditAmount")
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
