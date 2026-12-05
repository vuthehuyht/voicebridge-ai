"""Unit tests for UpdateBillingInfoRequest schema (app.schemas.requests.billing_info)."""

import pytest
from pydantic import ValidationError

from app.schemas.requests.billing_info import UpdateBillingInfoRequest


@pytest.mark.parametrize("tax_code", ["0101234567", "0101234567123", "0101234567-001"])
def test_update_billing_info_request_accepts_valid_tax_codes(tax_code: str) -> None:
    req = UpdateBillingInfoRequest(
        companyName="  VoiceBridge Co., Ltd  ",
        taxCode=f"  {tax_code}  ",
        companyAddress="  123 Nguyen Hue, HCM  ",
    )
    assert req.company_name == "VoiceBridge Co., Ltd"
    assert req.tax_code == tax_code
    assert req.company_address == "123 Nguyen Hue, HCM"


def test_update_billing_info_request_blank_fields_become_none() -> None:
    req = UpdateBillingInfoRequest(companyName="   ", taxCode="   ", companyAddress="   ")
    assert req.company_name is None
    assert req.tax_code is None
    assert req.company_address is None


@pytest.mark.parametrize("bad_tax_code", ["123", "010123456A", "0101234567-12", "12345678901234"])
def test_update_billing_info_request_rejects_invalid_tax_codes(bad_tax_code: str) -> None:
    with pytest.raises(ValidationError):
        UpdateBillingInfoRequest(taxCode=bad_tax_code)


def test_update_billing_info_request_enforces_max_lengths() -> None:
    with pytest.raises(ValidationError):
        UpdateBillingInfoRequest(companyName="a" * 256)
    with pytest.raises(ValidationError):
        UpdateBillingInfoRequest(companyAddress="a" * 513)
