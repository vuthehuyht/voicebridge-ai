"""Request Schemas for post-session transcript share links (FR-409)."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class CreateShareLinkRequest(BaseModel):
    """Host configuration when creating a view-only transcript share link."""

    expires_in_days: Literal[1, 7, 30] | None = Field(default=7, alias="expiresInDays")
    include_summary: bool = Field(default=True, alias="includeSummary")
    allow_download: bool = Field(default=False, alias="allowDownload")

    model_config = ConfigDict(populate_by_name=True)
