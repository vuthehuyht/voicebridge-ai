"""Unit tests for ADM-02 request and response schemas."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.schemas.requests.admin_hosts import (
    AdminHostStatusRequest,
    AdminHostSubscriptionRequest,
    AdminWalletAdjustRequest,
)
from app.schemas.responses.admin_hosts import AdminHostListItem


def test_admin_wallet_adjust_request_validation() -> None:
    with pytest.raises(ValidationError):
        AdminWalletAdjustRequest(bucket="TOPUP", creditsDelta=Decimal("0"), reason="Zero delta")

    with pytest.raises(ValidationError):
        AdminWalletAdjustRequest(
            bucket="TOPUP",
            creditsDelta=Decimal("0.001"),
            reason="Rounds to zero",
        )

    valid = AdminWalletAdjustRequest(
        bucket="PROMO",
        creditsDelta=Decimal("10.555"),
        expiresDays=15,
        reason="SLA goodwill credit",
    )
    assert valid.credits_delta == Decimal("10.56")
    assert valid.expires_days == 15


def test_admin_host_status_and_subscription_schemas() -> None:
    status_req = AdminHostStatusRequest(status="SUSPENDED", reason="Abuse investigation")
    assert status_req.status == "SUSPENDED"

    sub_req = AdminHostSubscriptionRequest(
        planCode="ENTERPRISE",
        durationDays=90,
        grantMonthlyCredits=False,
        reason="B2B contract",
    )
    assert sub_req.plan_code == "ENTERPRISE"
    assert sub_req.grant_monthly_credits is False

    item = AdminHostListItem(
        id="h1",
        email="h1@example.com",
        full_name="Host One",
        role="HOST",
        status="ACTIVE",
        plan_code="PRO",
        total_credits=120.5,
        created_at=datetime(2026, 12, 10, tzinfo=UTC),
    )
    dumped = item.model_dump(by_alias=True)
    assert dumped["fullName"] == "Host One"
    assert dumped["planCode"] == "PRO"
    assert dumped["totalCredits"] == 120.5
