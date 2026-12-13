"""Unit tests for STRIPE_DISCOUNT validation, math, and idempotent redemption."""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import (
    InvalidOrExpiredPromoCodeException,
    PromoCodeAlreadyRedeemedException,
    PromoCodeBelowStripeMinimumException,
    PromoCodeCheckoutPendingException,
    PromoCodeMinAmountNotMetException,
    PromoCodeNotApplicableException,
    PromoCodeRedemptionLimitReachedException,
    PromoCodeTypeMismatchException,
)
from app.models.user import User
from app.models.wallet import PaymentTransaction, PromoCode
from app.repositories.wallet_repository import WalletRepository
from app.services.stripe_promo_service import (
    compute_stripe_discount,
    load_valid_stripe_promo,
    price_stripe_promo_item,
    reconcile_stripe_checkout_amounts,
    record_stripe_promo_redemption_idempotent,
    validate_stripe_promo_for_checkout,
)


def _make_stripe_promo(
    *,
    code: str = "SAVE20",
    discount_type: str = "PERCENT",
    discount_value: Decimal = Decimal("20.00"),
    applies_to: str = "BOTH",
    min_amount_usd: Decimal | None = None,
    max_redemptions: int = 10,
    redemptions_count: int = 0,
    expires_at: datetime | None = None,
    is_active: bool = True,
    stripe_promotion_code_id: str | None = None,
) -> PromoCode:
    return PromoCode(
        code=code,
        promo_type="STRIPE_DISCOUNT",
        credit_amount=Decimal("0.00"),
        discount_type=discount_type,
        discount_value=discount_value,
        applies_to=applies_to,
        min_amount_usd=min_amount_usd,
        duration="once",
        stripe_coupon_id="cpn_mock_123",
        stripe_promotion_code_id=stripe_promotion_code_id or f"promo_mock_{code.lower()}",
        max_redemptions=max_redemptions,
        redemptions_count=redemptions_count,
        expires_at=expires_at,
        is_active=is_active,
    )


def test_compute_stripe_discount_percent_and_fixed_cap_at_price() -> None:
    pct_promo = _make_stripe_promo(discount_type="PERCENT", discount_value=Decimal("25.00"))
    assert compute_stripe_discount(Decimal("19.00"), pct_promo) == (
        Decimal("4.75"),
        Decimal("14.25"),
    )

    full_promo = _make_stripe_promo(discount_type="PERCENT", discount_value=Decimal("100.00"))
    assert compute_stripe_discount(Decimal("19.00"), full_promo) == (
        Decimal("19.00"),
        Decimal("0.00"),
    )

    fixed_promo = _make_stripe_promo(discount_type="AMOUNT_USD", discount_value=Decimal("50.00"))
    assert compute_stripe_discount(Decimal("19.00"), fixed_promo) == (
        Decimal("19.00"),
        Decimal("0.00"),
    )


