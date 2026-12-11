"""Request schemas for System Admin Live Operations, Kill-switch & Banner (ADM-06 / FR-609)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class AdminForceEndRoomRequest(BaseModel):
    """Emergency force-end payload for a live ACTIVE room."""

    model_config = ConfigDict(populate_by_name=True, str_strip_whitespace=True)

    reason: str = Field(min_length=3, max_length=1000)


class AdminUpdateKillswitchRequest(BaseModel):
    """Toggle Text-only fallback globally or per AI provider / target language."""

    model_config = ConfigDict(populate_by_name=True, str_strip_whitespace=True)

    text_only_global: bool = Field(alias="textOnlyGlobal", default=False)
    disabled_providers: list[str] = Field(alias="disabledProviders", default_factory=list)
    disabled_languages: list[str] = Field(alias="disabledLanguages", default_factory=list)
    reason: str = Field(min_length=3, max_length=1000)


class AdminUpdateSystemBannerRequest(BaseModel):
    """Update platform-wide maintenance/incident banner stored in Redis."""

    model_config = ConfigDict(populate_by_name=True, str_strip_whitespace=True)

    enabled: bool = False
    severity: Literal["info", "warning", "critical"] = "info"
    message_vi: str = Field(alias="messageVi", default="", max_length=500)
    message_en: str = Field(alias="messageEn", default="", max_length=500)
    expires_at: datetime | None = Field(default=None, alias="expiresAt")
    clear_expires_at: bool = Field(default=False, alias="clearExpiresAt")
    reason: str = Field(min_length=3, max_length=1000)
