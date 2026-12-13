"""Domain helpers for validating, calculating, and recording STRIPE_DISCOUNT promo codes."""

from __future__ import annotations

import logging
import uuid
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Literal

from sqlalchemy.exc import IntegrityError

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
from app.models.wallet import PaymentTransaction, PromoCode, PromoRedemption
from app.repositories.wallet_repository import WalletRepository
from app.utils.credits import HUNDRED, TWO_DP, ZERO_CREDITS
from app.utils.time import ensure_utc

logger = logging.getLogger(__name__)

StripeCheckoutItemType = Literal["SUBSCRIPTION", "TOPUP"]

# Stripe's minimum charge for USD payments.
STRIPE_MIN_CHARGE_USD = Decimal("0.50")


def compute_stripe_discount(price_usd: Decimal, promo: PromoCode) -> tuple[Decimal, Decimal]:
    """Compute (discount_usd, final_usd) capped to [0.00, price_usd] without negative drift."""
    normalized_price = Decimal(price_usd).quantize(TWO_DP, rounding=ROUND_HALF_UP)
    if normalized_price <= ZERO_CREDITS:
        return ZERO_CREDITS, ZERO_CREDITS

    value = Decimal(promo.discount_value or ZERO_CREDITS)
    if promo.discount_type == "PERCENT":
        raw_discount = (normalized_price * value / HUNDRED).quantize(
            TWO_DP, rounding=ROUND_HALF_UP
        )
    else:
        raw_discount = value.quantize(TWO_DP, rounding=ROUND_HALF_UP)

    discount_usd = min(normalized_price, max(ZERO_CREDITS, raw_discount))
    final_usd = (normalized_price - discount_usd).quantize(TWO_DP, rounding=ROUND_HALF_UP)
    return discount_usd, final_usd


async def load_valid_stripe_promo(
    *,
    wallet_repo: WalletRepository,
    host_id: str,
    code: str,
    item_type: StripeCheckoutItemType,
    now: datetime,
    lock_promo: bool = False,
    allow_own_pending: bool = False,
) -> PromoCode:
    """Run every price-independent guardrail for a STRIPE_DISCOUNT code.

    `allow_own_pending` is for previews: the host's own open checkout is superseded (expired)
    when they check out again, so it must neither block the preview nor count against the limit.
    """
    promo = await wallet_repo.get_promo_code_by_code(
        code.strip().upper(), active_only=False, for_update=lock_promo
    )
    if promo is None or not promo.is_active:
        raise InvalidOrExpiredPromoCodeException()
    if promo.expires_at is not None and ensure_utc(promo.expires_at) <= ensure_utc(now):
        raise InvalidOrExpiredPromoCodeException()

    if promo.promo_type != "STRIPE_DISCOUNT" or not promo.stripe_promotion_code_id:
        raise PromoCodeTypeMismatchException(
            "This promo code grants wallet credits directly; redeem it in your wallet instead"
        )
    if promo.applies_to not in (item_type, "BOTH"):
        raise PromoCodeNotApplicableException(
            f"Promo code '{promo.code}' only applies to {promo.applies_to} checkouts"
        )
    if promo.redemptions_count >= promo.max_redemptions:
        raise PromoCodeRedemptionLimitReachedException()
    if await wallet_repo.has_user_redeemed_promo(promo.id, host_id):
        raise PromoCodeAlreadyRedeemedException()

    own_pending = len(
        await wallet_repo.list_host_pending_stripe_promo_checkouts(host_id, promo.id, now=now)
    )
    if own_pending and not allow_own_pending:
        raise PromoCodeCheckoutPendingException()
    other_pending = (
        await wallet_repo.count_pending_stripe_promo_checkouts(promo.id, now=now) - own_pending
    )
    if promo.redemptions_count + other_pending >= promo.max_redemptions:
        raise PromoCodeRedemptionLimitReachedException()
    return promo


