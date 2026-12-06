"""Response Schemas for post-session transcript share links (FR-409)."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class ShareLinkCreatedResponse(BaseModel):
    """Returned once on creation with the raw share URL."""

    id: uuid.UUID
    url: str
    token_hint: str = Field(alias="tokenHint")
    include_summary: bool = Field(alias="includeSummary")
    allow_download: bool = Field(alias="allowDownload")
    expires_at: datetime = Field(alias="expiresAt")
    created_at: datetime = Field(alias="createdAt")

    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)


class ShareLinkItemResponse(BaseModel):
    """Host-facing share link metadata (never includes the raw token or URL)."""

    id: uuid.UUID
    token_hint: str = Field(alias="tokenHint")
    include_summary: bool = Field(alias="includeSummary")
    allow_download: bool = Field(alias="allowDownload")
    expires_at: datetime = Field(alias="expiresAt")
    revoked_at: datetime | None = Field(default=None, alias="revokedAt")
    access_count: int = Field(alias="accessCount")
    last_accessed_at: datetime | None = Field(default=None, alias="lastAccessedAt")
    created_at: datetime = Field(alias="createdAt")

    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)


class ShareLinkListResponse(BaseModel):
    """List of share links created for a room."""

    items: list[ShareLinkItemResponse]

    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)


class SharedTranscriptMetaResponse(BaseModel):
    """Public metadata returned by GET /api/v1/shared/{token} for SCR-07."""

    room_title: str = Field(alias="roomTitle")
    source_lang: str = Field(alias="sourceLang")
    target_langs: list[str] = Field(alias="targetLangs")
    started_at: datetime | None = Field(default=None, alias="startedAt")
    ended_at: datetime | None = Field(default=None, alias="endedAt")
    total_duration_sec: int = Field(alias="totalDurationSec")
    export_status: str = Field(alias="exportStatus")
    summary_available: bool = Field(alias="summaryAvailable")
    include_summary: bool = Field(alias="includeSummary")
    allow_download: bool = Field(alias="allowDownload")
    export_formats: list[str] = Field(alias="exportFormats")
    link_expires_at: datetime = Field(alias="linkExpiresAt")

    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)
