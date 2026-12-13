"""Request schemas for System Admin Plans, Credit Packs & Dynamic Pricing (ADM-03 / FR-606)."""

from __future__ import annotations

from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.entitlements import PlanEntitlements


class AdminUpdatePlanRequest(BaseModel):
    """Update a fixed subscription plan's commercial terms, status, and entitlements."""

    model_config = ConfigDict(populate_by_name=True, str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=64)
    price_usd: Decimal = Field(alias="priceUsd", ge=Decimal("0"))
    monthly_credits: Decimal = Field(alias="monthlyCredits", ge=Decimal("0"))
    topup_bonus_pct: int = Field(alias="topupBonusPct", ge=0, le=100)
    stripe_price_id: str | None = Field(alias="stripePriceId", default=None, max_length=128)
    is_active: bool = Field(alias="isActive")
    entitlements: PlanEntitlements
    reason: str = Field(min_length=3, max_length=1000)


class AdminUpdateCreditPackRequest(BaseModel):
    """Update a top-up credit pack's price, base credits, and active status."""

    model_config = ConfigDict(populate_by_name=True, str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=64)
    price_usd: Decimal = Field(alias="priceUsd", gt=Decimal("0"))
    base_credits: Decimal = Field(alias="baseCredits", gt=Decimal("0"))
    stripe_price_id: str | None = Field(alias="stripePriceId", default=None, max_length=128)
    is_active: bool = Field(alias="isActive")
    reason: str = Field(min_length=3, max_length=1000)


class AdminUpdatePricingConfigRequest(BaseModel):
    """Create a new versioned dynamic credit pricing & USD->VND exchange rate config."""

    model_config = ConfigDict(populate_by_name=True, str_strip_whitespace=True)

    base_credits_per_min: Decimal | None = Field(
        alias="baseCreditsPerMin", default=None, gt=Decimal("0")
    )
    extra_lang_credits_per_min: Decimal | None = Field(
        alias="extraLangCreditsPerMin", default=None, ge=Decimal("0")
    )
    stt_credits_per_min: Decimal = Field(alias="sttCreditsPerMin", gt=Decimal("0"))
    mt_credits_per_1k_chars: Decimal = Field(alias="mtCreditsPer1kChars", gt=Decimal("0"))
    tts_credits_per_1k_chars: Decimal = Field(alias="ttsCreditsPer1kChars", gt=Decimal("0"))
    listener_credits_per_100_min: Decimal = Field(
        alias="listenerCreditsPer100Min", ge=Decimal("0")
    )
    ai_summary_pro_credits: Decimal = Field(alias="aiSummaryProCredits", ge=Decimal("0"))
    ai_summary_business_credits: Decimal = Field(
        alias="aiSummaryBusinessCredits", ge=Decimal("0")
    )
    stt_cogs_usd_per_min: Decimal = Field(alias="sttCogsUsdPerMin", ge=Decimal("0"))
    mt_cogs_usd_per_1k_chars: Decimal = Field(alias="mtCogsUsdPer1kChars", ge=Decimal("0"))
    tts_cogs_usd_per_1k_chars: Decimal = Field(alias="ttsCogsUsdPer1kChars", ge=Decimal("0"))
    fanout_cogs_usd_per_100_min: Decimal = Field(
        alias="fanoutCogsUsdPer100Min", ge=Decimal("0")
    )
    usd_to_vnd_rate: int = Field(alias="usdToVndRate", ge=1000, le=1_000_000)
    reason: str = Field(min_length=3, max_length=1000)
