"""Unit tests for Wallet request/response Pydantic v2 schemas."""

from __future__ import annotations

from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.schemas.requests.wallet import (
    PromoRedeemRequest,
    SubscriptionCheckoutRequest,
    SubscriptionDowngradeRequest,
    UpdateAutoTopupRequest,
    UpdateWalletSettingsRequest,
    WalletTopupRequest,
)


def test_wallet_request_schemas_normalize_and_validate() -> None:
    promo = PromoRedeemRequest(code="  launch500 ")
    assert promo.code == "LAUNCH500"

    sub = SubscriptionCheckoutRequest(planCode=" pro ")
    assert sub.plan_code == "PRO"
    assert sub.provider == "STRIPE"

    topup = WalletTopupRequest(packCode=" pack_m ")
    assert topup.pack_code == "PACK_M"

    settings = UpdateWalletSettingsRequest(autoDegradeTts=False)
    assert settings.auto_degrade_tts is False

    auto = UpdateAutoTopupRequest(
        enabled=True,
        thresholdCredits=Decimal("250.00"),
        packCode="pack_s",
        paymentMethodId="pm_card_visa",
    )
    assert auto.pack_code == "PACK_S"
    assert auto.threshold_credits == Decimal("250.00")
    assert auto.payment_method_id == "pm_card_visa"


def test_wallet_request_schemas_reject_invalid_values() -> None:
    with pytest.raises(ValidationError):
        PromoRedeemRequest(code="   ")

    with pytest.raises(ValidationError):
        UpdateAutoTopupRequest(enabled=True, thresholdCredits=Decimal("50.00"), packCode="PACK_S")


def test_subscription_downgrade_request_normalizes_the_plan_code() -> None:
    assert SubscriptionDowngradeRequest(planCode=" pro ").plan_code == "PRO"
    with pytest.raises(ValidationError):
        SubscriptionDowngradeRequest(planCode="")
