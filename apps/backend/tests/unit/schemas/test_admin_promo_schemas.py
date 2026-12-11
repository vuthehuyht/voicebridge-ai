"""Unit tests for ADM-05 request and response schemas."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.schemas.requests.admin_promos import AdminCreatePromoRequest, AdminUpdatePromoRequest
from app.schemas.responses.admin_promos import AdminPromoCampaignStats, AdminPromoItem


def test_admin_promo_request_and_response_schemas() -> None:
    create_req = AdminCreatePromoRequest(
        code="  launch_2026  ",
        creditAmount=Decimal("150.00"),
        maxRedemptions=100,
        isActive=True,
        reason="  Q4 launch campaign  ",
    )
    assert create_req.code == "launch_2026"
    assert create_req.reason == "Q4 launch campaign"

    with pytest.raises(ValidationError):
        AdminCreatePromoRequest(
            code="BAD CODE!",
            creditAmount=Decimal("50"),
            maxRedemptions=10,
            reason="Invalid chars",
        )

    with pytest.raises(ValidationError):
        AdminUpdatePromoRequest(creditAmount=Decimal("0"), reason="Zero amount")

    with pytest.raises(ValidationError):
        AdminCreatePromoRequest(
            code="OVER_LIMIT",
            creditAmount=Decimal("1000001"),
            maxRedemptions=10,
            reason="Exceeds numeric cap",
        )

    item = AdminPromoItem(
        id="promo-1",
        code="LAUNCH_2026",
        credit_amount=150.0,
        max_redemptions=100,
        redemptions_count=10,
        expires_at=None,
        is_active=True,
        created_at=datetime.now(UTC),
        stats=AdminPromoCampaignStats(
            total_credits_granted=1500.0,
            consumed_credits=900.0,
            active_remaining_credits=450.0,
            expired_credits=150.0,
            utilization_rate_pct=60.0,
        ),
    )
    dumped = item.model_dump(by_alias=True)
    assert isinstance(dumped["creditAmount"], float)
    assert dumped["stats"]["utilizationRatePct"] == 60.0
