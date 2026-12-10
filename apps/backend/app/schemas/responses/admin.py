"""Response schemas for System Admin Executive Dashboard (ADM-01 / FR-604)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class AdminRevenueByProviderResponse(BaseModel):
    """Realized net USD revenue split by payment provider."""

    model_config = ConfigDict(populate_by_name=True)

    stripe_usd: float = Field(serialization_alias="stripeUsd")
    vietqr_usd: float = Field(serialization_alias="vietqrUsd")


class AdminRevenueOverviewResponse(BaseModel):
    """Realized USD revenue summary across subscriptions, top-ups, and refunds."""

    model_config = ConfigDict(populate_by_name=True)

    total_usd: float = Field(serialization_alias="totalUsd")
    subscription_usd: float = Field(serialization_alias="subscriptionUsd")
    topup_usd: float = Field(serialization_alias="topupUsd")
    refund_usd: float = Field(serialization_alias="refundUsd")
    by_provider: AdminRevenueByProviderResponse = Field(serialization_alias="byProvider")
    transaction_count: int = Field(serialization_alias="transactionCount")


class AdminCreditOverviewResponse(BaseModel):
    """Platform credit issuance, consumption, and expiration (breakage) in the period."""

    model_config = ConfigDict(populate_by_name=True)

    granted: float
    consumed: float
    expired: float
    net_delta: float = Field(serialization_alias="netDelta")


class AdminCogsOverviewResponse(BaseModel):
    """Actual AI & fan-out COGS in USD across realtime pipeline and Bedrock summaries."""

    model_config = ConfigDict(populate_by_name=True)

    stt_usd: float = Field(serialization_alias="sttUsd")
    mt_usd: float = Field(serialization_alias="mtUsd")
    tts_usd: float = Field(serialization_alias="ttsUsd")
    fanout_usd: float = Field(serialization_alias="fanoutUsd")
    summary_usd: float = Field(serialization_alias="summaryUsd")
    total_usd: float = Field(serialization_alias="totalUsd")


class AdminMarginOverviewResponse(BaseModel):
    """Gross profit and gross margin percentage with < 55% low-margin alert flag."""

    model_config = ConfigDict(populate_by_name=True)

    gross_profit_usd: float = Field(serialization_alias="grossProfitUsd")
    gross_margin_pct: float | None = Field(serialization_alias="grossMarginPct")
    warning_threshold_pct: float = Field(serialization_alias="warningThresholdPct")
    is_low_margin_alert: bool = Field(serialization_alias="isLowMarginAlert")


class AdminOperationsOverviewResponse(BaseModel):
    """Live room concurrency, online listeners, and DAU/MAU host activity."""

    model_config = ConfigDict(populate_by_name=True)

    active_rooms_count: int = Field(serialization_alias="activeRoomsCount")
    total_listeners_online: int | None = Field(serialization_alias="totalListenersOnline")
    dau: int
    mau: int
    total_active_hosts: int = Field(serialization_alias="totalActiveHosts")


class AdminOverviewResponse(BaseModel):
    """Executive business & operational overview payload (`GET /api/v1/admin/stats/overview`)."""

    model_config = ConfigDict(populate_by_name=True)

    period: Literal["day", "week", "month", "custom"]
    start_date: datetime = Field(serialization_alias="startDate")
    end_date: datetime = Field(serialization_alias="endDate")
    revenue: AdminRevenueOverviewResponse
    credits: AdminCreditOverviewResponse
    cogs: AdminCogsOverviewResponse
    margin: AdminMarginOverviewResponse
    operations: AdminOperationsOverviewResponse
