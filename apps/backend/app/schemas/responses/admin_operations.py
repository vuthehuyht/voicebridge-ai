"""Response schemas for System Admin Live Operations & Audit Logs (ADM-06 / FR-609)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class AdminLiveRoomItem(BaseModel):
    """Active room telemetry item for live operations table."""

    model_config = ConfigDict(populate_by_name=True)

    id: str
    room_code: str = Field(alias="roomCode")
    title: str
    host_id: str = Field(alias="hostId")
    host_email: str = Field(alias="hostEmail")
    status: str
    source_lang: str = Field(alias="sourceLang")
    target_langs: list[str] = Field(alias="targetLangs")
    listener_count: int = Field(alias="listenerCount")
    tts_languages: list[str] = Field(alias="ttsLanguages")
    started_at: datetime | None = Field(default=None, alias="startedAt")
    duration_seconds: int = Field(alias="durationSeconds")


class AdminLiveRoomListResponse(BaseModel):
    """Paginated active rooms list."""

    model_config = ConfigDict(populate_by_name=True)

    items: list[AdminLiveRoomItem]
    total: int
    page: int
    page_size: int = Field(alias="pageSize")
    total_pages: int = Field(alias="totalPages")


class AdminForceEndRoomResponse(BaseModel):
    """Outcome of emergency force-ending a live room."""

    model_config = ConfigDict(populate_by_name=True)

    room_id: str = Field(alias="roomId")
    room_code: str = Field(alias="roomCode")
    status: str
    ended_at: datetime | None = Field(default=None, alias="endedAt")


class AdminKillswitchStateResponse(BaseModel):
    """Redis AI provider kill-switch state and 5xx error counters."""

    model_config = ConfigDict(populate_by_name=True)

    text_only_global: bool = Field(alias="textOnlyGlobal")
    disabled_providers: list[str] = Field(alias="disabledProviders")
    disabled_languages: list[str] = Field(alias="disabledLanguages")
    provider_error_counts_5xx: dict[str, int] = Field(alias="providerErrorCounts5xx")
    updated_at: datetime | None = Field(default=None, alias="updatedAt")
    updated_by: str | None = Field(default=None, alias="updatedBy")
    reason: str | None = None


class SystemBannerResponse(BaseModel):
    """Platform-wide maintenance/incident banner state."""

    model_config = ConfigDict(populate_by_name=True)

    enabled: bool
    severity: str
    message_vi: str = Field(alias="messageVi")
    message_en: str = Field(alias="messageEn")
    expires_at: datetime | None = Field(default=None, alias="expiresAt")
    updated_at: datetime | None = Field(default=None, alias="updatedAt")


class AdminWorkerHealthResponse(BaseModel):
    """Aggregated background worker backlog and Redis health."""

    model_config = ConfigDict(populate_by_name=True)

    failed_transcript_exports: int = Field(alias="failedTranscriptExports")
    pending_billing_journals: int = Field(alias="pendingBillingJournals")
    inflight_billing_journals: int = Field(alias="inflightBillingJournals")
    active_rooms_count: int = Field(alias="activeRoomsCount")
    redis_ok: bool = Field(alias="redisOk")
    checked_at: datetime = Field(alias="checkedAt")


class AdminAuditLogItem(BaseModel):
    """Immutable audit log entry."""

    model_config = ConfigDict(populate_by_name=True)

    id: str
    admin_id: str | None = Field(default=None, alias="adminId")
    admin_email: str | None = Field(default=None, alias="adminEmail")
    action: str
    target_type: str = Field(alias="targetType")
    target_id: str = Field(alias="targetId")
    reason: str
    before_json: dict[str, Any] | None = Field(default=None, alias="beforeJson")
    after_json: dict[str, Any] | None = Field(default=None, alias="afterJson")
    ip_address: str | None = Field(default=None, alias="ipAddress")
    created_at: datetime = Field(alias="createdAt")


class AdminAuditLogListResponse(BaseModel):
    """Paginated immutable audit logs response."""

    model_config = ConfigDict(populate_by_name=True)

    items: list[AdminAuditLogItem]
    total: int
    page: int
    page_size: int = Field(alias="pageSize")
    total_pages: int = Field(alias="totalPages")
