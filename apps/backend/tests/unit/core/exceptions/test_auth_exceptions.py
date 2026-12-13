"""Unit tests for domain-specific auth exceptions (app.core.exceptions.auth).

Each subclass must define a unique UPPER_SNAKE_CASE error_code matching its
class name (minus the Exception suffix) while preserving its HTTP status_code
and diagnostic message.
"""

from app.core.exceptions.auth import (
    AccountNotActiveException,
    AccountNotActiveOrSuspendedException,
    AccountReRegistrationCooldownException,
    AccountSuspendedException,
    ChallengeRequiredException,
    CognitoUserNotFoundException,
    EmailAlreadyRegisteredException,
    IncorrectCurrentPasswordException,
    InvalidAccessTokenException,
    InvalidConfirmationCodeException,
    InvalidCredentialsException,
    InvalidRefreshTokenException,
    InvalidResetCodeException,
    ListenerTokenNotAllowedException,
    MissingBearerTokenException,
    PasswordResetNotEligibleException,
    PasswordResetRequiredException,
    SessionInvalidException,
    TokenMissingSubjectException,
    TokenRevokedException,
    UserAccountMissingException,
    UserAlreadyConfirmedException,
    UserNotConfirmedException,
)


def test_email_already_registered_matches_prior_conflict_exception() -> None:
    exc = EmailAlreadyRegisteredException()
    assert exc.status_code == 409
    assert exc.error_code == "EMAIL_ALREADY_REGISTERED"
    assert exc.message == "An account with this email already exists"


def test_email_already_registered_message_override() -> None:
    exc = EmailAlreadyRegisteredException("User account already exists")
    assert exc.status_code == 409
    assert exc.message == "User account already exists"


def test_user_already_confirmed_matches_prior_conflict_exception() -> None:
    exc = UserAlreadyConfirmedException()
    assert exc.status_code == 409
    assert exc.error_code == "USER_ALREADY_CONFIRMED"
    assert exc.message == "User is already confirmed"


def test_password_reset_not_eligible_matches_prior_conflict_exception() -> None:
    exc = PasswordResetNotEligibleException()
    assert exc.status_code == 409
    assert exc.error_code == "PASSWORD_RESET_NOT_ELIGIBLE"
    assert exc.message == "Account is not eligible for password reset"


def test_cognito_user_not_found_matches_prior_not_found_exception() -> None:
    exc = CognitoUserNotFoundException()
    assert exc.status_code == 404
    assert exc.error_code == "COGNITO_USER_NOT_FOUND"
    assert exc.message == "User not found"


def test_invalid_confirmation_code_matches_prior_validation_exception() -> None:
    exc = InvalidConfirmationCodeException()
    assert exc.status_code == 422
    assert exc.error_code == "INVALID_CONFIRMATION_CODE"
    assert exc.message == "Invalid or expired confirmation code"


def test_invalid_reset_code_matches_prior_validation_exception() -> None:
    exc = InvalidResetCodeException()
    assert exc.status_code == 422
    assert exc.error_code == "INVALID_RESET_CODE"
    assert exc.message == "Invalid or expired reset code"


def test_account_re_registration_cooldown_matches_prior_forbidden_exception() -> None:
    exc = AccountReRegistrationCooldownException()
    assert exc.status_code == 403
    assert exc.error_code == "ACCOUNT_RE_REGISTRATION_COOLDOWN"
    assert exc.details == {}
    assert "deleted" not in exc.message.lower()
    assert "7 days" not in exc.message.lower()


def test_account_suspended_matches_prior_forbidden_exception() -> None:
    exc = AccountSuspendedException()
    assert exc.status_code == 403
    assert exc.error_code == "ACCOUNT_SUSPENDED"
    assert exc.message == "Account is suspended"


def test_account_not_active_matches_prior_forbidden_exception() -> None:
    exc = AccountNotActiveException()
    assert exc.status_code == 403
    assert exc.error_code == "ACCOUNT_NOT_ACTIVE"
    assert exc.message == "Account is not active"


def test_account_not_active_or_suspended_matches_prior_forbidden_exception() -> None:
    exc = AccountNotActiveOrSuspendedException()
    assert exc.status_code == 403
    assert exc.error_code == "ACCOUNT_NOT_ACTIVE_OR_SUSPENDED"
    assert exc.message == "User account is not active or is suspended"


