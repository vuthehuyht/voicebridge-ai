"""Pydantic v2 response schemas for on-demand AI meeting summaries (FR-407)."""

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class SummaryTakeawayResponse(BaseModel):
    """Single key takeaway anchored to a session clock timestamp."""

    timestamp: str
    topic: str
    summary: str


class LanguageSummaryResponse(BaseModel):
    """Meeting summary translated/written in one language."""

    overview: str
    key_takeaways: list[SummaryTakeawayResponse] = Field(alias="keyTakeaways")
    action_items: list[str] = Field(alias="actionItems")
    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)


class AiSummaryResponse(BaseModel):
    """Full AI meeting summary document returned by POST/GET /rooms/{roomId}/summary."""

    room_id: str = Field(alias="roomId")
    generated_at: datetime = Field(alias="generatedAt")
    model_id: str = Field(alias="modelId")
    credits_charged: Decimal = Field(alias="creditsCharged")
    summaries_by_lang: dict[str, LanguageSummaryResponse] = Field(alias="summariesByLang")
    cached: bool = False

    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)
