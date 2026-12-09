"""Pydantic v2 response schemas for Session Analytics (FR-408, EP08-S4)."""

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.entitlements import AnalyticsLevel
from app.schemas.responses.wallet import SessionIntervalItem


class AnalyticsTimelinePoint(BaseModel):
    """Per-flush listener concurrency and credit point along a session timeline."""

    interval_index: int = Field(..., alias="intervalIndex")
    start_time: datetime = Field(..., alias="startTime")
    end_time: datetime = Field(..., alias="endTime")
    elapsed_seconds: int = Field(..., alias="elapsedSeconds")
    duration_seconds: Decimal = Field(..., alias="durationSeconds")
    peak_listeners: int = Field(..., alias="peakListeners")
    avg_listeners: float = Field(..., alias="avgListeners")
    listener_seconds: int = Field(..., alias="listenerSeconds")
    credits_deducted: Decimal = Field(..., alias="creditsDeducted")

    model_config = ConfigDict(populate_by_name=True)


class LanguageDistributionItem(BaseModel):
    """Share of total listener-seconds consumed per preferred language."""

    language_code: str = Field(..., alias="languageCode")
    listener_seconds: int = Field(..., alias="listenerSeconds")
    share_percent: float = Field(..., alias="sharePercent")

    model_config = ConfigDict(populate_by_name=True)


class AnalyticsCreditBreakdown(BaseModel):
    """Four-component cost breakdown and 3-bucket wallet deduction summary."""

    stt_credits: Decimal = Field(..., alias="sttCredits")
    mt_credits: Decimal = Field(..., alias="mtCredits")
    tts_credits: Decimal = Field(..., alias="ttsCredits")
    listener_credits: Decimal = Field(..., alias="listenerCredits")
    total_credits: Decimal = Field(..., alias="totalCredits")
    bucket_breakdown: dict[str, str] = Field(default_factory=dict, alias="bucketBreakdown")
    total_audio_seconds: Decimal = Field(..., alias="totalAudioSeconds")
    total_listener_seconds: int = Field(..., alias="totalListenerSeconds")
    total_translated_chars: int = Field(..., alias="totalTranslatedChars")
    total_tts_chars: int = Field(..., alias="totalTtsChars")

    model_config = ConfigDict(populate_by_name=True)


class RoomAnalyticsResponse(BaseModel):
    """Aggregated session analytics, tier capability flags, and credit breakdown (FR-408)."""

    room_id: str = Field(..., alias="roomId")
    room_code: str | None = Field(default=None, alias="roomCode")
    room_title: str = Field(..., alias="roomTitle")
    status: str
    source_lang: str = Field(..., alias="sourceLang")
    target_langs: list[str] = Field(default_factory=list, alias="targetLangs")
    started_at: datetime | None = Field(default=None, alias="startedAt")
    ended_at: datetime | None = Field(default=None, alias="endedAt")
    total_duration_sec: int = Field(..., alias="totalDurationSec")
    peak_listeners: int = Field(..., alias="peakListeners")
    avg_listeners: float = Field(..., alias="avgListeners")
    analytics_level: AnalyticsLevel = Field(..., alias="analyticsLevel")
    has_detailed_analytics: bool = Field(..., alias="hasDetailedAnalytics")
    can_export_csv: bool = Field(..., alias="canExportCsv")
    can_export_pdf: bool = Field(..., alias="canExportPdf")
    credit_breakdown: AnalyticsCreditBreakdown = Field(..., alias="creditBreakdown")
    timeline: list[AnalyticsTimelinePoint] = Field(default_factory=list)
    language_distribution: list[LanguageDistributionItem] = Field(
        default_factory=list, alias="languageDistribution"
    )
    intervals: list[SessionIntervalItem] = Field(default_factory=list)

    model_config = ConfigDict(populate_by_name=True)
