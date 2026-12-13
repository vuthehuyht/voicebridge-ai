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


def test_vietqr_request_and_response_schemas() -> None:
    from app.schemas.requests.wallet import SubscriptionCheckoutRequest, WalletTopupRequest
    from app.schemas.responses.wallet import (
        CheckoutSessionResponse,
        VietQRWebhookResponse,
        WalletTransactionStatusResponse,
    )

    sub_req = SubscriptionCheckoutRequest(planCode=" pro ", provider="VIETQR")
    assert sub_req.plan_code == "PRO"
    assert sub_req.provider == "VIETQR"

    topup_req = WalletTopupRequest(packCode=" pack_s ", provider="VIETQR")
    assert topup_req.pack_code == "PACK_S"
    assert topup_req.provider == "VIETQR"

    checkout = CheckoutSessionResponse(
        transactionId="TR123456",
        provider="VIETQR",
        amountUsd=Decimal("19.00"),
        creditsGranted=Decimal("2000.00"),
        bonusCredits=Decimal("0.00"),
        txCode="TR123456",
        amountVnd=484500,
    )
    assert checkout.session_id is None
    assert checkout.checkout_url is None
    assert checkout.tx_code == "TR123456"

    status_res = WalletTransactionStatusResponse(
        transactionId="TR123456",
        provider="VIETQR",
        type="SUBSCRIPTION",
        status="SUCCEEDED",
        amountUsd=Decimal("19.00"),
        amountVnd=484500,
        creditsGranted=Decimal("2000.00"),
        bonusCredits=Decimal("0.00"),
    )
    assert status_res.status == "SUCCEEDED"

    wh = VietQRWebhookResponse(status="processed", txCode="TR123456")
    assert wh.received is True
    assert wh.tx_code == "TR123456"


def test_wallet_promo_preview_and_checkout_promo_schemas() -> None:
    from app.schemas.requests.wallet import (
        PromoPreviewRequest,
        SubscriptionCheckoutRequest,
        WalletTopupRequest,
    )
    from app.schemas.responses.wallet import PromoPreviewItem, PromoPreviewResponse

    sub_req = SubscriptionCheckoutRequest(planCode=" pro ", promoCode="  save20  ")
    assert sub_req.plan_code == "PRO"
    assert sub_req.promo_code == "SAVE20"

    topup_req = WalletTopupRequest(packCode=" pack_s ", promoCode="   ")
    assert topup_req.pack_code == "PACK_S"
    assert topup_req.promo_code is None

    prev_req = PromoPreviewRequest(code=" save20 ", itemType="TOPUP")
    assert prev_req.code == "SAVE20"
    assert prev_req.item_type == "TOPUP"

    prev_res = PromoPreviewResponse(
        code="SAVE20",
        itemType="TOPUP",
        discountType="PERCENT",
        discountValue=Decimal("20.00"),
        items=[
            PromoPreviewItem(
                itemCode="PACK_M",
                originalAmountUsd=Decimal("10.00"),
                discountAmountUsd=Decimal("2.00"),
                finalAmountUsd=Decimal("8.00"),
                eligible=True,
            ),
            PromoPreviewItem(
                itemCode="PACK_S",
                originalAmountUsd=Decimal("5.00"),
                discountAmountUsd=Decimal("0.00"),
                finalAmountUsd=Decimal("5.00"),
                eligible=False,
                reasonCode="PROMO_CODE_MIN_AMOUNT_NOT_MET",
            ),
        ],
    )
    dumped = prev_res.model_dump(by_alias=True)
    assert dumped["items"][0]["finalAmountUsd"] == Decimal("8.00")
    assert dumped["items"][0]["reasonCode"] is None
    assert dumped["items"][1]["reasonCode"] == "PROMO_CODE_MIN_AMOUNT_NOT_MET"
