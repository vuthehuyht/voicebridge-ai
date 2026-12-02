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
from typing import Any
from urllib.parse import urlparse

import redis.asyncio as aioredis
from sqlalchemy.exc import IntegrityError

from app.core.config import get_settings
from app.core.exceptions import (
    AlreadySubscribedToPlanException,
    AutoTopupPackCodeRequiredException,
    AutoTopupPaymentMethodRequiredException,
    AutoTopupThresholdRequiredException,
    CreditPackNotFoundException,
    FreePlanCheckoutNotAllowedException,
    InvalidRedirectUrlException,
    InvalidWebhookPayloadException,
    MalformedWebhookEventException,
    PaymentMethodNotFoundException,
    PaymentMethodNotOwnedException,
    PlanNotFoundException,
    RedirectUrlOriginNotAllowedException,
    StripeCustomerProfileMissingException,
    UserProfileNotFoundException,
    WalletNotFoundException,
    WebhookSigningSecretNotConfiguredException,
)
from app.integrations.stripe import (
    BaseStripeClient,
    MockStripeClient,
    get_stripe_client,
    verify_stripe_webhook_signature,
)
from app.models.plan import CreditLedger, Subscription
from app.models.user import User
from app.models.wallet import PaymentTransaction
from app.repositories.plan_repository import PlanRepository
from app.repositories.user_repository import UserRepository
from app.repositories.wallet_repository import ZERO_CREDITS, WalletRepository
from app.schemas.requests.wallet import (
    SubscriptionCheckoutRequest,
    UpdateAutoTopupRequest,
    WalletTopupRequest,
)
from app.schemas.responses.wallet import (
    CheckoutSessionResponse,
    PaymentMethodItem,
    PaymentMethodListResponse,
    SetupIntentResponse,
    StripeWebhookResponse,
    WalletDetailResponse,
)
from app.services.entitlement_guard import EntitlementGuard
from app.services.notification_service import NotificationEvent, NotificationService
from app.services.wallet_service import (
    WalletService,
    build_wallet_detail_response,
    extract_amount_usd,
)
from app.utils.billing_display import format_credits, format_datetime_vn, format_usd

logger = logging.getLogger(__name__)

