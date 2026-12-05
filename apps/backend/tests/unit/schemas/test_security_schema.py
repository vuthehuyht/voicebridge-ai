"""Unit tests for User Security Request Schemas (app.schemas.requests.security)."""

import pytest
from pydantic import ValidationError

from app.schemas.requests.security import DeleteAccountRequest


def test_delete_account_request_requires_exact_delete_confirmation() -> None:
    valid = DeleteAccountRequest(confirmation="DELETE", password="ValidPassword123@")
    assert valid.confirmation == "DELETE"
    assert valid.password == "ValidPassword123@"

    for invalid_value in ("delete", "Delete", "YES", "", "DELETE "):
        with pytest.raises(ValidationError):
            DeleteAccountRequest.model_validate(
                {"confirmation": invalid_value, "password": "ValidPassword123@"}
            )

    with pytest.raises(ValidationError):
        DeleteAccountRequest.model_validate({"confirmation": "DELETE"})
    with pytest.raises(ValidationError):
        DeleteAccountRequest.model_validate({"confirmation": "DELETE", "password": ""})
