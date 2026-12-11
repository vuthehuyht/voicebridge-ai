"""Unit tests for ADM-04 request and response schemas."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.schemas.requests.admin_payments import (
    AdminReconcileTransactionRequest,
    AdminRefundTransactionRequest,
)


def test_admin_reconcile_and_refund_request_schemas() -> None:
    reconcile = AdminReconcileTransactionRequest(
        bankRefCode="  FT2634500192  ",
        reason="  Customer forgot transfer code  ",
    )
    assert reconcile.bank_ref_code == "FT2634500192"
    assert reconcile.reason == "Customer forgot transfer code"

    with pytest.raises(ValidationError):
        AdminReconcileTransactionRequest(bankRefCode=" ", reason="Missing bank ref")

    with pytest.raises(ValidationError):
        AdminReconcileTransactionRequest(bankRefCode="FT123", reason="ab")

    refund = AdminRefundTransactionRequest(deductCredits=False, reason="Goodwill refund")
    assert refund.deduct_credits is False

    with pytest.raises(ValidationError):
        AdminRefundTransactionRequest(reason="  ")
