"""Request schemas for System Admin Promo Codes CRUD (ADM-05 / FR-608)."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.utils.time import ensure_utc

PromoType = Literal["CREDIT_GRANT", "STRIPE_DISCOUNT"]
DiscountType = Literal["PERCENT", "AMOUNT_USD"]
PromoAppliesTo = Literal["SUBSCRIPTION", "TOPUP", "BOTH"]
StripeCouponDuration = Literal["once", "repeating"]


class AdminCreatePromoRequest(BaseModel):
    """Create a new CREDIT_GRANT voucher or STRIPE_DISCOUNT checkout promo code."""

    model_config = ConfigDict(populate_by_name=True, str_strip_whitespace=True)

    code: str = Field(min_length=3, max_length=32, pattern=r"^[A-Za-z0-9_-]+$")
    promo_type: PromoType = Field(default="CREDIT_GRANT", alias="promoType")
    credit_amount: Decimal | None = Field(
        default=None, alias="creditAmount", ge=Decimal("0"), le=Decimal("1000000")
    )
    discount_type: DiscountType | None = Field(default=None, alias="discountType")
    discount_value: Decimal | None = Field(
        default=None, alias="discountValue", gt=Decimal("0"), le=Decimal("10000")
    )
    applies_to: PromoAppliesTo | None = Field(default=None, alias="appliesTo")
    min_amount_usd: Decimal | None = Field(
        default=None, alias="minAmountUsd", ge=Decimal("0"), le=Decimal("100000")
    )
    duration: StripeCouponDuration = "once"
    duration_in_months: int | None = Field(
        default=None, alias="durationInMonths", ge=1, le=12
    )
    max_redemptions: int = Field(alias="maxRedemptions", ge=1, le=1_000_000)
    expires_at: datetime | None = Field(default=None, alias="expiresAt")
    is_active: bool = Field(default=True, alias="isActive")
    reason: str = Field(min_length=3, max_length=1000)

    @model_validator(mode="after")
    def _validate_by_promo_type(self) -> AdminCreatePromoRequest:
        if self.promo_type == "CREDIT_GRANT":
            if self.credit_amount is None or self.credit_amount <= Decimal("0"):
                raise ValueError("creditAmount must be > 0 for CREDIT_GRANT promo codes")
            return self

        if self.discount_type is None or self.discount_value is None:
            raise ValueError("discountType and discountValue are required for STRIPE_DISCOUNT")
        if self.discount_type == "PERCENT" and self.discount_value > Decimal("100"):
            raise ValueError("PERCENT discountValue must not exceed 100")
        if self.applies_to is None:
            raise ValueError("appliesTo is required for STRIPE_DISCOUNT")
        if self.duration == "repeating":
            if self.applies_to != "SUBSCRIPTION":
                raise ValueError(
                    "repeating duration is only supported when appliesTo is SUBSCRIPTION"
                )
            if self.duration_in_months is None:
                raise ValueError("durationInMonths is required when duration is repeating")
        elif self.duration_in_months is not None:
            raise ValueError("durationInMonths is only valid when duration is repeating")
        if self.expires_at is not None and ensure_utc(self.expires_at) <= datetime.now(UTC):
            raise ValueError("expiresAt must be in the future for STRIPE_DISCOUNT promo codes")
        return self


class AdminUpdatePromoRequest(BaseModel):
    """Update an existing promotional code or toggle active status."""

    model_config = ConfigDict(populate_by_name=True, str_strip_whitespace=True)

    credit_amount: Decimal | None = Field(
        default=None, alias="creditAmount", gt=Decimal("0"), le=Decimal("1000000")
    )
    max_redemptions: int | None = Field(default=None, alias="maxRedemptions", ge=1, le=1_000_000)
    expires_at: datetime | None = Field(default=None, alias="expiresAt")
    clear_expires_at: bool = Field(default=False, alias="clearExpiresAt")
    is_active: bool | None = Field(default=None, alias="isActive")
    reason: str = Field(min_length=3, max_length=1000)
