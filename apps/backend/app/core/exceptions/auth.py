"""Domain-specific exceptions for registration, login, and session lifecycle.

Each class names a real condition raised from `auth_service.py`, Cognito
integrations, or the auth-related branches of `api/deps.py`, so the type
alone carries error semantics instead of a generic status-code class with a
free-text message.
"""

from typing import Any

from app.core.exceptions.base import (
    BadRequestException,
    ConflictException,
    ForbiddenException,
    NotFoundException,
    UnauthorizedException,
    ValidationException,
)


class EmailAlreadyRegisteredException(ConflictException):
    """An account already exists for this email (HTTP 409)."""

    def __init__(self, message: str = "An account with this email already exists") -> None:
        super().__init__(message=message, error_code="EMAIL_ALREADY_REGISTERED")


class UserAlreadyConfirmedException(ConflictException):
    """The user has already completed registration confirmation (HTTP 409)."""

    def __init__(self, message: str = "User is already confirmed") -> None:
        super().__init__(message=message, error_code="USER_ALREADY_CONFIRMED")


class PasswordResetNotEligibleException(ConflictException):
    """The account cannot receive a password-reset OTP right now (HTTP 409)."""

    def __init__(self, message: str = "Account is not eligible for password reset") -> None:
        super().__init__(message=message, error_code="PASSWORD_RESET_NOT_ELIGIBLE")


class CognitoUserNotFoundException(NotFoundException):
    """No Cognito user exists for the given email (HTTP 404)."""

    def __init__(self, message: str = "User not found") -> None:
        super().__init__(message=message, error_code="COGNITO_USER_NOT_FOUND")


class InvalidConfirmationCodeException(ValidationException):
    """The registration OTP code is wrong or expired (HTTP 422)."""

    def __init__(self, message: str = "Invalid or expired confirmation code") -> None:
        super().__init__(message=message, error_code="INVALID_CONFIRMATION_CODE")


class InvalidResetCodeException(ValidationException):
    """The password-reset OTP code is wrong or expired (HTTP 422)."""

    def __init__(self, message: str = "Invalid or expired reset code") -> None:
        super().__init__(message=message, error_code="INVALID_RESET_CODE")


class AccountReRegistrationCooldownException(ForbiddenException):
    """A recently deleted account cannot be re-registered yet (HTTP 403)."""

    def __init__(
        self,
        message: str = (
            "Unable to register with this email address at this time. Please try again later."
        ),
    ) -> None:
        super().__init__(
            message=message,
            error_code="ACCOUNT_RE_REGISTRATION_COOLDOWN",
            details={},
        )


class AccountSuspendedException(ForbiddenException):
    """The account has been suspended (HTTP 403)."""

    def __init__(self, message: str = "Account is suspended") -> None:
        super().__init__(message=message, error_code="ACCOUNT_SUSPENDED")


class AccountNotActiveException(ForbiddenException):
    """The account is not in ACTIVE status (HTTP 403)."""

    def __init__(self, message: str = "Account is not active") -> None:
        super().__init__(message=message, error_code="ACCOUNT_NOT_ACTIVE")


class AccountNotActiveOrSuspendedException(ForbiddenException):
    """The authenticated user is not ACTIVE, checked at the request-auth layer (HTTP 403)."""

    def __init__(self, message: str = "User account is not active or is suspended") -> None:
        super().__init__(message=message, error_code="ACCOUNT_NOT_ACTIVE_OR_SUSPENDED")


class InvalidCredentialsException(UnauthorizedException):
    """Email/password did not match any active Cognito user (HTTP 401)."""

    def __init__(self, message: str = "Incorrect username or password") -> None:
        super().__init__(message=message, error_code="INVALID_CREDENTIALS")


class UserNotConfirmedException(UnauthorizedException):
    """The user has not completed OTP confirmation yet (HTTP 401)."""

    def __init__(self, message: str = "User is not confirmed. Please enter OTP") -> None:
        super().__init__(message=message, error_code="USER_NOT_CONFIRMED")


