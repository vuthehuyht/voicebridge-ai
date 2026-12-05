"""User Password Change & Account Deletion Request Schemas."""

from typing import Literal

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.requests.auth import _validate_password_complexity


class ChangePasswordRequest(BaseModel):
    """Payload to change the authenticated user's password via Cognito."""

    old_password: str = Field(
        ...,
        min_length=1,
        max_length=128,
        validation_alias=AliasChoices("oldPassword", "old_password"),
    )
    new_password: str = Field(
        ...,
        min_length=8,
        max_length=128,
        validation_alias=AliasChoices("newPassword", "new_password"),
    )

    model_config = ConfigDict(populate_by_name=True)

    @field_validator("new_password")
    @classmethod
    def validate_new_password_complexity(cls, v: str) -> str:
        """Enforce the same password complexity policy as registration."""
        return _validate_password_complexity(v)

    @model_validator(mode="after")
    def validate_passwords_differ(self) -> "ChangePasswordRequest":
        if self.old_password == self.new_password:
            raise ValueError("New password must be different from current password")
        return self


class DeleteAccountRequest(BaseModel):
    """Payload requiring confirmation and password re-auth before GDPR account deletion."""

    confirmation: Literal["DELETE"] = Field(
        ...,
        description="Must equal 'DELETE' to confirm irreversible account deletion",
    )
    password: str = Field(
        ...,
        min_length=1,
        max_length=128,
        description="Current account password for re-authentication",
    )

    model_config = ConfigDict(populate_by_name=True)
