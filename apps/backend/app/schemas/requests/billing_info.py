"""User VAT / Company Billing Info Update Request Schema."""

import re

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator

# Vietnamese / standard 10-digit or 13-digit tax code (optionally formatted as 10-3).
TAX_CODE_REGEX = re.compile(r"^(?:\d{10}|\d{13}|\d{10}-\d{3})$")


class UpdateBillingInfoRequest(BaseModel):
    """Payload for updating VAT / company billing information (PUT /users/me/billing-info)."""

    company_name: str | None = Field(
        default=None,
        max_length=255,
        validation_alias=AliasChoices("companyName", "company_name"),
    )
    tax_code: str | None = Field(
        default=None,
        max_length=64,
        validation_alias=AliasChoices("taxCode", "tax_code"),
    )
    company_address: str | None = Field(
        default=None,
        max_length=512,
        validation_alias=AliasChoices("companyAddress", "company_address"),
    )

    model_config = ConfigDict(populate_by_name=True)

    @field_validator("company_name", "tax_code", "company_address", mode="before")
    @classmethod
    def normalize_optional_text(cls, v: object) -> object:
        if isinstance(v, str):
            stripped = v.strip()
            return stripped or None
        return v

    @field_validator("tax_code")
    @classmethod
    def validate_tax_code(cls, v: str | None) -> str | None:
        if v is not None and not TAX_CODE_REGEX.match(v):
            raise ValueError(
                "Tax code must contain 10 or 13 digits (e.g. 0101234567 or 0101234567-001)"
            )
        return v