def test_invalid_credentials_matches_prior_unauthorized_exception() -> None:
    exc = InvalidCredentialsException()
    assert exc.status_code == 401
    assert exc.error_code == "INVALID_CREDENTIALS"
    assert exc.message == "Incorrect username or password"


def test_user_not_confirmed_matches_prior_unauthorized_exception() -> None:
    exc = UserNotConfirmedException()
    assert exc.status_code == 401
    assert exc.error_code == "USER_NOT_CONFIRMED"
    assert exc.message == "User is not confirmed. Please enter OTP"


def test_password_reset_required_matches_prior_unauthorized_exception() -> None:
    exc = PasswordResetRequiredException()
    assert exc.status_code == 401
    assert exc.error_code == "PASSWORD_RESET_REQUIRED"
    assert exc.message == "Password reset required before signing in"


def test_invalid_refresh_token_matches_prior_unauthorized_exception() -> None:
    exc = InvalidRefreshTokenException()
    assert exc.status_code == 401
    assert exc.error_code == "INVALID_REFRESH_TOKEN"
    assert exc.message == "Invalid or expired refresh token"


def test_invalid_access_token_matches_prior_unauthorized_exception() -> None:
    exc = InvalidAccessTokenException()
    assert exc.status_code == 401
    assert exc.error_code == "INVALID_ACCESS_TOKEN"
    assert exc.message == "Access token is invalid or expired"


def test_challenge_required_matches_prior_unauthorized_exception() -> None:
    exc = ChallengeRequiredException(challenge_name="SMS_MFA")
    assert exc.status_code == 401
    assert exc.error_code == "CHALLENGE_REQUIRED"
    assert exc.message == "Additional authentication challenge required: SMS_MFA"


def test_session_invalid_matches_prior_unauthorized_exception() -> None:
    exc = SessionInvalidException()
    assert exc.status_code == 401
    assert exc.error_code == "SESSION_INVALID"
    assert exc.message == "Session is invalid"


def test_session_invalid_message_override() -> None:
    exc = SessionInvalidException("Missing refresh token")
    assert exc.status_code == 401
    assert exc.message == "Missing refresh token"


def test_missing_bearer_token_matches_prior_unauthorized_exception() -> None:
    exc = MissingBearerTokenException()
    assert exc.status_code == 401
    assert exc.error_code == "MISSING_BEARER_TOKEN"
    assert exc.message == "Missing or malformed Authorization header"


def test_listener_token_not_allowed_matches_prior_unauthorized_exception() -> None:
    exc = ListenerTokenNotAllowedException()
    assert exc.status_code == 401
    assert exc.error_code == "LISTENER_TOKEN_NOT_ALLOWED"
    assert exc.message == "Ephemeral listener tokens cannot access host endpoints"


def test_token_missing_subject_matches_prior_unauthorized_exception() -> None:
    exc = TokenMissingSubjectException()
    assert exc.status_code == 401
    assert exc.error_code == "TOKEN_MISSING_SUBJECT"
    assert exc.message == "Token payload missing subject identifier"


def test_token_revoked_matches_prior_unauthorized_exception() -> None:
    exc = TokenRevokedException()
    assert exc.status_code == 401
    assert exc.error_code == "TOKEN_REVOKED"
    assert exc.message == "Token has been revoked"


def test_user_account_missing_matches_prior_unauthorized_exception() -> None:
    exc = UserAccountMissingException()
    assert exc.status_code == 401
    assert exc.error_code == "USER_ACCOUNT_MISSING"
    assert exc.message == "User does not exist or has been removed"


def test_incorrect_current_password_matches_prior_bad_request_exception() -> None:
    exc = IncorrectCurrentPasswordException()
    assert exc.status_code == 400
    assert exc.error_code == "INCORRECT_CURRENT_PASSWORD"
    assert exc.message == "Current password is incorrect"


def test_invalid_listener_token_and_cognito_sub_missing_exceptions() -> None:
    from app.core.exceptions import (
        CognitoUserSubMissingException,
        InvalidListenerTokenException,
    )

    listener_exc = InvalidListenerTokenException("bad token")
    assert (listener_exc.status_code, listener_exc.error_code, listener_exc.message) == (
        401,
        "INVALID_LISTENER_TOKEN",
        "bad token",
    )

    sub_exc = CognitoUserSubMissingException()
    assert (sub_exc.status_code, sub_exc.error_code) == (404, "COGNITO_USER_SUB_MISSING")
