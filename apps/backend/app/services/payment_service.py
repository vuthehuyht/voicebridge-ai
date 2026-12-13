"""Stripe Payment, Webhook Idempotency, Saved Cards, and Auto Top-up Service.

Covers EP03-S2 (Stripe Subscription & Credit Pack Checkout + Webhook IPN) and
EP03-S4 (PCI-DSS SetupIntent Saved Cards + Auto Top-up Configuration).
"""

from __future__ import annotations

import json
import logging
import uuid
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, NamedTuple
from urllib.parse import parse_qsl, urlencode, urlparse

import redis.asyncio as aioredis
from redis.exceptions import RedisError
from sqlalchemy.exc import IntegrityError

from app.core.config import get_settings
from app.core.exceptions import (
    AlreadySubscribedToPlanException,
    AppException,
    AutoTopupPackCodeRequiredException,
    AutoTopupPaymentMethodRequiredException,
    AutoTopupThresholdRequiredException,
    BadRequestException,
    CreditPackNotFoundException,
    DeletedHostSubscriptionCancelFailedException,
    FreePlanCheckoutNotAllowedException,
    InvalidRedirectUrlException,
    InvalidWebhookPayloadException,
    MalformedWebhookEventException,
    PaymentMethodNotFoundException,
    PaymentMethodNotOwnedException,
    PaymentTransactionNotFoundException,
    PlanDowngradeRequiresScheduleException,
    PlanNotFoundException,
    PromoCodeBelowStripeMinimumException,
    PromoCodeMinAmountNotMetException,
    PromoPreviewRateLimitedException,
    RedirectUrlOriginNotAllowedException,
    StripeCustomerProfileMissingException,
    UserProfileNotFoundException,
    WalletNotFoundException,
    WebhookSigningSecretNotConfiguredException,
)
from app.integrations.stripe import (
    BaseStripeClient,
    MockStripeClient,
    StripeResourceMissingError,
    get_stripe_client,
    invoice_billing_period,
    invoice_cycle_price_id,
    verify_stripe_webhook_signature,
)
from app.models.plan import CreditLedger, CreditPack, Plan, Subscription
from app.models.user import User
from app.models.wallet import PaymentTransaction, PromoCode, Wallet
from app.repositories.plan_repository import PlanRepository
from app.repositories.user_repository import UserRepository
from app.repositories.wallet_repository import WalletRepository
from app.schemas.requests.wallet import (
    PromoPreviewRequest,
    SubscriptionCheckoutRequest,
    UpdateAutoTopupRequest,
    WalletTopupRequest,
)
from app.schemas.responses.wallet import (
    CancelCheckoutResponse,
    CheckoutSessionResponse,
    PaymentMethodItem,
    PaymentMethodListResponse,
    PromoPreviewItem,
    PromoPreviewResponse,
    SetupIntentResponse,
    StripeWebhookResponse,
    WalletDetailResponse,
)
from app.services.entitlement_guard import EntitlementGuard
from app.services.notification_service import NotificationEvent, NotificationService
from app.services.stripe_promo_service import (
    StripeCheckoutItemType,
    compute_stripe_discount,
    load_valid_stripe_promo,
    price_stripe_promo_item,
    reconcile_stripe_checkout_amounts,
    record_stripe_promo_redemption_idempotent,
    validate_stripe_promo_for_checkout,
)
from app.services.topup_pricing import active_topup_bonus_pct, compute_topup_bonus
from app.services.wallet_service import (
    WalletService,
    build_wallet_detail_response,
    extract_amount_usd,
)
from app.utils.billing_display import format_credits, format_datetime_vn, format_usd
from app.utils.credits import (
    HUNDRED,
    TWO_DP,
    ZERO_CREDITS,
    ledger_bucket_breakdown,
    usd_to_cents,
)
from app.utils.time import ensure_utc

logger = logging.getLogger(__name__)

# Every code check (preview or checkout) reveals whether a code exists, so both share one
# per-host budget that caps how fast a host can probe for codes.
PROMO_CODE_CHECK_LIMIT_PER_MINUTE = 20

# Fallback cycle when Stripe does not report a billing period (e.g. the mock client).
SUBSCRIPTION_CYCLE_DAYS = 30


def _preview_promo_item(
    promo: PromoCode,
    item_type: StripeCheckoutItemType,
    item_code: str,
    price_usd: Decimal,
) -> PromoPreviewItem:
    """Price one card; an ineligible item keeps its full price and carries the reason code."""
    original_usd = price_usd.quantize(TWO_DP, rounding=ROUND_HALF_UP)
    try:
        discount_usd, final_usd = price_stripe_promo_item(promo, item_type, original_usd)
    except (PromoCodeBelowStripeMinimumException, PromoCodeMinAmountNotMetException) as exc:
        return PromoPreviewItem(
            item_code=item_code,
            original_amount_usd=original_usd,
            discount_amount_usd=ZERO_CREDITS,
            final_amount_usd=original_usd,
            eligible=False,
            reason_code=exc.error_code,
        )
    return PromoPreviewItem(
        item_code=item_code,
        original_amount_usd=original_usd,
        discount_amount_usd=discount_usd,
        final_amount_usd=final_usd,
        eligible=True,
    )


def _billing_period_or_default(
    period: tuple[datetime, datetime] | None, now: datetime
) -> tuple[datetime, datetime]:
    """Stripe's own billing period, so local expiry matches Stripe's calendar-month cycle."""
    if period is not None:
        return period
    return now, now + timedelta(days=SUBSCRIPTION_CYCLE_DAYS)


def _renewal_plan(
    current: Plan, scheduled: Plan | None, cycle_price_id: str | None
) -> tuple[Plan, uuid.UUID | None]:
    """Return the plan a renewal invoice paid for and the downgrade still pending after it.

    A scheduled downgrade starts with the first invoice Stripe bills at its price. An invoice
    finalized before the price swap (Stripe drafts the renewal ~1h before charging) still bills
    the current plan, so the downgrade stays scheduled for the next cycle. A scheduled FREE is a
    cancellation, which Stripe ends without a renewal invoice.
    """
    if scheduled is None or scheduled.code == "FREE":
        return current, None
    if cycle_price_id is not None and cycle_price_id == scheduled.stripe_price_id:
        return scheduled, None
    return current, scheduled.id


class _PlanActivation(NamedTuple):
    """Outcome of `_activate_or_renew_subscription` the caller still has to act on."""

    replaced_sub_id: str | None
    # New plan bucket minus the old one, to replay on the live Redis wallet.
    plan_delta: Decimal
    # The wallet this activation wrote, kept so its row version is the one this change
    # committed: a re-read after commit could return a later version and double-count it.
    wallet: Wallet


def _validate_redirect_url(raw_url: str | None, default_url: str) -> str:
    """Ensure client-provided checkout redirect URLs stay within trusted frontend origins."""
    if not raw_url:
        return default_url
    parsed = urlparse(raw_url.strip())
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise InvalidRedirectUrlException()

    settings = get_settings()
    allowed_origins: set[tuple[str, str]] = set()
    for origin in [settings.stripe.frontend_base_url, *settings.app.cors_origins]:
        origin_parsed = urlparse(origin.strip())
        if origin_parsed.scheme in ("http", "https") and origin_parsed.netloc:
            allowed_origins.add((origin_parsed.scheme.lower(), origin_parsed.netloc.lower()))

    if (parsed.scheme.lower(), parsed.netloc.lower()) not in allowed_origins:
        raise RedirectUrlOriginNotAllowedException()
    return raw_url.strip()


def _checkout_redirect_urls(
    success_url: str | None, cancel_url: str | None, item_type: str
) -> tuple[str, str]:
    """Validate client redirect URLs, defaulting to the billing page for this checkout type."""
    base_url = get_settings().stripe.frontend_base_url.rstrip("/")
    billing_url = f"{base_url}/dashboard/billing"
    return (
        _validate_redirect_url(success_url, f"{billing_url}?checkout=success&type={item_type}"),
        _validate_redirect_url(cancel_url, f"{billing_url}?checkout=cancel&type={item_type}"),
    )


