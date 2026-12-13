"""Response schemas for System Admin Plans, Credit Packs & Dynamic Pricing (ADM-03 / FR-606)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class AdminPlanItem(BaseModel):
    """Subscription plan representation for Admin management."""

    model_config = ConfigDict(populate_by_name=True)

    id: str
    code: str
    name: str
    price_usd: float = Field(serialization_alias="priceUsd")
    monthly_credits: float = Field(serialization_alias="monthlyCredits")
    topup_bonus_pct: int = Field(serialization_alias="topupBonusPct")
    entitlements: dict[str, Any]
    stripe_price_id: str | None = Field(serialization_alias="stripePriceId")
    is_active: bool = Field(serialization_alias="isActive")
    sort_order: int = Field(serialization_alias="sortOrder")
    updated_at: datetime = Field(serialization_alias="updatedAt")


class AdminPlanListResponse(BaseModel):
    """All subscription plans ordered by sort_order."""

    model_config = ConfigDict(populate_by_name=True)

    items: list[AdminPlanItem]


class AdminCreditPackItem(BaseModel):
    """Top-up credit pack representation for Admin management."""

    model_config = ConfigDict(populate_by_name=True)

    id: str
    code: str
    name: str
    price_usd: float = Field(serialization_alias="priceUsd")
    base_credits: float = Field(serialization_alias="baseCredits")
    stripe_price_id: str | None = Field(serialization_alias="stripePriceId")
    is_active: bool = Field(serialization_alias="isActive")
    sort_order: int = Field(serialization_alias="sortOrder")
    updated_at: datetime = Field(serialization_alias="updatedAt")


class AdminCreditPackListResponse(BaseModel):
    """All top-up credit packs ordered by sort_order."""

    model_config = ConfigDict(populate_by_name=True)

    items: list[AdminCreditPackItem]


class AdminPricingConfigItem(BaseModel):
    """Versioned dynamic credit pricing & USD->VND rate snapshot."""

    model_config = ConfigDict(populate_by_name=True)

    id: str
    version: int
    is_active: bool = Field(serialization_alias="isActive")
    base_credits_per_min: float = Field(serialization_alias="baseCreditsPerMin")
    extra_lang_credits_per_min: float = Field(serialization_alias="extraLangCreditsPerMin")
    stt_credits_per_min: float = Field(serialization_alias="sttCreditsPerMin")
    mt_credits_per_1k_chars: float = Field(serialization_alias="mtCreditsPer1kChars")
    tts_credits_per_1k_chars: float = Field(serialization_alias="ttsCreditsPer1kChars")
    listener_credits_per_100_min: float = Field(serialization_alias="listenerCreditsPer100Min")
    ai_summary_pro_credits: float = Field(serialization_alias="aiSummaryProCredits")
    ai_summary_business_credits: float = Field(serialization_alias="aiSummaryBusinessCredits")
    stt_cogs_usd_per_min: float = Field(serialization_alias="sttCogsUsdPerMin")
    mt_cogs_usd_per_1k_chars: float = Field(serialization_alias="mtCogsUsdPer1kChars")
    tts_cogs_usd_per_1k_chars: float = Field(serialization_alias="ttsCogsUsdPer1kChars")
    fanout_cogs_usd_per_100_min: float = Field(serialization_alias="fanoutCogsUsdPer100Min")
    usd_to_vnd_rate: int = Field(serialization_alias="usdToVndRate")
    effective_from: datetime = Field(serialization_alias="effectiveFrom")
    created_by: str | None = Field(serialization_alias="createdBy")
    reason: str
    created_at: datetime = Field(serialization_alias="createdAt")


class AdminPricingResponse(BaseModel):
    """Current active pricing config and version history."""

    model_config = ConfigDict(populate_by_name=True)

    active: AdminPricingConfigItem | None
    history: list[AdminPricingConfigItem]
