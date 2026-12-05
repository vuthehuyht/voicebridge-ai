"""Unit tests for Auth Request and Response Schemas."""

import pytest
from pydantic import ValidationError

from app.schemas.requests.auth import ConfirmRequest, LoginRequest, RegisterRequest
from app.schemas.responses.auth import (
    LoginResponse,
    RegisterResponse,
    TokenResponse,
    UserProfileResponse,
)


def test_register_request_password_complexity() -> None:
    # 1. Valid password (8+ chars, uppercase, lowercase, digit, special char)
    valid_req = RegisterRequest(
        email="host@example.com",
        password="ValidPassword123@",
        fullName="Nguyen Van Host",
    )
    assert valid_req.password == "ValidPassword123@"
    assert valid_req.full_name == "Nguyen Van Host"

    # 2. Support snake_case full_name
    valid_snake = RegisterRequest(
        email="host@example.com",
        password="ValidPassword123@",
        full_name="Nguyen Van Host",
    )
    assert valid_snake.full_name == "Nguyen Van Host"

    # 3. Too short (< 8 chars)
    with pytest.raises(ValidationError, match="at least 8 characters"):
        RegisterRequest(
            email="host@example.com",
            password="Val1@",
            fullName="Nguyen Van Host",
        )

    # 4. Missing uppercase
    with pytest.raises(ValidationError, match="uppercase"):
        RegisterRequest(
            email="host@example.com",
            password="validpassword123@",
            fullName="Nguyen Van Host",
        )

    # 5. Missing lowercase
    with pytest.raises(ValidationError, match="lowercase"):
        RegisterRequest(
            email="host@example.com",
            password="VALIDPASSWORD123@",
            fullName="Nguyen Van Host",
        )

    # 6. Missing number
    with pytest.raises(ValidationError, match="number"):
        RegisterRequest(
            email="host@example.com",
            password="ValidPassword!@#",
            fullName="Nguyen Van Host",
        )

    # 7. Missing special character
    with pytest.raises(ValidationError, match="special character"):
        RegisterRequest(
            email="host@example.com",
            password="ValidPassword1234",
            fullName="Nguyen Van Host",
        )

    # 8. Invalid email
    with pytest.raises(ValidationError):
        RegisterRequest(
            email="invalid-email-format",
            password="ValidPassword123@",
            fullName="Nguyen Van Host",
        )

    # 9. Admin role is not allowed on public registration
    with pytest.raises(ValidationError):
        RegisterRequest(
            email="host@example.com",
            password="ValidPassword123@",
            fullName="Nguyen Van Host",
            role="ADMIN",
        )

    # 10. Email is trimmed and lowercased before validation
    trimmed_req = RegisterRequest(
        email="  Host.User@Example.COM ",
        password="ValidPassword123@",
        fullName="Nguyen Van Host",
    )
    assert trimmed_req.email == "host.user@example.com"

    # 11. Password exceeding 128 characters is rejected
    with pytest.raises(ValidationError):
        RegisterRequest(
            email="host@example.com",
            password="Valid1@" + ("a" * 122),
            fullName="Nguyen Van Host",
        )


def test_confirm_request_validation() -> None:
    # Valid OTP (6 digits) with snake_case and otpCode alias
    req = ConfirmRequest(email="user@example.com", confirmation_code="123456")
    assert req.confirmation_code == "123456"

    req_alias = ConfirmRequest(email="user@example.com", otpCode="654321")
    assert req_alias.confirmation_code == "654321"

    # Non-digit code
    with pytest.raises(ValidationError):
        ConfirmRequest(email="user@example.com", confirmation_code="abcdef")

    # Code length not equal to 6
    with pytest.raises(ValidationError):
        ConfirmRequest(email="user@example.com", confirmation_code="12345")


