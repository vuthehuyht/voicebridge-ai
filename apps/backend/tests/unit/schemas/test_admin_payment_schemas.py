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


def test_admin_payment_response_schemas() -> None:
    from datetime import UTC, datetime

    from app.schemas.responses.admin_payments import (
        AdminTransactionActionResponse,
        AdminTransactionItem,
        AdminTransactionListResponse,
        AdminTransactionVatInfo,
    )

    item = AdminTransactionItem(
        id="tx-1",
        transactionId="TR123456",
        hostId="host-1",
        hostEmail="host@example.com",
        type="TOP_UP",
        provider="VIETQR",
        status="PENDING",
        amountUsd=10.0,
        creditsGranted=1000.0,
        bonusCredits=50.0,
        reviewFlags=["AMOUNT_MISMATCH"],
        createdAt=datetime(2026, 12, 13, tzinfo=UTC),
        vatInfo=AdminTransactionVatInfo(companyName="Acme", taxCode="0123456789"),
    )
    payload = item.model_dump(by_alias=True)
    assert payload["transactionId"] == "TR123456"
    assert payload["vatInfo"]["taxCode"] == "0123456789"

    listed = AdminTransactionListResponse(items=[item], total=1, page=1, pageSize=20, totalPages=1)
    assert listed.model_dump(by_alias=True)["totalPages"] == 1

    action = AdminTransactionActionResponse(
        transaction=item, creditsDelta=1050.0, walletTotalCredits=2050.0
    )
    assert action.model_dump(by_alias=True)["walletTotalCredits"] == 2050.0
