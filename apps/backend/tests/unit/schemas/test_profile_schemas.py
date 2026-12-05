"""Unit tests for UpdateProfileRequest schema (app.schemas.requests.profile)."""

import pytest
from pydantic import ValidationError

from app.schemas.requests.profile import UpdateProfileRequest


def test_update_profile_request_valid_and_normalizes_fields() -> None:
    req = UpdateProfileRequest(
        fullName="  Nguyen Van A  ",
        phoneNumber=" +84 (901) 234-567 ",
        timezone="  Asia/Ho_Chi_Minh  ",
        bio="   Hello world   ",
    )
    assert req.full_name == "Nguyen Van A"
    assert req.phone_number == "+84901234567"
    assert req.timezone == "Asia/Ho_Chi_Minh"
    assert req.bio == "Hello world"


def test_update_profile_request_blank_optional_fields_become_none() -> None:
    req = UpdateProfileRequest(phoneNumber="   ", bio="   ")
    assert req.phone_number is None
    assert req.bio is None


def test_update_profile_request_rejects_invalid_fields() -> None:
    with pytest.raises(ValidationError):
        UpdateProfileRequest(fullName=" A ")  # < 2 chars after strip

    with pytest.raises(ValidationError):
        UpdateProfileRequest(fullName="x" * 101)

    with pytest.raises(ValidationError):
        UpdateProfileRequest(phoneNumber="0901234567")  # missing + country code

    with pytest.raises(ValidationError):
        UpdateProfileRequest(timezone="Invalid/Zone_999")

    with pytest.raises(ValidationError):
        UpdateProfileRequest(bio="b" * 501)
