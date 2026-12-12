"""Request Schemas for Wallet Settings, Promo Redemption, Stripe Checkout, and Auto Top-up."""

from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class UpdateWalletSettingsRequest(BaseModel):
    """Toggle cost-protection wallet preferences (PATCH /api/v1/wallets/me/settings)."""

    auto_degrade_tts: bool = Field(..., alias="autoDegradeTts")

    model_config = ConfigDict(populate_by_name=True)


class PromoRedeemRequest(BaseModel):
    """Redeem a promotional credit code into the host's PROMO bucket."""

    code: str = Field(..., min_length=2, max_length=32)

    @field_validator("code")
    @classmethod
    def _normalize_code(cls, value: str) -> str:
        normalized = value.strip().upper()
        if not normalized:
            raise ValueError("Promo code must not be empty")
        return normalized


class SubscriptionCheckoutRequest(BaseModel):
    """Create a Stripe or VietQR Checkout Session for a fixed monthly subscription plan."""

    plan_code: str = Field(..., alias="planCode", min_length=2, max_length=32)
    provider: Literal["STRIPE", "VIETQR"] = "STRIPE"
    success_url: str | None = Field(default=None, alias="successUrl", max_length=1024)
    cancel_url: str | None = Field(default=None, alias="cancelUrl", max_length=1024)

    model_config = ConfigDict(populate_by_name=True)

    @field_validator("plan_code")
    @classmethod
    def _normalize_plan_code(cls, value: str) -> str:
        return value.strip().upper()


class SubscriptionDowngradeRequest(BaseModel):
    """Schedule a lower paid plan to start at the end of the current billing period."""

    plan_code: str = Field(..., alias="planCode", min_length=2, max_length=32)

    model_config = ConfigDict(populate_by_name=True)

    @field_validator("plan_code")
    @classmethod
    def _normalize_plan_code(cls, value: str) -> str:
        return value.strip().upper()


class WalletTopupRequest(BaseModel):
    """Create a Stripe or VietQR Checkout Session for a fixed one-time Credit Pack."""

    pack_code: str = Field(..., alias="packCode", min_length=2, max_length=32)
    provider: Literal["STRIPE", "VIETQR"] = "STRIPE"
    success_url: str | None = Field(default=None, alias="successUrl", max_length=1024)
    cancel_url: str | None = Field(default=None, alias="cancelUrl", max_length=1024)

    model_config = ConfigDict(populate_by_name=True)

    @field_validator("pack_code")
    @classmethod
    def _normalize_pack_code(cls, value: str) -> str:
        return value.strip().upper()


class ConfirmPaymentMethodRequest(BaseModel):
    """Confirm and save a Stripe PaymentMethod as default for off-session Auto Top-up."""

    payment_method_id: str = Field(
        ..., alias="paymentMethodId", min_length=3, max_length=128
    )

    model_config = ConfigDict(populate_by_name=True)


class UpdateAutoTopupRequest(BaseModel):
    """Enable, disable, or update Auto Top-up threshold and credit pack (BUSINESS+)."""

    enabled: bool
    threshold_credits: Decimal | None = Field(
        default=None,
        alias="thresholdCredits",
        ge=Decimal("100.00"),
        le=Decimal("100000.00"),
    )
    pack_code: str | None = Field(default=None, alias="packCode", min_length=2, max_length=32)
    payment_method_id: str | None = Field(
        default=None, alias="paymentMethodId", min_length=3, max_length=128
    )

    model_config = ConfigDict(populate_by_name=True)

    @field_validator("pack_code")
    @classmethod
    def _normalize_pack_code(cls, value: str | None) -> str | None:
        return value.strip().upper() if value is not None else None