@pytest.mark.asyncio
async def test_validate_stripe_promo_enforces_all_guardrails(
    db_session: AsyncSession,
) -> None:
    host = User(
        id="host_promo_guard", email="promo_guard@example.com", role="HOST", status="ACTIVE"
    )
    db_session.add(host)
    await db_session.flush()

    repo = WalletRepository(session=db_session)
    now = datetime.now(UTC)

    credit_only = PromoCode(
        code="GIFT50",
        promo_type="CREDIT_GRANT",
        credit_amount=Decimal("50.00"),
        max_redemptions=5,
    )
    sub_only = _make_stripe_promo(code="SUBONLY", applies_to="SUBSCRIPTION")
    min_order = _make_stripe_promo(code="MIN50", min_amount_usd=Decimal("50.00"))
    expired = _make_stripe_promo(code="OLD10", expires_at=now - timedelta(minutes=1))
    capped = _make_stripe_promo(code="CAPPED", max_redemptions=1, redemptions_count=1)
    valid = _make_stripe_promo(code="VALID20")
    db_session.add_all([credit_only, sub_only, min_order, expired, capped, valid])
    await db_session.flush()

    with pytest.raises(PromoCodeTypeMismatchException):
        await validate_stripe_promo_for_checkout(
            wallet_repo=repo,
            host_id=host.id,
            code="GIFT50",
            item_type="TOPUP",
            price_usd=Decimal("20.00"),
            now=now,
        )

    with pytest.raises(PromoCodeNotApplicableException):
        await validate_stripe_promo_for_checkout(
            wallet_repo=repo,
            host_id=host.id,
            code="SUBONLY",
            item_type="TOPUP",
            price_usd=Decimal("20.00"),
            now=now,
        )

    with pytest.raises(PromoCodeMinAmountNotMetException):
        await validate_stripe_promo_for_checkout(
            wallet_repo=repo,
            host_id=host.id,
            code="MIN50",
            item_type="TOPUP",
            price_usd=Decimal("20.00"),
            now=now,
        )

    with pytest.raises(InvalidOrExpiredPromoCodeException):
        await validate_stripe_promo_for_checkout(
            wallet_repo=repo,
            host_id=host.id,
            code="OLD10",
            item_type="TOPUP",
            price_usd=Decimal("20.00"),
            now=now,
        )

    with pytest.raises(PromoCodeRedemptionLimitReachedException):
        await validate_stripe_promo_for_checkout(
            wallet_repo=repo,
            host_id=host.id,
            code="CAPPED",
            item_type="TOPUP",
            price_usd=Decimal("20.00"),
            now=now,
        )

    # Concurrent pending checkout reserving the same promo code must be blocked.
    pending_tx = PaymentTransaction(
        host_id=host.id,
        transaction_id="topup_pending_1",
        type="TOP_UP",
        provider="STRIPE",
        amount=Decimal("100.00"),
        credits_granted=Decimal("100.00"),
        bonus_credits=Decimal("0.00"),
        bucket="TOPUP",
        status="PENDING",
        metadata_json={"promoCodeId": str(valid.id), "promoCode": valid.code},
    )
    db_session.add(pending_tx)
    await db_session.flush()

    with pytest.raises(PromoCodeCheckoutPendingException):
        await validate_stripe_promo_for_checkout(
            wallet_repo=repo,
            host_id=host.id,
            code="VALID20",
            item_type="TOPUP",
            price_usd=Decimal("20.00"),
            now=now,
        )

    # Once completed and redeemed, second use by the same host is blocked.
    pending_tx.status = "SUCCEEDED"
    await db_session.flush()
    first = await record_stripe_promo_redemption_idempotent(
        wallet_repo=repo, promo_id=valid.id, host_id=host.id
    )
    second = await record_stripe_promo_redemption_idempotent(
        wallet_repo=repo, promo_id=valid.id, host_id=host.id
    )
    assert first is True
    assert second is False

    refreshed = await repo.get_promo_code_by_id(valid.id)
    assert refreshed is not None
    assert refreshed.redemptions_count == 1

    with pytest.raises(PromoCodeAlreadyRedeemedException):
        await validate_stripe_promo_for_checkout(
            wallet_repo=repo,
            host_id=host.id,
            code="VALID20",
            item_type="TOPUP",
            price_usd=Decimal("20.00"),
            now=now,
        )


def test_reconcile_stripe_checkout_amounts_updates_actual_paid_and_pi() -> None:
    tx = PaymentTransaction(
        id=uuid.uuid4(),
        host_id="host_1",
        transaction_id="topup_1",
        type="TOP_UP",
        provider="STRIPE",
        amount=Decimal("500.00"),
        credits_granted=Decimal("500.00"),
        bonus_credits=Decimal("0.00"),
        bucket="TOPUP",
        status="PENDING",
        metadata_json={
            "originalAmountUsd": "10.00",
            "amountUsd": "10.00",
            "discountAmountUsd": "0.00",
        },
    )
    reconcile_stripe_checkout_amounts(
        tx,
        {"amount_total": 750, "payment_intent": "pi_mock_999"},
    )
    assert tx.metadata_json["amountUsd"] == "7.50"
    assert tx.metadata_json["discountAmountUsd"] == "2.50"
    assert tx.metadata_json["stripePaymentIntentId"] == "pi_mock_999"


