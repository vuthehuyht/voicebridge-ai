"""Authentication Request Schemas."""

import re

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator

# Standard RFC 5322 compatible email pattern
EMAIL_REGEX = r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$"


def _validate_password_complexity(v: str) -> str:
    """Validate password complexity; minimum length is enforced by Field(min_length=8)."""
    if v != v.strip():
        raise ValueError("Password must not start or end with spaces")
    if not re.fullmatch(r"[\x20-\x7E]+", v):
        raise ValueError("Password must contain only standard ASCII characters")
    if not re.search(r"[A-Z]", v):
        raise ValueError("Password must contain at least one uppercase letter")
    if not re.search(r"[a-z]", v):
        raise ValueError("Password must contain at least one lowercase letter")
    if not re.search(r"[0-9]", v):
        raise ValueError("Password must contain at least one number")
    if not re.search(r'[!@#$%^&*(),.?":{}|<>\-_+=~`[\]\\;/\']', v):
        raise ValueError("Password must contain at least one special character")
    return v


class _EmailRequestBase(BaseModel):
    """Shared base model normalizing email before regex validation."""

    @field_validator("email", mode="before", check_fields=False)
    @classmethod
    def normalize_email(cls, v: object) -> object:
        """Trim whitespace and lowercase email strings prior to pattern validation."""
        if isinstance(v, str):
            return v.strip().lower()
        return v


class RegisterRequest(_EmailRequestBase):
    """Payload for host or user registration."""

    email: str = Field(
        ..., max_length=254, pattern=EMAIL_REGEX, description="Valid email address"
    )
    password: str = Field(
        ..., min_length=8, max_length=128, description="Password 8-128 characters"
    )
    full_name: str = Field(..., min_length=2, max_length=100, alias="fullName")
    role: str = Field(default="HOST", pattern="^(HOST|LISTENER)$")

    model_config = ConfigDict(populate_by_name=True)

    @field_validator("full_name", mode="before")
    @classmethod
    def strip_full_name(cls, v: object) -> object:
        """Strip leading/trailing whitespace so whitespace-only names fail min_length."""
        return v.strip() if isinstance(v, str) else v

    @field_validator("password")
    @classmethod
    def validate_password_complexity(cls, v: str) -> str:
        """Validate password minimum complexity: uppercase, lowercase, digit, special char."""
        return _validate_password_complexity(v)


class ConfirmRequest(_EmailRequestBase):
    """Payload to confirm registration with OTP code."""

    email: str = Field(..., max_length=254, pattern=EMAIL_REGEX)
    confirmation_code: str = Field(
        ...,
        min_length=6,
        max_length=6,
        pattern=r"^\d{6}$",
        validation_alias=AliasChoices("otpCode", "confirmation_code", "confirmationCode"),
    )

    model_config = ConfigDict(populate_by_name=True)


class LoginRequest(_EmailRequestBase):
    """Payload for user authentication."""

    email: str = Field(..., max_length=254, pattern=EMAIL_REGEX)
    password: str = Field(..., min_length=1, max_length=128)
    remember_me: bool = Field(default=False, alias="rememberMe")

    model_config = ConfigDict(populate_by_name=True)


class LogoutRequest(BaseModel):
    """Payload for signing out the current device or every device."""

    global_sign_out: bool = Field(
        default=False,
        validation_alias=AliasChoices("globalSignOut", "global", "global_sign_out"),
        serialization_alias="globalSignOut",
    )

    model_config = ConfigDict(populate_by_name=True)


class ResendOtpRequest(_EmailRequestBase):
    """Payload to request resending the 6-digit registration OTP."""

    email: str = Field(..., max_length=254, pattern=EMAIL_REGEX)


class ForgotPasswordRequest(_EmailRequestBase):
    """Payload to request a 6-digit password reset OTP."""

    email: str = Field(..., max_length=254, pattern=EMAIL_REGEX)


class ResetPasswordRequest(_EmailRequestBase):
    """Payload to confirm a password reset using a 6-digit OTP and new password."""

    email: str = Field(..., max_length=254, pattern=EMAIL_REGEX)
    otp_code: str = Field(
        ...,
        min_length=6,
        max_length=6,
        pattern=r"^\d{6}$",
        validation_alias=AliasChoices(
            "otpCode", "otp_code", "confirmationCode", "confirmation_code"
        ),
    )
    new_password: str = Field(
        ...,
        min_length=8,
        max_length=128,
        validation_alias=AliasChoices("newPassword", "new_password"),
        description="New password 8-128 characters",
    )

    model_config = ConfigDict(populate_by_name=True)

    @field_validator("new_password")
    @classmethod
    def validate_new_password_complexity(cls, v: str) -> str:
        """Enforce the same password complexity policy as registration."""
        return _validate_password_complexity(v)