def price_stripe_promo_item(
    promo: PromoCode,
    item_type: StripeCheckoutItemType,
    price_usd: Decimal,
) -> tuple[Decimal, Decimal]:
    """Return (discount_usd, final_usd) for one item, or raise why the code cannot apply."""
    if promo.min_amount_usd is not None and Decimal(price_usd) < Decimal(promo.min_amount_usd):
        raise PromoCodeMinAmountNotMetException(
            f"Minimum order amount of ${Decimal(promo.min_amount_usd):.2f} is required"
        )
    discount_usd, final_usd = compute_stripe_discount(price_usd, promo)
    # One-time (payment mode) Checkout rejects totals between $0 and Stripe's minimum charge;
    # subscription invoices below it are carried to the customer balance instead.
    if item_type == "TOPUP" and ZERO_CREDITS < final_usd < STRIPE_MIN_CHARGE_USD:
        raise PromoCodeBelowStripeMinimumException()
    return discount_usd, final_usd


async def validate_stripe_promo_for_checkout(
    *,
    wallet_repo: WalletRepository,
    host_id: str,
    code: str,
    item_type: StripeCheckoutItemType,
    price_usd: Decimal,
    now: datetime,
    lock_promo: bool = False,
) -> PromoCode:
    """Validate every financial guardrail before binding a Stripe PromotionCode to checkout."""
    promo = await load_valid_stripe_promo(
        wallet_repo=wallet_repo,
        host_id=host_id,
        code=code,
        item_type=item_type,
        now=now,
        lock_promo=lock_promo,
    )
    price_stripe_promo_item(promo, item_type, price_usd)
    return promo


async def record_stripe_promo_redemption_idempotent(
    *,
    wallet_repo: WalletRepository,
    promo_id: uuid.UUID,
    host_id: str,
) -> bool:
    """Record PromoRedemption once per (promo_id, host_id) and increment redemptions_count."""
    try:
        async with wallet_repo.session.begin_nested():
            await wallet_repo.record_promo_redemption(
                PromoRedemption(
                    promo_code_id=promo_id,
                    user_id=host_id,
                    credit_amount=ZERO_CREDITS,
                )
            )
            await wallet_repo.increment_promo_redemption_count(promo_id)
        return True
    except IntegrityError:
        return False


def reconcile_stripe_checkout_amounts(
    tx: PaymentTransaction,
    session_obj: dict[str, Any],
) -> None:
    """Update transaction metadata from Stripe's authoritative amount_total and payment_intent."""
    meta = dict(tx.metadata_json or {})
    payment_intent = session_obj.get("payment_intent")
    if isinstance(payment_intent, str) and payment_intent.strip():
        meta["stripePaymentIntentId"] = payment_intent.strip()

    raw_amount_total = session_obj.get("amount_total")
    # Sessions are created in USD; with Adaptive Pricing amount_total is in the customer's
    # currency (VND is zero-decimal), which would corrupt amountUsd and later refunds.
    currency = str(session_obj.get("currency") or "usd").lower()
    if currency != "usd":
        logger.warning(
            "Skipping amount reconciliation for tx %s: Stripe session currency is %s",
            tx.transaction_id,
            currency,
        )
        raw_amount_total = None
    if isinstance(raw_amount_total, int | float) and not isinstance(raw_amount_total, bool):
        actual_usd = (Decimal(int(raw_amount_total)) / HUNDRED).quantize(
            TWO_DP, rounding=ROUND_HALF_UP
        )
        meta["amountUsd"] = f"{actual_usd:.2f}"
        orig_raw = meta.get("originalAmountUsd")
        if orig_raw is not None:
            orig_usd = Decimal(str(orig_raw)).quantize(TWO_DP, rounding=ROUND_HALF_UP)
            discount_usd = max(ZERO_CREDITS, orig_usd - actual_usd).quantize(
                TWO_DP, rounding=ROUND_HALF_UP
            )
            meta["discountAmountUsd"] = f"{discount_usd:.2f}"
    tx.metadata_json = meta
