"""Unit tests for User Request Schemas (app.schemas.requests.user)."""

import pytest
from pydantic import ValidationError

from app.schemas.requests.user import DeleteAccountRequest


def test_delete_account_request_requires_exact_delete_confirmation() -> None:
    valid = DeleteAccountRequest(confirmation="DELETE")
    assert valid.confirmation == "DELETE"

    for invalid_value in ("delete", "Delete", "YES", "", "DELETE "):
        with pytest.raises(ValidationError):
            DeleteAccountRequest.model_validate({"confirmation": invalid_value})


def test_user_me_and_three_bucket_wallet_summary_response_serialization() -> None:
    from datetime import UTC, datetime
    from decimal import Decimal

    from app.schemas.entitlements import PlanEntitlements
    from app.schemas.responses.plan import SubscriptionSummaryResponse
    from app.schemas.responses.user import UserMeResponse, WalletSummaryResponse

    now = datetime.now(UTC)
    wallet = WalletSummaryResponse(
        balance=Decimal("2050.00"),
        total_credits=Decimal("2050.00"),
        promo_credits=Decimal("50.00"),
        promo_expires_at=now,
        plan_credits=Decimal("1800.00"),
        plan_credits_expires_at=now,
        topup_credits=Decimal("200.00"),
        auto_degrade_tts=True,
        auto_topup_enabled=False,
    )
    me = UserMeResponse(
        id="usr-schema-1",
        email="schema@example.com",
        role="HOST",
        status="ACTIVE",
        full_name="Schema Tester",
        wallet=wallet,
        subscription=SubscriptionSummaryResponse(
            plan_code="PRO",
            plan_name="Pro",
            status="ACTIVE",
            payment_provider="STRIPE",
            current_period_end=now,
            cancel_at_period_end=False,
        ),
        entitlements=PlanEntitlements(allow_tts=True, max_target_langs=3),
    )
    dumped = me.model_dump(by_alias=True)
    assert dumped["wallet"]["balance"] == Decimal("2050.00")
    assert dumped["wallet"]["totalCredits"] == Decimal("2050.00")
    assert dumped["wallet"]["promoCredits"] == Decimal("50.00")
    assert dumped["wallet"]["planCredits"] == Decimal("1800.00")
    assert dumped["wallet"]["topupCredits"] == Decimal("200.00")
    assert dumped["subscription"]["planCode"] == "PRO"
    assert dumped["entitlements"]["maxTargetLangs"] == 3