def test_login_request_and_response_serialization() -> None:
    login_req = LoginRequest(email="user@example.com", password="Password123@")
    assert login_req.email == "user@example.com"

    tokens = TokenResponse(
        accessToken="access_token_123",
        idToken="id_token_123",
        expiresIn=3600,
    )
    user_profile = UserProfileResponse(
        id="sub-123",
        email="user@example.com",
        role="HOST",
        status="ACTIVE",
        fullName="Host User",
    )
    login_res = LoginResponse(tokens=tokens, user=user_profile)

    res_dict = login_res.model_dump(by_alias=True)
    assert res_dict["tokens"]["accessToken"] == "access_token_123"
    assert "refreshToken" not in res_dict["tokens"]
    assert res_dict["user"]["fullName"] == "Host User"


def test_register_response_serialization_and_aliases() -> None:
    # 1. By userSub alias
    resp1 = RegisterResponse(userSub="sub-uuid-123", email="test@example.com")
    assert resp1.user_sub == "sub-uuid-123"
    assert resp1.user_id == "sub-uuid-123"
    assert resp1.status == "CONFIRMATION_REQUIRED"

    dumped = resp1.model_dump(by_alias=True)
    assert dumped["userSub"] == "sub-uuid-123"
    assert dumped["status"] == "CONFIRMATION_REQUIRED"
    assert dumped["email"] == "test@example.com"

    # 2. By userId alias for backward compatibility
    resp2 = RegisterResponse(userId="sub-uuid-456", email="test2@example.com")
    assert resp2.user_sub == "sub-uuid-456"
    assert resp2.user_id == "sub-uuid-456"


def test_forgot_password_request_normalizes_and_validates_email() -> None:
    from app.schemas.requests.auth import ForgotPasswordRequest

    req = ForgotPasswordRequest(email="  Host.User+1@Example.COM  ")
    assert req.email == "host.user+1@example.com"


@pytest.mark.parametrize(
    "bad_email",
    ["", "   ", "not-an-email", "missing@domain", "@example.com"],
)
def test_forgot_password_request_rejects_invalid_emails(bad_email: str) -> None:
    from app.schemas.requests.auth import ForgotPasswordRequest

    with pytest.raises(ValidationError):
        ForgotPasswordRequest(email=bad_email)


def test_forgot_password_response_defaults() -> None:
    from app.schemas.responses.auth import ForgotPasswordResponse

    res = ForgotPasswordResponse(email="host@example.com")
    assert res.status == "OTP_SENT"
    assert res.email == "host@example.com"
    assert "password reset code" in res.message.lower()



def test_logout_request_accepts_global_sign_out_and_legacy_global() -> None:
    from app.schemas.requests.auth import LogoutRequest

    assert LogoutRequest.model_validate({"globalSignOut": True}).global_sign_out is True
    assert LogoutRequest.model_validate({"global": True}).global_sign_out is True
    assert LogoutRequest.model_validate({"global_sign_out": True}).global_sign_out is True
    assert LogoutRequest.model_validate({}).global_sign_out is False


def test_register_request_rejects_whitespace_only_full_name() -> None:
    with pytest.raises(ValidationError):
        RegisterRequest(
            email="host@example.com",
            password="ValidPassword123@",
            fullName="   \t\n  ",
        )


def test_auth_email_fields_reject_over_254_chars() -> None:
    from app.schemas.requests.auth import (
        ForgotPasswordRequest,
        LoginRequest,
        ResendOtpRequest,
        ResetPasswordRequest,
    )

    long_email = ("a" * 243) + "@example.com"  # 255 chars
    assert len(long_email) == 255

    with pytest.raises(ValidationError):
        RegisterRequest(email=long_email, password="ValidPassword123@", fullName="Host")
    with pytest.raises(ValidationError):
        ConfirmRequest(email=long_email, confirmation_code="123456")
    with pytest.raises(ValidationError):
        LoginRequest(email=long_email, password="ValidPassword123@")
    with pytest.raises(ValidationError):
        ResendOtpRequest(email=long_email)
    with pytest.raises(ValidationError):
        ForgotPasswordRequest(email=long_email)
    with pytest.raises(ValidationError):
        ResetPasswordRequest(
            email=long_email, otp_code="123456", new_password="ValidPassword123@"
        )