HUNDRED = Decimal("100")
TWO_DP = Decimal("0.01")
SUBSCRIPTION_CYCLE_DAYS = 30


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

        customer_id = await self._ensure_stripe_customer(user.id)
        settings = get_settings()
        base_url = settings.stripe.frontend_base_url.rstrip("/")
        success_url = _validate_redirect_url(
            req.success_url, f"{base_url}/dashboard/billing?checkout=success&type=plan"
        )
        cancel_url = _validate_redirect_url(
            req.cancel_url, f"{base_url}/dashboard/billing?checkout=cancel&type=plan"
        )

        tx_ref = f"sub_chk_{uuid.uuid4().hex[:16]}"
        metadata = {
            "item_type": "plan",
            "host_id": user.id,
            "plan_code": plan.code,
            "transaction_id": tx_ref,
        }

        session = await self.stripe_client.create_checkout_session(
            customer_id=customer_id,
            mode="subscription",
            price_id=plan.stripe_price_id,
            unit_amount_cents=int((plan.price_usd * HUNDRED).quantize(Decimal("1"))),
            product_name=f"VoiceBridge {plan.name} Monthly",
            success_url=success_url,
            cancel_url=cancel_url,
            metadata=metadata,
            client_reference_id=tx_ref,
            idempotency_key=tx_ref,
        )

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
                "amountUsd": f"{plan.price_usd:.2f}",
                "planCode": plan.code,
                "stripeSessionId": session.id,
                "stripeCustomerId": customer_id,
            },
        )
        await self.wallet_repo.create_transaction(tx)
        await self.wallet_repo.session.commit()

        return CheckoutSessionResponse(
            session_id=session.id,
            checkout_url=session.url,
            transaction_id=tx_ref,
            provider="STRIPE",
            amount_usd=plan.price_usd,
            credits_granted=plan.monthly_credits,
            bonus_credits=ZERO_CREDITS,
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
        bonus_pct = 0
        if (
            subscription is not None
            and subscription.plan is not None
            and subscription.status in ("ACTIVE", "PAST_DUE")
        ):
            bonus_pct = subscription.plan.topup_bonus_pct

        bonus_credits = ((pack.base_credits * Decimal(bonus_pct)) / HUNDRED).quantize(
            TWO_DP, rounding=ROUND_HALF_UP
        )
        total_credits = (pack.base_credits + bonus_credits).quantize(
            TWO_DP, rounding=ROUND_HALF_UP
        )

        customer_id = await self._ensure_stripe_customer(user.id)
        settings = get_settings()
        base_url = settings.stripe.frontend_base_url.rstrip("/")
        success_url = _validate_redirect_url(
            req.success_url, f"{base_url}/dashboard/billing?checkout=success&type=pack"
        )
        cancel_url = _validate_redirect_url(
            req.cancel_url, f"{base_url}/dashboard/billing?checkout=cancel&type=pack"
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

        session = await self.stripe_client.create_checkout_session(
            customer_id=customer_id,
            mode="payment",
            price_id=pack.stripe_price_id,
            unit_amount_cents=int((pack.price_usd * HUNDRED).quantize(Decimal("1"))),
            product_name=f"VoiceBridge {pack.name} ({total_credits:.0f} Credits)",
            success_url=success_url,
            cancel_url=cancel_url,
            metadata=metadata,
            client_reference_id=tx_ref,
            idempotency_key=tx_ref,
        )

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
                "amountUsd": f"{pack.price_usd:.2f}",
                "packCode": pack.code,
                "bonusPct": bonus_pct,
                "stripeSessionId": session.id,
                "stripeCustomerId": customer_id,
            },
        )
        await self.wallet_repo.create_transaction(tx)
        await self.wallet_repo.session.commit()

        return CheckoutSessionResponse(
            session_id=session.id,
            checkout_url=session.url,
            transaction_id=tx_ref,
            provider="STRIPE",
            amount_usd=pack.price_usd,
            credits_granted=total_credits,
            bonus_credits=bonus_credits,
        )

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
        elif event_type == "invoice.paid":
            processed = await self._handle_invoice_paid(data_obj)
        elif event_type == "invoice.payment_failed":
            processed = await self._handle_invoice_payment_failed(data_obj)
        elif event_type == "customer.subscription.deleted":
            processed = await self._handle_subscription_deleted(data_obj)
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

        tx = await self.wallet_repo.get_transaction_by_provider_id(tx_ref, for_update=True)
        if tx is None:
            logger.warning("Stripe webhook referenced unknown transaction_id=%s", tx_ref)
            return False
        if tx.status == "SUCCEEDED":
            return False

        now = datetime.now(UTC)
        item_type = str(metadata.get("item_type") or "")
        host_id = tx.host_id

        if item_type == "pack" or tx.type == "TOP_UP":
            wallet = await self.wallet_repo.credit_bucket_atomic(
                host_id=host_id,
                bucket="TOPUP",
                amount=Decimal(tx.credits_granted),
            )
            tx.status = "SUCCEEDED"
            tx.completed_at = now
            await self.plan_repo.record_credit_ledger(
                CreditLedger(
                    host_id=host_id,
                    event_type="GRANT_TOPUP",
                    reference_id=tx.transaction_id,
                    description=f"Stripe Top-up ({metadata.get('pack_code', 'PACK')})",
                    credits_delta=Decimal(tx.credits_granted),
                    bucket_breakdown={
                        "promo": "0.00",
                        "plan": "0.00",
                        "topup": f"{tx.credits_granted:.2f}",
                    },
                    balance_after=wallet.total_credits,
                )
            )
            await self.wallet_repo.session.commit()
            await self.wallet_service.credit_redis_wallet_delta_if_active(
                host_id, "TOPUP", Decimal(tx.credits_granted)
            )
            pack_code = str(metadata.get("pack_code") or tx.metadata_json.get("packCode") or "")
            pack = await self.plan_repo.get_credit_pack_by_code(pack_code) if pack_code else None
            await self._notify_host(
                host_id=host_id,
                event=NotificationEvent.PAYMENT_SUCCEEDED,
                dedup_key=f"stripe_tx:{tx.transaction_id}",
                context=payment_email_context(
                    tx,
                    purchase_type="TOPUP",
                    item_name=(
                        f"Gói credit {pack.name} ({pack.code})"
                        if pack is not None
                        else f"Gói credit {pack_code or 'PACK'}"
                    ),
                    balance_after=wallet.total_credits,
                ),
            )
            return True

        if item_type == "plan" or tx.type == "SUBSCRIPTION":
            plan_code = str(metadata.get("plan_code") or tx.metadata_json.get("planCode") or "")
            plan = (
                await self.plan_repo.get_plan_by_id(tx.plan_id)
                if tx.plan_id is not None
                else await self.plan_repo.get_plan_by_code(plan_code)
            )
            if plan is None:
                logger.error("Plan missing for Stripe checkout tx=%s", tx_ref)
                return False

            period_end = now + timedelta(days=SUBSCRIPTION_CYCLE_DAYS)
            external_sub_id = session_obj.get("subscription")
            replaced_sub_id = await self._activate_or_renew_subscription(
                host_id=host_id,
                plan_id=plan.id,
                plan_code=plan.code,
                monthly_credits=Decimal(plan.monthly_credits),
                external_sub_id=str(external_sub_id) if external_sub_id else None,
                now=now,
                period_end=period_end,
                reference_id=tx.transaction_id,
            )
            tx.status = "SUCCEEDED"
            tx.completed_at = now
            await self.wallet_repo.session.commit()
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
            wallet = await self.wallet_service.get_wallet(host_id)
            await self.wallet_service.sync_wallet_to_redis_if_active(host_id, wallet)
            await self._notify_host(
                host_id=host_id,
                event=NotificationEvent.PAYMENT_SUCCEEDED,
                dedup_key=f"stripe_sub:{tx.transaction_id}",
                context=payment_email_context(
                    tx,
                    purchase_type="PLAN",
                    item_name=f"Gói {plan.name}",
                    plan_name=plan.name,
                    credits_granted=Decimal(plan.monthly_credits),
                    balance_after=wallet.total_credits,
                    period_end=period_end,
                ),
            )
            return True

        return False

    async def _handle_invoice_paid(self, invoice_obj: dict[str, Any]) -> bool:
        """Process recurring Stripe subscription renewals (billing_reason=subscription_cycle)."""
        billing_reason = str(invoice_obj.get("billing_reason") or "")
        # Initial checkout invoices are already processed by checkout.session.completed.
        if billing_reason == "subscription_create":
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

        tx_ref = f"stripe_inv_{invoice_id}"
        existing = await self.wallet_repo.get_transaction_by_provider_id(tx_ref)
        if existing is not None:
            return False

        now = datetime.now(UTC)
        period_end = now + timedelta(days=SUBSCRIPTION_CYCLE_DAYS)
        plan = subscription.plan

        try:
            await self._activate_or_renew_subscription(
                host_id=subscription.host_id,
                plan_id=plan.id,
                plan_code=plan.code,
                monthly_credits=Decimal(plan.monthly_credits),
                external_sub_id=external_sub_id,
                now=now,
                period_end=period_end,
                reference_id=tx_ref,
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
        wallet = await self.wallet_service.get_wallet(subscription.host_id)
        await self.wallet_service.sync_wallet_to_redis_if_active(subscription.host_id, wallet)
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
                    bucket_breakdown={
                        "promo": "0.00",
                        "plan": f"-{expired_plan_credits:.2f}",
                        "topup": "0.00",
                    },
                    balance_after=wallet.total_credits,
                )
            )

        await self.wallet_repo.session.commit()
        await self.entitlement_guard.invalidate(subscription.host_id)
        if wallet is not None:
            await self.wallet_service.sync_wallet_to_redis_if_active(subscription.host_id, wallet)
        return True

    async def _activate_or_renew_subscription(
        self,
        *,
        host_id: str,
        plan_id: uuid.UUID,
        plan_code: str,
        monthly_credits: Decimal,
        external_sub_id: str | None,
        now: datetime,
        period_end: datetime,
        reference_id: str,
    ) -> str | None:
        """Activate or renew host subscription; returns superseded Stripe sub ID if replaced."""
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
                current_period_start=now,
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
            subscription.current_period_start = now
            subscription.current_period_end = period_end
            subscription.past_due_since = None
            subscription.cancel_at_period_end = False
            subscription.scheduled_plan_id = None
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
                    bucket_breakdown={
                        "promo": "0.00",
                        "plan": f"-{old_plan_credits:.2f}",
                        "topup": "0.00",
                    },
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
                bucket_breakdown={
                    "promo": "0.00",
                    "plan": f"{wallet.plan_credits:.2f}",
                    "topup": "0.00",
                },
                balance_after=wallet.total_credits,
            )
        )
        return replaced_sub_id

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
            if user is not None:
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
        verified_pm_id: str | None = None
        if req.payment_method_id is not None:
            full_user = await self.user_repo.get_by_id(
                user.id, include_profile=True, include_wallet=True
            )
            customer_id = (
                full_user.profile.stripe_customer_id
                if full_user and full_user.profile
                else None
            )
            if not customer_id:
                raise StripeCustomerProfileMissingException(
                    "No Stripe customer profile found. Please save a card first."
                )
            pm = await self.stripe_client.retrieve_payment_method(req.payment_method_id)
            if pm.customer_id != customer_id:
                raise PaymentMethodNotOwnedException()
            verified_pm_id = pm.id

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

            pack = await self.plan_repo.get_credit_pack_by_code(req.pack_code)
            if pack is None or not pack.is_active:
                raise CreditPackNotFoundException(f"Credit pack '{req.pack_code}' not found")

            wallet.auto_topup_enabled = True
            wallet.auto_topup_threshold_credits = req.threshold_credits.quantize(
                TWO_DP, rounding=ROUND_HALF_UP
            )
            wallet.auto_topup_pack_id = pack.id
            wallet.auto_topup_pack = pack
        else:
            wallet.auto_topup_enabled = False
            if req.threshold_credits is not None:
                wallet.auto_topup_threshold_credits = req.threshold_credits.quantize(
                    TWO_DP, rounding=ROUND_HALF_UP
                )
            if req.pack_code is not None:
                pack = await self.plan_repo.get_credit_pack_by_code(req.pack_code)
                if pack is None or not pack.is_active:
                    raise CreditPackNotFoundException(f"Credit pack '{req.pack_code}' not found")
                wallet.auto_topup_pack_id = pack.id
                wallet.auto_topup_pack = pack

        await self.wallet_repo.session.flush()
        await self.wallet_repo.session.commit()
        await self.wallet_repo.session.refresh(wallet)
        return build_wallet_detail_response(wallet)