class PasswordResetRequiredException(UnauthorizedException):
    """Cognito requires a password reset before this user can sign in (HTTP 401)."""

    def __init__(self, message: str = "Password reset required before signing in") -> None:
        super().__init__(message=message, error_code="PASSWORD_RESET_REQUIRED")


class InvalidRefreshTokenException(UnauthorizedException):
    """The refresh token is unknown, revoked, or expired (HTTP 401)."""

    def __init__(self, message: str = "Invalid or expired refresh token") -> None:
        super().__init__(message=message, error_code="INVALID_REFRESH_TOKEN")


class InvalidAccessTokenException(UnauthorizedException):
    """The access token failed signature/claims verification (HTTP 401)."""

    def __init__(self, message: str = "Access token is invalid or expired") -> None:
        super().__init__(message=message, error_code="INVALID_ACCESS_TOKEN")


class ChallengeRequiredException(UnauthorizedException):
    """Cognito returned an additional-authentication challenge this API does not support."""

    def __init__(self, message: str | None = None, *, challenge_name: str) -> None:
        super().__init__(
            message=message or f"Additional authentication challenge required: {challenge_name}",
            error_code="CHALLENGE_REQUIRED",
        )


class SessionInvalidException(UnauthorizedException):
    """The current session/refresh-token exchange is no longer valid (HTTP 401)."""

    def __init__(self, message: str = "Session is invalid") -> None:
        super().__init__(message=message, error_code="SESSION_INVALID")


class MissingBearerTokenException(UnauthorizedException):
    """The request has no, or a malformed, `Authorization: Bearer` header (HTTP 401)."""

    def __init__(self, message: str = "Missing or malformed Authorization header") -> None:
        super().__init__(message=message, error_code="MISSING_BEARER_TOKEN")


class ListenerTokenNotAllowedException(UnauthorizedException):
    """An ephemeral listener JWT was used against a host-only endpoint (HTTP 401)."""

    def __init__(
        self, message: str = "Ephemeral listener tokens cannot access host endpoints"
    ) -> None:
        super().__init__(message=message, error_code="LISTENER_TOKEN_NOT_ALLOWED")


class TokenMissingSubjectException(UnauthorizedException):
    """The verified token has no `sub` claim to identify the user (HTTP 401)."""

    def __init__(self, message: str = "Token payload missing subject identifier") -> None:
        super().__init__(message=message, error_code="TOKEN_MISSING_SUBJECT")


class TokenRevokedException(UnauthorizedException):
    """The access token was revoked via logout before it expired (HTTP 401)."""

    def __init__(self, message: str = "Token has been revoked") -> None:
        super().__init__(message=message, error_code="TOKEN_REVOKED")


class UserAccountMissingException(UnauthorizedException):
    """The token's subject no longer maps to a PostgreSQL user record (HTTP 401)."""

    def __init__(self, message: str = "User does not exist or has been removed") -> None:
        super().__init__(message=message, error_code="USER_ACCOUNT_MISSING")


class IncorrectCurrentPasswordException(BadRequestException):
    """The caller supplied the wrong current password when changing it (HTTP 400)."""

    def __init__(
        self,
        message: str = "Current password is incorrect",
        details: dict[str, Any] | list[Any] | None = None,
    ) -> None:
        super().__init__(
            message=message,
            details=details,
            error_code="INCORRECT_CURRENT_PASSWORD",
        )


class InvalidListenerTokenException(UnauthorizedException):
    """The ephemeral guest listener JWT failed verification (HTTP 401)."""

    def __init__(self, message: str = "Invalid or expired listener token") -> None:
        super().__init__(message=message, error_code="INVALID_LISTENER_TOKEN")


class CognitoUserSubMissingException(NotFoundException):
    """Cognito user attributes did not include the required `sub` claim (HTTP 404)."""

    def __init__(self, message: str = "User sub attribute not found") -> None:
        super().__init__(message=message, error_code="COGNITO_USER_SUB_MISSING")