def _with_tx_param(url: str, tx_ref: str) -> str:
    """Tag a Stripe cancel URL with the transaction id so the landing page can release it."""
    parsed = urlparse(url)
    query = [(k, v) for k, v in parse_qsl(parsed.query, keep_blank_values=True) if k != "tx"]
    query.append(("tx", tx_ref))
    return parsed._replace(query=urlencode(query)).geturl()


def payment_email_context(
    tx: PaymentTransaction,
    *,
    purchase_type: str,
    item_name: str,
    plan_name: str | None = None,
    credits_granted: Decimal | None = None,
    balance_after: Decimal | None = None,
    period_end: datetime | None = None,
) -> dict[str, str]:
    """Pre-formatted PAYMENT_SUCCEEDED email context (same formats as the receipt PDF)."""
    granted = credits_granted if credits_granted is not None else Decimal(tx.credits_granted)
    bonus = Decimal(tx.bonus_credits or 0)
    context = {
        "purchaseType": purchase_type,
        "itemName": item_name,
        "creditsGranted": format_credits(granted),
        "amountUsd": format_usd(extract_amount_usd(tx)),
        "transactionId": tx.transaction_id,
        "paidAt": format_datetime_vn(tx.completed_at or datetime.now(UTC)),
    }
    if bonus > 0:
        context["bonusCredits"] = f"+{format_credits(bonus)}"
    if plan_name:
        context["planName"] = plan_name
    if balance_after is not None:
        context["balanceAfter"] = format_credits(balance_after)
    if period_end is not None:
        context["periodEnd"] = format_datetime_vn(period_end)
    return context


