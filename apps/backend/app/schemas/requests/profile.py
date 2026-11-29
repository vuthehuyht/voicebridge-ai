"""User Profile Update Request Schema."""

import re
import zoneinfo

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator

# E.164 international phone number format: + followed by 7 to 15 digits.
E164_PHONE_REGEX = re.compile(r"^\+[1-9]\d{6,14}$")

# Fallback IANA timezone pattern used on platforms without system tzdata (e.g., Windows).
IANA_TIMEZONE_PATTERN = re.compile(
    r"^(?:UTC|Etc/UTC|Etc/GMT(?:[+-](?:1[0-4]|[0-9]))?|"
    r"(?:Africa|America|Antarctica|Arctic|Asia|Atlantic|Australia|Europe|Indian|Pacific)"
    r"/[A-Za-z0-9_+\-]+(?:/[A-Za-z0-9_+\-]+)?)$"
)


def _is_valid_timezone(tz: str) -> bool:
    """Validate against system IANA tzdb when available, otherwise standard IANA region syntax."""
    available = zoneinfo.available_timezones()
    if available:
        return tz in available
    return bool(IANA_TIMEZONE_PATTERN.match(tz))


class UpdateProfileRequest(BaseModel):
    """Payload for updating basic user profile metadata (PATCH /users/me/profile)."""

    full_name: str | None = Field(
        default=None,
        min_length=2,
        max_length=100,
        validation_alias=AliasChoices("fullName", "full_name"),
    )
    phone_number: str | None = Field(
        default=None,
        max_length=32,
        validation_alias=AliasChoices("phoneNumber", "phone_number"),
    )
    timezone: str | None = Field(default=None, min_length=1, max_length=64)
    bio: str | None = Field(default=None, max_length=500)

    model_config = ConfigDict(populate_by_name=True)

    @field_validator("full_name", mode="before")
    @classmethod
    def normalize_full_name(cls, v: object) -> object:
        if isinstance(v, str):
            return v.strip()
        return v

    @field_validator("phone_number", mode="before")
    @classmethod
    def normalize_phone_number(cls, v: object) -> object:
        if isinstance(v, str):
            cleaned = re.sub(r"[\s\-().]", "", v.strip())
            return cleaned or None
        return v

    @field_validator("phone_number")
    @classmethod
    def validate_phone_number(cls, v: str | None) -> str | None:
        if v is not None and not E164_PHONE_REGEX.match(v):
            raise ValueError("Phone number must be in E.164 format (e.g. +84901234567)")
        return v

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, v: str | None) -> str | None:
        if v is not None:
            tz = v.strip()
            if not _is_valid_timezone(tz):
                raise ValueError(f"Unsupported IANA timezone: {tz}")
            return tz
        return v

    @field_validator("bio", mode="before")
    @classmethod
    def normalize_bio(cls, v: object) -> object:
        if isinstance(v, str):
            stripped = v.strip()
            return stripped or None
        return v