def test_price_stripe_promo_item_enforces_min_amount_and_stripe_minimum() -> None:
    min_order = _make_stripe_promo(code="MIN50", min_amount_usd=Decimal("50.00"))
    with pytest.raises(PromoCodeMinAmountNotMetException):
        price_stripe_promo_item(min_order, "TOPUP", Decimal("20.00"))
    assert price_stripe_promo_item(min_order, "TOPUP", Decimal("50.00")) == (
        Decimal("10.00"),
        Decimal("40.00"),
    )

    # $9.70 off a $10 pack leaves $0.30: below Stripe's $0.50 payment-mode minimum.
    near_free = _make_stripe_promo(
        code="ALMOST", discount_type="AMOUNT_USD", discount_value=Decimal("9.70")
    )
    with pytest.raises(PromoCodeBelowStripeMinimumException):
        price_stripe_promo_item(near_free, "TOPUP", Decimal("10.00"))
    # Subscription invoices below the minimum are carried by Stripe, so they stay allowed.
    assert price_stripe_promo_item(near_free, "SUBSCRIPTION", Decimal("10.00")) == (
        Decimal("9.70"),
        Decimal("0.30"),
    )

    # A 100% discount is a free checkout (no_payment_required), not a below-minimum charge.
    full = _make_stripe_promo(code="FREE100", discount_value=Decimal("100.00"))
    assert price_stripe_promo_item(full, "TOPUP", Decimal("10.00")) == (
        Decimal("10.00"),
        Decimal("0.00"),
    )


def _pending_promo_tx(host_id: str, tx_ref: str, promo: PromoCode) -> PaymentTransaction:
    return PaymentTransaction(
        host_id=host_id,
        transaction_id=tx_ref,
        type="TOP_UP",
        provider="STRIPE",
        amount=Decimal("100.00"),
        credits_granted=Decimal("100.00"),
        bonus_credits=Decimal("0.00"),
        bucket="TOPUP",
        status="PENDING",
        metadata_json={"promoCodeId": str(promo.id), "promoCode": promo.code},
    )


@pytest.mark.asyncio
async def test_load_valid_stripe_promo_own_pending_policy_and_shared_limit(
    db_session: AsyncSession,
) -> None:
    host = User(id="host_own_pend", email="own_pend@example.com", role="HOST", status="ACTIVE")
    other = User(id="host_other_pend", email="other_pend@example.com", role="HOST", status="ACTIVE")
    db_session.add_all([host, other])
    await db_session.flush()
    repo = WalletRepository(session=db_session)
    now = datetime.now(UTC)

    solo = _make_stripe_promo(code="SOLO1", max_redemptions=1)
    db_session.add(solo)
    await db_session.flush()
    db_session.add(_pending_promo_tx(host.id, "own_pending_1", solo))
    await db_session.flush()

    # Checkout path: the host's own open checkout still blocks (it is released beforehand).
    with pytest.raises(PromoCodeCheckoutPendingException):
        await load_valid_stripe_promo(
            wallet_repo=repo, host_id=host.id, code="SOLO1", item_type="TOPUP", now=now
        )
    # Preview path: the host's own pending neither blocks nor uses up the single slot.
    promo = await load_valid_stripe_promo(
        wallet_repo=repo,
        host_id=host.id,
        code="SOLO1",
        item_type="TOPUP",
        now=now,
        allow_own_pending=True,
    )
    assert promo.id == solo.id
    # Another host's pending checkout does hold the only slot.
    with pytest.raises(PromoCodeRedemptionLimitReachedException):
        await load_valid_stripe_promo(
            wallet_repo=repo,
            host_id=other.id,
            code="SOLO1",
            item_type="TOPUP",
            now=now,
            allow_own_pending=True,
        )


def test_reconcile_stripe_checkout_amounts_skips_non_usd_presentment() -> None:
    tx = PaymentTransaction(
        id=uuid.uuid4(),
        host_id="host_1",
        transaction_id="topup_vnd_1",
        type="TOP_UP",
        provider="STRIPE",
        amount=Decimal("500.00"),
        credits_granted=Decimal("500.00"),
        bonus_credits=Decimal("0.00"),
        bucket="TOPUP",
        status="PENDING",
        metadata_json={"originalAmountUsd": "10.00", "amountUsd": "8.00"},
    )
    reconcile_stripe_checkout_amounts(
        tx,
        {"amount_total": 204000, "currency": "vnd", "payment_intent": "pi_vnd_1"},
    )
    # The USD amount stays as priced; the payment intent is still recorded for refunds.
    assert tx.metadata_json["amountUsd"] == "8.00"
    assert "discountAmountUsd" not in tx.metadata_json
    assert tx.metadata_json["stripePaymentIntentId"] == "pi_vnd_1"

    reconcile_stripe_checkout_amounts(tx, {"amount_total": 750, "currency": "USD"})
    assert tx.metadata_json["amountUsd"] == "7.50"