class PaymentService:
    """Orchestrates Stripe Checkout, idempotent webhooks, saved cards, and Auto Top-up."""

    def __init__(
        self,
        *,
        wallet_repo: WalletRepository,
        plan_repo: PlanRepository,
        user_repo: UserRepository,
        entitlement_guard: EntitlementGuard,
        wallet_service: WalletService,
        notification_service: NotificationService | None = None,
        stripe_client: BaseStripeClient | None = None,
        redis_client: aioredis.Redis | None = None,
    ) -> None:
        self.wallet_repo = wallet_repo
        self.plan_repo = plan_repo
        self.user_repo = user_repo
        self.entitlement_guard = entitlement_guard
        self.wallet_service = wallet_service
        self.notification_service = notification_service
        self.stripe_client = stripe_client or get_stripe_client()
        self.redis = redis_client

    async def _ensure_stripe_customer(self, host_id: str) -> str:
        """Return a valid Stripe Customer ID, (re)creating and persisting one when needed."""
        user = await self.user_repo.get_by_id(host_id, include_profile=True, include_wallet=True)
        if user is None or user.profile is None:
            raise UserProfileNotFoundException()
        stored_id = user.profile.stripe_customer_id
        if stored_id:
            # A stored ID can be stale: created by the offline mock, in another Stripe
            # account/sandbox, or deleted in the Dashboard. Stripe then rejects every call
            # with "No such customer", so verify it and transparently replace it.
            if await self.stripe_client.customer_exists(str(stored_id)):
                return str(stored_id)
            logger.warning(
                "Stored Stripe customer %s is missing for host %s; creating a new one",
                stored_id,
                host_id,
            )

        customer_id = await self.stripe_client.create_customer(
            email=user.email,
            name=user.profile.full_name,
            host_id=host_id,
        )
        user.profile.stripe_customer_id = customer_id
        await self.user_repo.session.flush()
        return customer_id

    async def create_subscription_checkout(
        self,
        user: User,
        req: SubscriptionCheckoutRequest,
    ) -> CheckoutSessionResponse:
        """Create a Stripe Checkout Session (mode=subscription) for PRO/BUSINESS/ENTERPRISE."""
        if req.plan_code == "FREE":
            raise FreePlanCheckoutNotAllowedException()

        plan = await self.plan_repo.get_plan_by_code(req.plan_code)
        if plan is None or not plan.is_active:
            raise PlanNotFoundException(f"Plan '{req.plan_code}' not found")

        current_sub = await self.plan_repo.get_subscription_by_host_id(user.id, include_plan=True)
        if (
            current_sub is not None
            and current_sub.plan is not None
            and current_sub.status == "ACTIVE"
            and current_sub.plan.code == plan.code
            and not current_sub.cancel_at_period_end
        ):
            raise AlreadySubscribedToPlanException(
                f"You are already subscribed to the {plan.code} plan"
            )
        if (
            current_sub is not None
            and current_sub.plan is not None
            and current_sub.plan.code != "FREE"
            and current_sub.status == "ACTIVE"
            and plan.sort_order < current_sub.plan.sort_order
        ):
            # A new checkout would switch plans immediately and forfeit the paid period. A
            # PAST_DUE period is unpaid, so moving to a cheaper plan right away loses nothing.
            raise PlanDowngradeRequiresScheduleException()

        customer_id = await self._ensure_stripe_customer(user.id)
        success_url, cancel_url = _checkout_redirect_urls(req.success_url, req.cancel_url, "plan")

        promo_meta, stripe_promo_id, final_usd = await self._resolve_checkout_promo(
            host_id=user.id,
            promo_code=req.promo_code,
            item_type="SUBSCRIPTION",
            price_usd=plan.price_usd,
        )

        tx_ref = f"sub_chk_{uuid.uuid4().hex[:16]}"
        metadata = {
            "item_type": "plan",
            "host_id": user.id,
            "plan_code": plan.code,
            "transaction_id": tx_ref,
        }
        if promo_meta.get("promoCode"):
            metadata["promo_code"] = str(promo_meta["promoCode"])

        tx = PaymentTransaction(
            host_id=user.id,
            transaction_id=tx_ref,
            type="SUBSCRIPTION",
            provider="STRIPE",
            amount=plan.monthly_credits,
            credits_granted=plan.monthly_credits,
            bonus_credits=ZERO_CREDITS,
            bucket="PLAN",
            plan_id=plan.id,
            status="PENDING",
            metadata_json={
                "amountUsd": f"{final_usd:.2f}",
                "planCode": plan.code,
                "stripeCustomerId": customer_id,
                **promo_meta,
            },
        )
        session = await self._open_stripe_checkout_with_tx(
            tx=tx,
            reserve_before_stripe=bool(stripe_promo_id),
            customer_id=customer_id,
            mode="subscription",
            price_id=plan.stripe_price_id,
            unit_amount_cents=usd_to_cents(plan.price_usd),
            product_name=f"VoiceBridge {plan.name} Monthly",
            success_url=success_url,
            cancel_url=cancel_url,
            metadata=metadata,
            tx_ref=tx_ref,
            promotion_code_id=stripe_promo_id,
        )

        return CheckoutSessionResponse(
            session_id=session.id,
            checkout_url=session.url,
            transaction_id=tx_ref,
            provider="STRIPE",
            amount_usd=final_usd,
            credits_granted=plan.monthly_credits,
            bonus_credits=ZERO_CREDITS,
        )

    async def preview_stripe_promo(
        self,
        user: User,
        req: PromoPreviewRequest,
    ) -> PromoPreviewResponse:
        """Validate a STRIPE_DISCOUNT code and price it against every paid plan or credit pack."""
        await self._check_promo_code_rate_limit(user.id)
        promo = await load_valid_stripe_promo(
            wallet_repo=self.wallet_repo,
            host_id=user.id,
            code=req.code,
            item_type=req.item_type,
            now=datetime.now(UTC),
            allow_own_pending=True,
        )
        if req.item_type == "SUBSCRIPTION":
            priced = [
                (plan.code, Decimal(plan.price_usd))
                for plan in await self.plan_repo.list_active_plans()
                if plan.code != "FREE"
            ]
        else:
            priced = [
                (pack.code, Decimal(pack.price_usd))
                for pack in await self.plan_repo.list_active_credit_packs()
            ]
        return PromoPreviewResponse(
            code=promo.code,
            item_type=req.item_type,
            discount_type=str(promo.discount_type or "PERCENT"),
            discount_value=Decimal(promo.discount_value or ZERO_CREDITS),
            duration=promo.duration,
            duration_in_months=promo.duration_in_months,
            items=[
                _preview_promo_item(promo, req.item_type, code, price) for code, price in priced
            ],
        )

    async def _check_promo_code_rate_limit(
        self, host_id: str, *, now: datetime | None = None
    ) -> None:
        """Fixed one-minute window per host; fails open so a Redis outage never blocks checkout."""
        if self.redis is None:
            return
        epoch_sec = int((now or datetime.now(UTC)).timestamp())
        key = f"promo_check:rl:{host_id}:{epoch_sec // 60}"
        try:
            async with self.redis.pipeline(transaction=True) as pipe:
                pipe.incr(key)
                pipe.expire(key, 60, nx=True)
                count, _ = await pipe.execute()
        except RedisError as exc:
            logger.warning("Promo code rate-limit Redis error (fail-open): %s", exc)
            return
        if int(count) > PROMO_CODE_CHECK_LIMIT_PER_MINUTE:
            raise PromoPreviewRateLimitedException(retry_after=max(1, 60 - epoch_sec % 60))

    async def _release_own_pending_promo_checkouts(self, host_id: str, promo_code: str) -> None:
        """Expire the host's earlier open checkouts for this code so a retry is not blocked.

        A session that already completed (paid in another tab) is left PENDING for its webhook,
        so the locked validation that follows still rejects the duplicate with 409.
        """
        promo = await self.wallet_repo.get_promo_code_by_code(
            promo_code.strip().upper(), active_only=False
        )
        if promo is None or promo.promo_type != "STRIPE_DISCOUNT":
            return
        pending = await self.wallet_repo.list_host_pending_stripe_promo_checkouts(
            host_id, promo.id, now=datetime.now(UTC)
        )
        for stale in pending:
            session_id = str((stale.metadata_json or {}).get("stripeSessionId") or "")
            # No session id yet means a concurrent request is still opening it: leave it alone.
            if not session_id or not await self._expire_stripe_checkout(session_id):
                continue
            tx = await self.wallet_repo.get_transaction_by_provider_id(
                stale.transaction_id, for_update=True
            )
            if tx is None or tx.status != "PENDING":
                continue
            tx.status = "CANCELLED"
            tx.completed_at = datetime.now(UTC)
            tx.metadata_json = {**tx.metadata_json, "expiredReason": "superseded_by_new_checkout"}
            await self.wallet_repo.session.commit()

    async def cancel_stripe_checkout(
        self, host_id: str, transaction_id: str
    ) -> CancelCheckoutResponse:
        """Release a host's open Stripe checkout when they return through its cancel URL.

        Idempotent: settled, VietQR or still-opening rows are returned unchanged, and a session
        that was already paid stays PENDING so its completion webhook can still grant it.
        """
        tx = await self.wallet_repo.get_transaction_by_provider_id(transaction_id)
        if tx is None or tx.host_id != host_id:
            raise PaymentTransactionNotFoundException()
        session_id = str((tx.metadata_json or {}).get("stripeSessionId") or "")
        if tx.provider != "STRIPE" or tx.status != "PENDING" or not session_id:
            return CancelCheckoutResponse(transaction_id=tx.transaction_id, status=tx.status)
        if await self._expire_stripe_checkout(session_id):
            locked = await self.wallet_repo.get_transaction_by_provider_id(
                transaction_id, for_update=True
            )
            if locked is not None and locked.status == "PENDING":
                locked.status = "CANCELLED"
                locked.completed_at = datetime.now(UTC)
                locked.metadata_json = {
                    **(locked.metadata_json or {}),
                    "expiredReason": "cancelled_by_host",
                }
                await self.wallet_repo.session.commit()
                tx = locked
        return CancelCheckoutResponse(transaction_id=tx.transaction_id, status=tx.status)

    async def _expire_stripe_checkout(self, session_id: str) -> bool:
        """Expire a Checkout Session; True when it can no longer be paid."""
        try:
            await self.stripe_client.expire_checkout_session(session_id)
            return True
        except StripeResourceMissingError:
            return True
        except BadRequestException:
            # Not `open` any more: either it expired on its own or the customer already paid.
            status = await self.stripe_client.retrieve_checkout_session_status(session_id)
            return status == "expired"

    async def _resolve_checkout_promo(
        self,
        *,
        host_id: str,
        promo_code: str | None,
        item_type: StripeCheckoutItemType,
        price_usd: Decimal,
    ) -> tuple[dict[str, str], str | None, Decimal]:
        """Validate optional promoCode and return (meta, stripe_promo_id, final_usd).

        PaymentService only opens Stripe checkouts; the routers send VIETQR requests to
        VietQRPaymentService, which rejects any promoCode itself.
        """
        normalized_price = Decimal(price_usd).quantize(TWO_DP, rounding=ROUND_HALF_UP)
        if not promo_code:
            return {}, None, normalized_price
        # Checkout validates the code too, so it must spend the same budget as previews or it
        # would be an unlimited way to probe for codes.
        await self._check_promo_code_rate_limit(host_id)
        # Stripe HTTP calls happen here, before the promo row is locked below.
        await self._release_own_pending_promo_checkouts(host_id, promo_code)
        promo = await validate_stripe_promo_for_checkout(
            wallet_repo=self.wallet_repo,
            host_id=host_id,
            code=promo_code,
            item_type=item_type,
            price_usd=normalized_price,
            now=datetime.now(UTC),
            lock_promo=True,
        )
        discount_usd, final_usd = compute_stripe_discount(normalized_price, promo)
        return (
            {
                "promoCode": promo.code,
                "promoCodeId": str(promo.id),
                "originalAmountUsd": f"{normalized_price:.2f}",
                "discountAmountUsd": f"{discount_usd:.2f}",
            },
            promo.stripe_promotion_code_id,
            final_usd,
        )

    async def create_topup_checkout(
        self,
        user: User,
        req: WalletTopupRequest,
    ) -> CheckoutSessionResponse:
        """Create a Stripe Checkout Session (mode=payment) for PACK_S/M/L with tier bonus."""
        pack = await self.plan_repo.get_credit_pack_by_code(req.pack_code)
        if pack is None or not pack.is_active:
            raise CreditPackNotFoundException(f"Credit pack '{req.pack_code}' not found")

        subscription = await self.plan_repo.get_subscription_by_host_id(
            user.id, include_plan=True
        )
        bonus_pct = active_topup_bonus_pct(subscription)
        bonus_credits, total_credits = compute_topup_bonus(pack.base_credits, bonus_pct)

        customer_id = await self._ensure_stripe_customer(user.id)
        success_url, cancel_url = _checkout_redirect_urls(req.success_url, req.cancel_url, "pack")

        promo_meta, stripe_promo_id, final_usd = await self._resolve_checkout_promo(
            host_id=user.id,
            promo_code=req.promo_code,
            item_type="TOPUP",
            price_usd=pack.price_usd,
        )

        tx_ref = f"topup_chk_{uuid.uuid4().hex[:16]}"
        metadata = {
            "item_type": "pack",
            "host_id": user.id,
            "pack_code": pack.code,
            "transaction_id": tx_ref,
            "bonus_credits": f"{bonus_credits:.2f}",
            "total_credits": f"{total_credits:.2f}",
        }
        if promo_meta.get("promoCode"):
            metadata["promo_code"] = str(promo_meta["promoCode"])

        tx = PaymentTransaction(
            host_id=user.id,
            transaction_id=tx_ref,
            type="TOP_UP",
            provider="STRIPE",
            amount=total_credits,
            credits_granted=total_credits,
            bonus_credits=bonus_credits,
            bucket="TOPUP",
            credit_pack_id=pack.id,
            status="PENDING",
            metadata_json={
                "amountUsd": f"{final_usd:.2f}",
                "packCode": pack.code,
                "bonusPct": bonus_pct,
                "stripeCustomerId": customer_id,
                **promo_meta,
            },
        )
        session = await self._open_stripe_checkout_with_tx(
            tx=tx,
            reserve_before_stripe=bool(stripe_promo_id),
            customer_id=customer_id,
            mode="payment",
            price_id=pack.stripe_price_id,
            unit_amount_cents=usd_to_cents(pack.price_usd),
            product_name=f"VoiceBridge {pack.name} ({total_credits:.0f} Credits)",
            success_url=success_url,
            cancel_url=cancel_url,
            metadata=metadata,
            tx_ref=tx_ref,
            promotion_code_id=stripe_promo_id,
        )

        return CheckoutSessionResponse(
            session_id=session.id,
            checkout_url=session.url,
            transaction_id=tx_ref,
            provider="STRIPE",
            amount_usd=final_usd,
            credits_granted=total_credits,
            bonus_credits=bonus_credits,
        )

    async def _open_stripe_checkout_with_tx(
        self,
        *,
        tx: PaymentTransaction,
        reserve_before_stripe: bool,
        customer_id: str,
        mode: str,
        price_id: str | None,
        unit_amount_cents: int,
        product_name: str,
        success_url: str,
        cancel_url: str,
        metadata: dict[str, str],
        tx_ref: str,
        promotion_code_id: str | None,
    ) -> Any:
        """Persist PENDING promo reservation before Stripe HTTP call to close TOCTOU races."""
        if reserve_before_stripe:
            await self.wallet_repo.create_transaction(tx)
            await self.wallet_repo.session.commit()
        try:
            session = await self.stripe_client.create_checkout_session(
                customer_id=customer_id,
                mode=mode,
                price_id=price_id,
                unit_amount_cents=unit_amount_cents,
                product_name=product_name,
                success_url=success_url,
                cancel_url=_with_tx_param(cancel_url, tx_ref),
                metadata=metadata,
                client_reference_id=tx_ref,
                idempotency_key=tx_ref,
                promotion_code_id=promotion_code_id,
            )
        except Exception:
            if reserve_before_stripe:
                tx.status = "FAILED"
                await self.wallet_repo.session.commit()
            raise
        tx.metadata_json = {**(tx.metadata_json or {}), "stripeSessionId": session.id}
        if not reserve_before_stripe:
            await self.wallet_repo.create_transaction(tx)
        await self.wallet_repo.session.commit()
        return session

    async def handle_stripe_webhook(
        self,
        raw_body: bytes,
        signature_header: str | None,
    ) -> StripeWebhookResponse:
        """Verify Stripe webhook signature and apply subscription/top-up updates idempotently."""
        settings = get_settings()
        webhook_secret = settings.stripe.webhook_secret
        if webhook_secret:
            verify_stripe_webhook_signature(
                raw_body,
                signature_header,
                webhook_secret,
                tolerance_seconds=settings.stripe.webhook_tolerance_seconds,
            )
        elif not settings.app.is_local:
            raise WebhookSigningSecretNotConfiguredException()

        try:
            event: dict[str, Any] = json.loads(raw_body.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            raise InvalidWebhookPayloadException() from exc

        event_type = str(event.get("type") or "")
        data_obj = (event.get("data") or {}).get("object") or {}
        if not event_type or not isinstance(data_obj, dict):
            raise MalformedWebhookEventException()

        processed = False
        if event_type in ("checkout.session.completed", "checkout.session.async_payment_succeeded"):
            processed = await self._handle_checkout_completed(
                data_obj,
                require_paid=(event_type == "checkout.session.completed"),
            )
        elif event_type == "checkout.session.expired":
            processed = await self._handle_checkout_expired(data_obj)
        elif event_type == "invoice.paid":
            processed = await self._handle_invoice_paid(data_obj)
        elif event_type == "invoice.payment_failed":
            processed = await self._handle_invoice_payment_failed(data_obj)
        elif event_type == "customer.subscription.deleted":
            processed = await self._handle_subscription_deleted(data_obj)
        elif event_type in ("payment_intent.succeeded", "payment_intent.payment_failed"):
            processed = await self._handle_payment_intent_event(event_type, data_obj)
        else:
            logger.info("Ignoring unhandled Stripe webhook event type: %s", event_type)

        return StripeWebhookResponse(received=True, event_type=event_type, processed=processed)

    async def _handle_checkout_completed(
        self,
        session_obj: dict[str, Any],
        *,
        require_paid: bool = True,
    ) -> bool:
        payment_status = session_obj.get("payment_status")
        if (
            require_paid
            and payment_status is not None
            and str(payment_status) not in ("paid", "no_payment_required")
        ):
            logger.info(
                "Deferring checkout.session.completed with payment_status=%s", payment_status
            )
            return False

        metadata = session_obj.get("metadata") or {}
        tx_ref = str(metadata.get("transaction_id") or session_obj.get("client_reference_id") or "")
        if not tx_ref:
            logger.warning("Stripe checkout.session.completed missing transaction_id metadata")
            return False

        # Redeliveries of a completed checkout need neither the Stripe call nor the lock.
        seen = await self.wallet_repo.get_transaction_by_provider_id(tx_ref)
        if seen is not None and seen.status == "SUCCEEDED":
            return False
        # Fetched before any row lock so no lock is held across the Stripe HTTP call.
        stripe_period = await self._subscription_period(session_obj.get("subscription"))
        tx = await self.wallet_repo.get_transaction_by_provider_id(tx_ref, for_update=True)
        if tx is None:
            logger.warning("Stripe webhook referenced unknown transaction_id=%s", tx_ref)
            return False
        if tx.status == "SUCCEEDED":
            return False
        # Lock the host row so this cannot interleave with a concurrent account deletion.
        if await self._is_deleted_host(tx.host_id, for_update=True):
            await self._reject_checkout_for_deleted_host(tx, session_obj)
            return False

        reconcile_stripe_checkout_amounts(tx, session_obj)

        item_type = str(metadata.get("item_type") or "")
        if item_type == "pack" or tx.type == "TOP_UP":
            await self._complete_topup_checkout(tx, metadata)
            return True
        if item_type == "plan" or tx.type == "SUBSCRIPTION":
            return await self._complete_plan_checkout(tx, metadata, session_obj, stripe_period)
        return False

    async def _settle_checkout_promo_redemption(self, tx: PaymentTransaction) -> None:
        raw_promo_id = (tx.metadata_json or {}).get("promoCodeId")
        if not raw_promo_id:
            return
        try:
            promo_uuid = uuid.UUID(str(raw_promo_id))
        except ValueError:
            return
        recorded = await record_stripe_promo_redemption_idempotent(
            wallet_repo=self.wallet_repo,
            promo_id=promo_uuid,
            host_id=tx.host_id,
        )
        if recorded:
            return
        # Any IntegrityError lands here; only an existing (promo, host) redemption means reuse.
        if not await self.wallet_repo.has_user_redeemed_promo(promo_uuid, tx.host_id):
            logger.error(
                "Stripe promo %s redemption for host %s on tx %s could not be recorded",
                raw_promo_id,
                tx.host_id,
                tx.transaction_id,
            )
            return
        # Redeliveries of this tx never get here (it is already SUCCEEDED), so a second
        # paid checkout used the code again, e.g. an async payment that outlived the
        # pending-lock window. The charge stands; flag it so admins can review it.
        logger.warning(
            "Stripe promo %s used again by host %s on tx %s; redemption not recorded",
            raw_promo_id,
            tx.host_id,
            tx.transaction_id,
        )
        tx.metadata_json = {**(tx.metadata_json or {}), "promoRedemptionDuplicate": True}

    async def _subscription_period(
        self, external_sub_id: object
    ) -> tuple[datetime, datetime] | None:
        """Stripe's current period for a checkout's subscription; None falls back to 30 days."""
        if not external_sub_id:
            return None
        try:
            return await self.stripe_client.retrieve_subscription_period(str(external_sub_id))
        except AppException as exc:
            logger.warning(
                "Could not read the billing period of Stripe subscription %s: %s",
                external_sub_id,
                exc,
            )
            return None

    async def _complete_topup_checkout(
        self, tx: PaymentTransaction, metadata: dict[str, Any]
    ) -> None:
        """Credit a paid credit-pack checkout to the TOPUP bucket and email a receipt."""
        credits = Decimal(tx.credits_granted)
        wallet = await self.wallet_service.grant_bucket_credits(
            host_id=tx.host_id,
            bucket="TOPUP",
            amount=credits,
            event_type="GRANT_TOPUP",
            reference_id=tx.transaction_id,
            description=f"Stripe Top-up ({metadata.get('pack_code', 'PACK')})",
        )
        tx.status = "SUCCEEDED"
        tx.completed_at = datetime.now(UTC)
        await self._settle_checkout_promo_redemption(tx)
        await self.wallet_repo.session.commit()
        await self.wallet_service.credit_redis_wallet_delta_if_active(wallet, "TOPUP", credits)
        pack_code = str(metadata.get("pack_code") or tx.metadata_json.get("packCode") or "")
        pack = await self.plan_repo.get_credit_pack_by_code(pack_code) if pack_code else None
        await self._notify_host(
            host_id=tx.host_id,
            event=NotificationEvent.PAYMENT_SUCCEEDED,
            dedup_key=f"stripe_tx:{tx.transaction_id}",
            context=payment_email_context(
                tx,
                purchase_type="TOPUP",
                item_name=(
                    f"Credit pack {pack.name} ({pack.code})"
                    if pack is not None
                    else f"Credit pack {pack_code or 'PACK'}"
                ),
                balance_after=wallet.total_credits,
            ),
        )

    async def _complete_plan_checkout(
        self,
        tx: PaymentTransaction,
        metadata: dict[str, Any],
        session_obj: dict[str, Any],
        stripe_period: tuple[datetime, datetime] | None,
    ) -> bool:
        """Activate the purchased plan, cancel any superseded Stripe subscription, and email."""
        host_id = tx.host_id
        plan_code = str(metadata.get("plan_code") or tx.metadata_json.get("planCode") or "")
        plan = (
            await self.plan_repo.get_plan_by_id(tx.plan_id)
            if tx.plan_id is not None
            else await self.plan_repo.get_plan_by_code(plan_code)
        )
        if plan is None:
            logger.error("Plan missing for Stripe checkout tx=%s", tx.transaction_id)
            return False

        now = datetime.now(UTC)
        period_start, period_end = _billing_period_or_default(stripe_period, now)
        external_sub_id = session_obj.get("subscription")
        activation = await self._activate_or_renew_subscription(
            host_id=host_id,
            plan_id=plan.id,
            plan_code=plan.code,
            monthly_credits=Decimal(plan.monthly_credits),
            external_sub_id=str(external_sub_id) if external_sub_id else None,
            period_start=period_start,
            period_end=period_end,
            reference_id=tx.transaction_id,
        )
        tx.status = "SUCCEEDED"
        tx.completed_at = now
        await self._settle_checkout_promo_redemption(tx)
        await self.wallet_repo.session.commit()
        replaced_sub_id = activation.replaced_sub_id
        if replaced_sub_id:
            # Cancel the superseded Stripe subscription to prevent parallel double-billing.
            try:
                await self.stripe_client.cancel_subscription(replaced_sub_id)
            except Exception as exc:  # noqa: BLE001
                logger.error(
                    "Failed to cancel superseded Stripe subscription %s for host %s: %s",
                    replaced_sub_id,
                    host_id,
                    exc,
                )
        await self.entitlement_guard.invalidate(host_id)
        wallet = activation.wallet
        await self.wallet_service.apply_bucket_deltas_to_redis(
            wallet, plan=activation.plan_delta
        )
        await self._notify_host(
            host_id=host_id,
            event=NotificationEvent.PAYMENT_SUCCEEDED,
            dedup_key=f"stripe_sub:{tx.transaction_id}",
            context=payment_email_context(
                tx,
                purchase_type="PLAN",
                item_name=f"{plan.name} plan",
                plan_name=plan.name,
                credits_granted=Decimal(plan.monthly_credits),
                balance_after=wallet.total_credits,
                period_end=period_end,
            ),
        )
        return True

    async def _handle_checkout_expired(self, session_obj: dict[str, Any]) -> bool:
        """Mark abandoned Stripe Checkout sessions CANCELLED instead of leaving them PENDING."""
        metadata = session_obj.get("metadata") or {}
        if not isinstance(metadata, dict):
            metadata = {}
        tx_id = str(metadata.get("transaction_id") or session_obj.get("client_reference_id") or "")
        if not tx_id:
            return False

        tx = await self.wallet_repo.get_transaction_by_provider_id(tx_id, for_update=True)
        if tx is None or tx.status != "PENDING":
            return False

        tx.status = "CANCELLED"
        tx.completed_at = datetime.now(UTC)
        tx.metadata_json = {**tx.metadata_json, "expiredReason": "checkout_session_expired"}
        await self.wallet_repo.session.commit()
        return True

    async def _handle_invoice_paid(self, invoice_obj: dict[str, Any]) -> bool:
        """Process recurring Stripe subscription renewals (billing_reason=subscription_cycle)."""
        billing_reason = str(invoice_obj.get("billing_reason") or "")
        # Only process scheduled recurring cycle invoices; checkout/proration updates
        # are handled by their own flows.
        if billing_reason != "subscription_cycle":
            return False

        external_sub_id = str(invoice_obj.get("subscription") or "")
        invoice_id = str(invoice_obj.get("id") or "")
        if not external_sub_id or not invoice_id:
            return False

        # Serialize concurrent invoice.paid deliveries on the Subscription row lock FIRST,
        # because SELECT ... FOR UPDATE on a non-existent transaction row acquires no lock.
        subscription = await self.plan_repo.get_subscription_by_external_id(
            external_sub_id, for_update=True
        )
        if subscription is None or subscription.plan is None:
            return False
        if await self._skip_closed_account_event(subscription, event_type="invoice.paid"):
            return False

        tx_ref = f"stripe_inv_{invoice_id}"
        existing = await self.wallet_repo.get_transaction_by_provider_id(tx_ref)
        if existing is not None:
            return False

        invoice_period = invoice_billing_period(invoice_obj)
        if (
            invoice_period is not None
            and subscription.current_period_start is not None
            and invoice_period[0] <= ensure_utc(subscription.current_period_start)
        ):
            return False

        now = datetime.now(UTC)
        period_start, period_end = _billing_period_or_default(invoice_period, now)
        plan, pending_plan_id = _renewal_plan(
            subscription.plan, subscription.scheduled_plan, invoice_cycle_price_id(invoice_obj)
        )

        try:
            activation = await self._activate_or_renew_subscription(
                host_id=subscription.host_id,
                plan_id=plan.id,
                plan_code=plan.code,
                monthly_credits=Decimal(plan.monthly_credits),
                external_sub_id=external_sub_id,
                period_start=period_start,
                period_end=period_end,
                reference_id=tx_ref,
                scheduled_plan_id=pending_plan_id,
            )

            amount_paid_cents = int(invoice_obj.get("amount_paid") or 0)
            amount_usd = (Decimal(amount_paid_cents) / HUNDRED).quantize(
                TWO_DP, rounding=ROUND_HALF_UP
            )
            await self.wallet_repo.create_transaction(
                PaymentTransaction(
                    host_id=subscription.host_id,
                    transaction_id=tx_ref,
                    type="SUBSCRIPTION",
                    provider="STRIPE",
                    amount=Decimal(plan.monthly_credits),
                    credits_granted=Decimal(plan.monthly_credits),
                    bonus_credits=ZERO_CREDITS,
                    bucket="PLAN",
                    plan_id=plan.id,
                    status="SUCCEEDED",
                    metadata_json={
                        "amountUsd": f"{amount_usd:.2f}",
                        "planCode": plan.code,
                        "stripeInvoiceId": invoice_id,
                    },
                    completed_at=now,
                )
            )
            await self.wallet_repo.session.commit()
        except IntegrityError:
            await self.wallet_repo.session.rollback()
            return False
        await self.entitlement_guard.invalidate(subscription.host_id)
        await self.wallet_service.apply_bucket_deltas_to_redis(
            activation.wallet, plan=activation.plan_delta
        )
        return True

    async def _handle_invoice_payment_failed(self, invoice_obj: dict[str, Any]) -> bool:
        """Transition Stripe subscription to PAST_DUE to start the 3-day Grace Period."""
        external_sub_id = str(invoice_obj.get("subscription") or "")
        if not external_sub_id:
            return False

        subscription = await self.plan_repo.get_subscription_by_external_id(
            external_sub_id, for_update=True
        )
        if subscription is None:
            return False
        if await self._skip_closed_account_event(
            subscription, event_type="invoice.payment_failed"
        ):
            return False
        if await self._is_settled_or_stale_invoice(invoice_obj, subscription):
            logger.info(
                "Ignoring invoice.payment_failed for settled or past-period invoice %s (%s)",
                invoice_obj.get("id"),
                external_sub_id,
            )
            return False

        now = datetime.now(UTC)
        subscription.status = "PAST_DUE"
        if subscription.past_due_since is None:
            subscription.past_due_since = now
        await self.plan_repo.session.flush()
        await self.plan_repo.session.commit()

        await self._notify_host(
            host_id=subscription.host_id,
            event=NotificationEvent.STRIPE_PAST_DUE,
            dedup_key=f"past_due:{external_sub_id}:{now.strftime('%Y-%m-%d')}",
            context={
                "planName": subscription.plan.name if subscription.plan else "Subscription",
                "graceDays": "3",
            },
        )
        return True

    async def _is_settled_or_stale_invoice(
        self, invoice_obj: dict[str, Any], subscription: Subscription
    ) -> bool:
        """True when a failed invoice no longer says anything about the current period.

        Stripe does not order webhooks: a failure can arrive after the retry that paid the
        same invoice, or long after a newer cycle was paid. Only a failure for a period after
        the one already activated may start the Grace Period.
        """
        # The payload is the invoice as it was when the event was created (usually "open"), so
        # this rarely fires; the transaction lookup below is the check that catches late events.
        if invoice_obj.get("status") == "paid":
            return True
        invoice_id = str(invoice_obj.get("id") or "")
        if invoice_id and await self.wallet_repo.get_transaction_by_provider_id(
            f"stripe_inv_{invoice_id}"
        ):
            return True
        period = invoice_billing_period(invoice_obj)
        if period is None or subscription.current_period_start is None:
            return False
        # Equal starts mean this invoice's period is the one already activated (i.e. paid).
        return period[0] <= ensure_utc(subscription.current_period_start)

    async def _handle_subscription_deleted(self, sub_obj: dict[str, Any]) -> bool:
        """Downgrade host to FREE when Stripe terminates the subscription, preserving top-up."""
        external_sub_id = str(sub_obj.get("id") or "")
        if not external_sub_id:
            return False

        subscription = await self.plan_repo.get_subscription_by_external_id(
            external_sub_id, for_update=True
        )
        if subscription is None:
            return False
        # Stripe already ended this subscription, so there is nothing left to cancel there.
        if await self._skip_closed_account_event(
            subscription,
            event_type="customer.subscription.deleted",
            cancel_on_stripe=False,
        ):
            return False

        free_plan = await self.plan_repo.get_plan_by_code("FREE")
        if free_plan is None:
            return False

        wallet = await self.wallet_repo.get_by_host_id(subscription.host_id, for_update=True)
        expired_plan_credits = Decimal("0.00")
        if wallet is not None and wallet.plan_credits > ZERO_CREDITS:
            expired_plan_credits = Decimal(wallet.plan_credits)
            wallet.plan_credits = ZERO_CREDITS
            wallet.plan_credits_expires_at = None

        subscription.plan_id = free_plan.id
        subscription.status = "ACTIVE"
        subscription.payment_provider = "SYSTEM"
        subscription.external_subscription_id = None
        subscription.current_period_start = None
        subscription.current_period_end = None
        subscription.past_due_since = None
        subscription.cancel_at_period_end = False
        subscription.scheduled_plan_id = None

        if wallet is not None and expired_plan_credits > ZERO_CREDITS:
            await self.plan_repo.record_credit_ledger(
                CreditLedger(
                    host_id=subscription.host_id,
                    event_type="CREDIT_EXPIRED",
                    reference_id=f"sub_del_{external_sub_id}",
                    description="Plan credits reset after subscription cancellation",
                    credits_delta=-expired_plan_credits,
                    bucket_breakdown=ledger_bucket_breakdown(plan=-expired_plan_credits),
                    balance_after=wallet.total_credits,
                )
            )

        await self.wallet_repo.session.commit()
        await self.entitlement_guard.invalidate(subscription.host_id)
        if wallet is not None:
            await self.wallet_service.apply_bucket_deltas_to_redis(
                wallet, plan=-expired_plan_credits
            )
        return True

    async def _is_deleted_host(self, host_id: str, *, for_update: bool = False) -> bool:
        # Without for_update this read relies on the user not being loaded earlier in the
        # webhook's session; a cached row would hide a deletion committed since then.
        user = await self.user_repo.get_by_id(host_id, for_update=for_update)
        return user is not None and user.status == "DELETED"

    async def _skip_closed_account_event(
        self,
        subscription: Subscription,
        *,
        event_type: str,
        cancel_on_stripe: bool = True,
    ) -> bool:
        """Return True when a webhook must not touch this CANCELLED or deleted-host subscription.

        Side effect: a legacy deleted host's subscription is retired (see below) before skipping.
        """
        if subscription.status == "CANCELLED":
            # Deletion cancels on Stripe before committing, so billing events here mean an
            # invoice was already in flight or Stripe still bills: worth a look when reconciling.
            logger.warning(
                "Ignoring Stripe %s for cancelled subscription %s",
                event_type,
                subscription.external_subscription_id,
            )
            return True
        if not await self._is_deleted_host(subscription.host_id):
            return False
        await self._retire_deleted_host_subscription(
            subscription, event_type=event_type, cancel_on_stripe=cancel_on_stripe
        )
        return True

    async def _retire_deleted_host_subscription(
        self,
        subscription: Subscription,
        *,
        event_type: str,
        cancel_on_stripe: bool,
    ) -> None:
        """Stop billing for an account deleted before deletion cancelled its Stripe subscription.

        The row is marked CANCELLED only after Stripe confirms, so a failed cancel is retried on
        Stripe's next delivery instead of leaving the anonymized host billed every month.
        """
        logger.critical(
            "Stripe %s for deleted host %s on subscription %s; manual billing review required",
            event_type,
            subscription.host_id,
            subscription.external_subscription_id,
        )
        if cancel_on_stripe and subscription.external_subscription_id:
            await self._cancel_deleted_host_subscription(
                subscription.external_subscription_id, subscription.host_id
            )
        await self.plan_repo.mark_subscription_cancelled(subscription)
        await self.plan_repo.session.commit()

    async def _reject_checkout_for_deleted_host(
        self, tx: PaymentTransaction, session_obj: dict[str, Any]
    ) -> None:
        """Grant nothing to a deleted host, stop any subscription it created, flag the refund."""
        if tx.metadata_json.get("refundRequired"):
            return  # Duplicate delivery of an already handled checkout.
        logger.critical(
            "Stripe checkout tx=%s was paid after host %s was deleted; manual refund required",
            tx.transaction_id,
            tx.host_id,
        )
        refund_marker: dict[str, Any] = {"refundRequired": "HOST_DELETED"}
        new_sub_id = session_obj.get("subscription")
        if new_sub_id:
            await self._cancel_deleted_host_subscription(str(new_sub_id), tx.host_id)
            refund_marker["stripeSubscriptionId"] = str(new_sub_id)
        # Reassign so SQLAlchemy sees the JSON change; tx stays PENDING (nothing was granted).
        tx.metadata_json = {**tx.metadata_json, **refund_marker}
        await self.wallet_repo.session.commit()

    async def _cancel_deleted_host_subscription(self, subscription_id: str, host_id: str) -> None:
        """Cancel on Stripe or raise a 503 so Stripe redelivers the webhook and we retry."""
        try:
            await self.stripe_client.cancel_subscription(subscription_id)
        except StripeResourceMissingError:
            logger.info("Stripe subscription %s is already gone", subscription_id)
        except AppException as exc:
            await self.wallet_repo.session.rollback()
            logger.error(
                "Failed to cancel Stripe subscription %s of deleted host %s: %s",
                subscription_id,
                host_id,
                exc,
            )
            raise DeletedHostSubscriptionCancelFailedException() from exc

    async def _activate_or_renew_subscription(
        self,
        *,
        host_id: str,
        plan_id: uuid.UUID,
        plan_code: str,
        monthly_credits: Decimal,
        external_sub_id: str | None,
        period_start: datetime,
        period_end: datetime,
        reference_id: str,
        scheduled_plan_id: uuid.UUID | None = None,
    ) -> _PlanActivation:
        """Activate or renew host subscription and reset its plan bucket to a new cycle.

        `scheduled_plan_id` is the downgrade still pending after this cycle (None clears it).
        """
        replaced_sub_id: str | None = None
        subscription = await self.plan_repo.get_subscription_by_host_id(
            host_id, include_plan=True, for_update=True
        )
        if subscription is None:
            subscription = Subscription(
                host_id=host_id,
                plan_id=plan_id,
                status="ACTIVE",
                payment_provider="STRIPE",
                external_subscription_id=external_sub_id,
                current_period_start=period_start,
                current_period_end=period_end,
                past_due_since=None,
                cancel_at_period_end=False,
                scheduled_plan_id=None,
            )
            await self.plan_repo.create_subscription(subscription)
        else:
            if (
                external_sub_id
                and subscription.external_subscription_id
                and subscription.external_subscription_id != external_sub_id
            ):
                replaced_sub_id = subscription.external_subscription_id
            subscription.plan_id = plan_id
            subscription.status = "ACTIVE"
            subscription.payment_provider = "STRIPE"
            if external_sub_id:
                subscription.external_subscription_id = external_sub_id
            subscription.current_period_start = period_start
            subscription.current_period_end = period_end
            subscription.past_due_since = None
            subscription.cancel_at_period_end = False
            subscription.scheduled_plan_id = scheduled_plan_id
            await self.plan_repo.session.flush()

        wallet = await self.wallet_repo.get_by_host_id(host_id, for_update=True)
        if wallet is None:
            raise WalletNotFoundException()

        # Record expiration of leftover plan_credits before granting the new cycle allocation
        # so SUM(credits_delta) on credit_ledger always reconciles with balance_after.
        old_plan_credits = Decimal(wallet.plan_credits)
        if old_plan_credits > ZERO_CREDITS:
            wallet.plan_credits = ZERO_CREDITS
            await self.plan_repo.record_credit_ledger(
                CreditLedger(
                    host_id=host_id,
                    event_type="CREDIT_EXPIRED",
                    reference_id=f"{reference_id}_reset",
                    description=f"Previous cycle plan credits reset before {plan_code}",
                    credits_delta=-old_plan_credits,
                    bucket_breakdown=ledger_bucket_breakdown(plan=-old_plan_credits),
                    balance_after=wallet.total_credits,
                )
            )

        # Reset monthly plan bucket to the new cycle's full allocation (preserving promo & topup).
        wallet.plan_credits = monthly_credits.quantize(TWO_DP, rounding=ROUND_HALF_UP)
        wallet.plan_credits_expires_at = period_end
        await self.wallet_repo.session.flush()

        await self.plan_repo.record_credit_ledger(
            CreditLedger(
                host_id=host_id,
                event_type="GRANT_PLAN",
                reference_id=reference_id,
                description=f"Monthly plan credits ({plan_code})",
                credits_delta=wallet.plan_credits,
                bucket_breakdown=ledger_bucket_breakdown(plan=wallet.plan_credits),
                balance_after=wallet.total_credits,
            )
        )
        return _PlanActivation(replaced_sub_id, wallet.plan_credits - old_plan_credits, wallet)

    async def _notify_host(
        self,
        *,
        host_id: str,
        event: NotificationEvent,
        dedup_key: str,
        context: dict[str, Any],
    ) -> None:
        if self.notification_service is None:
            return
        try:
            user = await self.user_repo.get_by_id(host_id)
            # A deleted host's address is an anonymized placeholder; mailing it only bounces.
            if user is not None and user.status != "DELETED":
                await self.notification_service.send(
                    event=event,
                    to_email=user.email,
                    context=context,
                    dedup_key=dedup_key,
                )
        except Exception as exc:  # noqa: BLE001
            logger.warning("Non-fatal notification error (%s) for host %s: %s", event, host_id, exc)

    # -------------------------------------------------------------------------
    # EP03-S4: Saved Payment Methods (PCI-DSS SetupIntent) & Auto Top-up
    # -------------------------------------------------------------------------

    async def _handle_payment_intent_event(
        self, event_type: str, intent_obj: dict[str, Any]
    ) -> bool:
        """Settle an Auto Top-up charge whose outcome the worker could not confirm.

        Covers Stripe timeouts and `processing` intents. Checkout payments also emit these
        events but settle via checkout.session.completed, so only AUTO_TOP_UP rows react.
        """
        metadata = intent_obj.get("metadata") or {}
        tx_ref = str(metadata.get("transaction_id") or "")
        if not tx_ref:
            return False
        if event_type == "payment_intent.succeeded":
            return await self.settle_auto_topup_succeeded(
                tx_ref, payment_intent_id=str(intent_obj.get("id") or "")
            )
        last_error = intent_obj.get("last_payment_error") or {}
        reason = str(last_error.get("message") or "Payment failed")
        return await self.settle_auto_topup_failed(tx_ref, reason=reason)

    async def _lock_auto_topup(
        self, transaction_id: str, *, statuses: tuple[str, ...]
    ) -> PaymentTransaction | None:
        tx = await self.wallet_repo.get_transaction_by_provider_id(transaction_id, for_update=True)
        if tx is None or tx.type != "AUTO_TOP_UP" or tx.status not in statuses:
            return None
        return tx

    async def settle_auto_topup_succeeded(
        self, transaction_id: str, *, payment_intent_id: str
    ) -> bool:
        """Credit a confirmed Auto Top-up charge once; False if it was already settled.

        Stripe's success is authoritative: a row already marked FAILED (an error that looked
        final but was not) is still credited, from the amounts saved when it failed.
        """
        tx = await self._lock_auto_topup(transaction_id, statuses=("PENDING", "FAILED"))
        if tx is None:
            return False
        # Lock the host row (tx -> user, as in checkout) against a concurrent account deletion.
        if await self._is_deleted_host(tx.host_id, for_update=True):
            await self._flag_auto_topup_refund(tx, payment_intent_id)
            return False
        if tx.status == "FAILED":
            tx.credits_granted = Decimal(str(tx.metadata_json["intendedCredits"]))
            tx.bonus_credits = Decimal(str(tx.metadata_json["intendedBonusCredits"]))
        pack_code = str(tx.metadata_json.get("packCode") or "")
        pack = await self.plan_repo.get_credit_pack_by_code(pack_code) if pack_code else None
        pack_name = pack.name if pack is not None else pack_code or "PACK"
        credits = Decimal(tx.credits_granted)
        wallet = await self.wallet_service.grant_bucket_credits(
            host_id=tx.host_id,
            bucket="TOPUP",
            amount=credits,
            event_type="GRANT_AUTO_TOPUP",
            reference_id=tx.transaction_id,
            description=(
                f"Auto Top-up {pack_name} (+{tx.metadata_json.get('bonusPct', 0)}% bonus)"
            ),
        )
        tx.status = "SUCCEEDED"
        tx.completed_at = datetime.now(UTC)
        tx.metadata_json = {**tx.metadata_json, "stripePaymentIntentId": payment_intent_id}
        await self.wallet_repo.session.commit()
        await self.wallet_service.credit_redis_wallet_delta_if_active(wallet, "TOPUP", credits)
        await self._notify_host(
            host_id=tx.host_id,
            event=NotificationEvent.PAYMENT_SUCCEEDED,
            dedup_key=f"auto_topup_ok:{tx.transaction_id}",
            context=payment_email_context(
                tx,
                purchase_type="AUTO_TOPUP",
                item_name=f"Credit pack {pack_name} ({pack_code or 'PACK'})",
                balance_after=wallet.total_credits,
            ),
        )
        return True

    async def _flag_auto_topup_refund(
        self, tx: PaymentTransaction, payment_intent_id: str
    ) -> None:
        """Grant nothing to a deleted host; flag the captured charge for a manual refund."""
        if tx.metadata_json.get("refundRequired"):
            return  # Duplicate delivery of an already flagged charge.
        logger.critical(
            "Auto Top-up tx=%s was charged after host %s was deleted; manual refund required",
            tx.transaction_id,
            tx.host_id,
        )
        tx.metadata_json = {
            **tx.metadata_json,
            "refundRequired": "HOST_DELETED",
            "stripePaymentIntentId": payment_intent_id,
        }
        await self.wallet_repo.session.commit()

    async def settle_auto_topup_failed(self, transaction_id: str, *, reason: str) -> bool:
        """Record a definitively failed Auto Top-up and pause it so the card is not retried."""
        tx = await self._lock_auto_topup(transaction_id, statuses=("PENDING",))
        if tx is None:
            return False
        wallet = await self.wallet_repo.get_by_host_id(tx.host_id, for_update=True)
        if wallet is not None:
            wallet.auto_topup_enabled = False
        tx.metadata_json = {
            **tx.metadata_json,
            "error": reason,
            # Kept so a later payment_intent.succeeded can still credit the right amount.
            "intendedCredits": str(tx.credits_granted),
            "intendedBonusCredits": str(tx.bonus_credits),
        }
        tx.status = "FAILED"
        tx.credits_granted = ZERO_CREDITS
        tx.bonus_credits = ZERO_CREDITS
        await self.wallet_repo.session.commit()
        await self._notify_host(
            host_id=tx.host_id,
            event=NotificationEvent.AUTO_TOPUP_FAILED,
            dedup_key=f"auto_topup_fail:{tx.transaction_id}",
            context={"packCode": str(tx.metadata_json.get("packCode") or ""), "reason": reason},
        )
        return True

    async def create_setup_intent(self, user: User) -> SetupIntentResponse:
        """Create a Stripe SetupIntent for saving a card off-session (BUSINESS+ only)."""
        await self.entitlement_guard.require_feature(user.id, "allowAutoTopup")
        customer_id = await self._ensure_stripe_customer(user.id)
        await self.user_repo.session.commit()

        intent = await self.stripe_client.create_setup_intent(
            customer_id=customer_id,
            metadata={"host_id": user.id},
        )
        return SetupIntentResponse(
            setup_intent_id=intent.id,
            client_secret=intent.client_secret,
            customer_id=customer_id,
        )

    async def confirm_payment_method(
        self,
        user: User,
        payment_method_id: str,
    ) -> PaymentMethodItem:
        """Verify a vaulted Stripe PaymentMethod belongs to this host and persist it as default."""
        await self.entitlement_guard.require_feature(user.id, "allowAutoTopup")
        full_user = await self.user_repo.get_by_id(
            user.id, include_profile=True, include_wallet=True
        )
        customer_id = (
            full_user.profile.stripe_customer_id
            if full_user and full_user.profile
            else None
        )
        if not customer_id:
            raise StripeCustomerProfileMissingException()

        pm = await self.stripe_client.retrieve_payment_method(payment_method_id)
        if pm.customer_id is None and isinstance(self.stripe_client, MockStripeClient):
            # Bind newly minted offline pm_mock_* handle to this customer once.
            pm = self.stripe_client.register_mock_card(
                customer_id,
                payment_method_id=pm.id,
                brand=pm.brand,
                last4=pm.last4,
                exp_month=pm.exp_month,
                exp_year=pm.exp_year,
            )
        elif pm.customer_id != customer_id:
            raise PaymentMethodNotOwnedException()

        wallet = await self.wallet_repo.get_by_host_id(user.id, for_update=True)
        if wallet is None:
            raise WalletNotFoundException()

        wallet.default_payment_method_id = pm.id
        await self.wallet_repo.session.flush()
        await self.wallet_repo.session.commit()

        return PaymentMethodItem(
            id=pm.id,
            brand=pm.brand,
            last4=pm.last4,
            exp_month=pm.exp_month,
            exp_year=pm.exp_year,
            is_default=True,
        )

    async def list_payment_methods(self, user: User) -> PaymentMethodListResponse:
        """Return all saved Stripe cards for the host (without PAN/CVV)."""
        await self.entitlement_guard.require_feature(user.id, "allowAutoTopup")
        full_user = await self.user_repo.get_by_id(
            user.id, include_profile=True, include_wallet=True
        )
        if full_user is None or full_user.wallet is None:
            raise WalletNotFoundException()

        default_pm = full_user.wallet.default_payment_method_id
        customer_id = full_user.profile.stripe_customer_id if full_user.profile else None
        if not customer_id:
            return PaymentMethodListResponse(items=[], default_payment_method_id=default_pm)

        methods = await self.stripe_client.list_payment_methods(customer_id=customer_id)
        items = [
            PaymentMethodItem(
                id=pm.id,
                brand=pm.brand,
                last4=pm.last4,
                exp_month=pm.exp_month,
                exp_year=pm.exp_year,
                is_default=(pm.id == default_pm),
            )
            for pm in methods
        ]
        return PaymentMethodListResponse(items=items, default_payment_method_id=default_pm)

    async def delete_payment_method(self, user: User, payment_method_id: str) -> None:
        """Verify ownership, detach saved Stripe card, and disable Auto Top-up if default."""
        await self.entitlement_guard.require_feature(user.id, "allowAutoTopup")
        full_user = await self.user_repo.get_by_id(
            user.id, include_profile=True, include_wallet=True
        )
        customer_id = (
            full_user.profile.stripe_customer_id
            if full_user and full_user.profile
            else None
        )
        if not customer_id:
            raise PaymentMethodNotFoundException()

        pm = await self.stripe_client.retrieve_payment_method(payment_method_id)
        if pm.customer_id != customer_id:
            raise PaymentMethodNotOwnedException()

        await self.stripe_client.detach_payment_method(payment_method_id)

        wallet = await self.wallet_repo.get_by_host_id(user.id, for_update=True)
        if wallet is not None and wallet.default_payment_method_id == payment_method_id:
            wallet.default_payment_method_id = None
            wallet.auto_topup_enabled = False
            await self.wallet_repo.session.flush()
            await self.wallet_repo.session.commit()

    async def update_auto_topup(
        self,
        user: User,
        req: UpdateAutoTopupRequest,
    ) -> WalletDetailResponse:
        """Configure Auto Top-up threshold, credit pack, and optional default card (BUSINESS+)."""
        await self.entitlement_guard.require_feature(user.id, "allowAutoTopup")

        # Validate Stripe paymentMethodId ownership BEFORE acquiring wallet FOR UPDATE lock.
        verified_pm_id = (
            await self._verify_owned_payment_method(user.id, req.payment_method_id)
            if req.payment_method_id is not None
            else None
        )

        wallet = await self.wallet_repo.get_by_host_id(user.id, for_update=True)
        if wallet is None:
            raise WalletNotFoundException()

        if verified_pm_id is not None:
            wallet.default_payment_method_id = verified_pm_id

        if req.enabled:
            if not wallet.default_payment_method_id:
                raise AutoTopupPaymentMethodRequiredException()
            if req.threshold_credits is None:
                raise AutoTopupThresholdRequiredException()
            if not req.pack_code:
                raise AutoTopupPackCodeRequiredException()

        pack = (
            await self._require_active_credit_pack(req.pack_code)
            if req.pack_code is not None
            else None
        )
        # Disabling still saves any threshold/pack sent so re-enabling later keeps them.
        wallet.auto_topup_enabled = req.enabled
        if req.threshold_credits is not None:
            wallet.auto_topup_threshold_credits = req.threshold_credits.quantize(
                TWO_DP, rounding=ROUND_HALF_UP
            )
        if pack is not None:
            wallet.auto_topup_pack_id = pack.id
            wallet.auto_topup_pack = pack

        await self.wallet_repo.session.flush()
        await self.wallet_repo.session.commit()
        await self.wallet_repo.session.refresh(wallet)
        return build_wallet_detail_response(wallet)

    async def _verify_owned_payment_method(self, host_id: str, payment_method_id: str) -> str:
        """Return the Stripe payment method id after checking it belongs to this host."""
        full_user = await self.user_repo.get_by_id(
            host_id, include_profile=True, include_wallet=True
        )
        customer_id = (
            full_user.profile.stripe_customer_id if full_user and full_user.profile else None
        )
        if not customer_id:
            raise StripeCustomerProfileMissingException(
                "No Stripe customer profile found. Please save a card first."
            )
        pm = await self.stripe_client.retrieve_payment_method(payment_method_id)
        if pm.customer_id != customer_id:
            raise PaymentMethodNotOwnedException()
        return pm.id

    async def _require_active_credit_pack(self, pack_code: str) -> CreditPack:
        pack = await self.plan_repo.get_credit_pack_by_code(pack_code)
        if pack is None or not pack.is_active:
            raise CreditPackNotFoundException(f"Credit pack '{pack_code}' not found")
        return pack
