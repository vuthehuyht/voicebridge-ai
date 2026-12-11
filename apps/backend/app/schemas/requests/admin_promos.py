"""Request schemas for System Admin Promo Codes CRUD (ADM-05 / FR-608)."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class AdminCreatePromoRequest(BaseModel):
    """Create a new promotional credit code."""

    model_config = ConfigDict(populate_by_name=True, str_strip_whitespace=True)

    code: str = Field(min_length=3, max_length=32, pattern=r"^[A-Za-z0-9_-]+$")
    credit_amount: Decimal = Field(alias="creditAmount", gt=Decimal("0"), le=Decimal("1000000"))
    max_redemptions: int = Field(alias="maxRedemptions", ge=1, le=1_000_000)
    expires_at: datetime | None = Field(default=None, alias="expiresAt")
    is_active: bool = Field(default=True, alias="isActive")
    reason: str = Field(min_length=3, max_length=1000)


class AdminUpdatePromoRequest(BaseModel):
    """Update an existing promotional credit code or toggle active status."""

    model_config = ConfigDict(populate_by_name=True, str_strip_whitespace=True)

    credit_amount: Decimal | None = Field(
        default=None, alias="creditAmount", gt=Decimal("0"), le=Decimal("1000000")
    )
    max_redemptions: int | None = Field(default=None, alias="maxRedemptions", ge=1, le=1_000_000)
    expires_at: datetime | None = Field(default=None, alias="expiresAt")
    clear_expires_at: bool = Field(default=False, alias="clearExpiresAt")
    is_active: bool | None = Field(default=None, alias="isActive")
    reason: str = Field(min_length=3, max_length=1000)
