"""Request schemas for System Admin Host 360°, Wallet & Anti-Abuse (ADM-02 / FR-605)."""

from __future__ import annotations

from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.utils.credits import TWO_DP, ZERO_CREDITS


class AdminHostStatusRequest(BaseModel):
    """Suspend or re-activate a host account with a mandatory audit reason."""

    model_config = ConfigDict(populate_by_name=True)

    status: Literal["ACTIVE", "SUSPENDED"]
    reason: str = Field(min_length=3, max_length=1000)


class AdminHostSubscriptionRequest(BaseModel):
    """Assign or extend a manual B2B subscription plan for a host."""

    model_config = ConfigDict(populate_by_name=True)

    plan_code: str = Field(alias="planCode", min_length=2, max_length=32)
    duration_days: int = Field(alias="durationDays", ge=1, le=3650)
    grant_monthly_credits: bool = Field(alias="grantMonthlyCredits", default=True)
    reason: str = Field(min_length=3, max_length=1000)


class AdminWalletAdjustRequest(BaseModel):
    """Credit or debit a specific wallet bucket (`PROMO`, `PLAN`, or `TOPUP`)."""

    model_config = ConfigDict(populate_by_name=True)

    bucket: Literal["PROMO", "PLAN", "TOPUP"]
    credits_delta: Decimal = Field(alias="creditsDelta")
    expires_days: int | None = Field(alias="expiresDays", default=None, ge=1, le=3650)
    reason: str = Field(min_length=3, max_length=1000)

    @field_validator("credits_delta")
    @classmethod
    def validate_non_zero_delta(cls, value: Decimal) -> Decimal:
        normalized = value.quantize(TWO_DP)
        if normalized == ZERO_CREDITS:
            raise ValueError("creditsDelta must be non-zero")
        return normalized


class AdminAntiAbuseDomainsRequest(BaseModel):
    """Add or remove custom disposable email domains from the Redis blocklist."""

    model_config = ConfigDict(populate_by_name=True)

    add_domains: list[str] = Field(alias="addDomains", default_factory=list)
    remove_domains: list[str] = Field(alias="removeDomains", default_factory=list)
    reason: str = Field(min_length=3, max_length=1000)


class AdminReasonRequest(BaseModel):
    """Generic body for admin write actions requiring only an audit reason."""

    model_config = ConfigDict(populate_by_name=True)

    reason: str = Field(min_length=3, max_length=1000)
