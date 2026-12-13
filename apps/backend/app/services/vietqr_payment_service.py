"""VietQR Dynamic Payment & SePay Webhook IPN Service (EP03-S3, FR-501.2 / FR-502.2)."""

from __future__ import annotations

import json
import logging
import secrets
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

import redis.asyncio as aioredis
from redis.exceptions import RedisError
from sqlalchemy.exc import IntegrityError

from app.core.config import get_settings
from app.core.exceptions import (
    CreditPackNotFoundException,
    FreePlanCheckoutNotAllowedException,
    PaymentTransactionNotFoundException,
    PlanDowngradeRequiresScheduleException,
    PlanNotFoundException,
    PromoCodeNotApplicableException,
    ServiceUnavailableException,
)
from app.integrations.stripe import BaseStripeClient, get_stripe_client
from app.integrations.vietqr import (
    SepayWebhookEvent,
    build_vietqr_payload,
    parse_sepay_webhook,
    render_vietqr_data_url,
    verify_sepay_webhook_auth,
)
from app.models.plan import CreditPack, Plan
from app.models.user import User
from app.models.wallet import PaymentTransaction, Wallet
from app.repositories.admin_repository import AdminRepository
from app.repositories.plan_repository import PlanRepository
from app.repositories.user_repository import UserRepository
from app.repositories.wallet_repository import WalletRepository
from app.schemas.requests.wallet import SubscriptionCheckoutRequest, WalletTopupRequest
from app.schemas.responses.wallet import (
    CheckoutSessionResponse,
    VietQRWebhookResponse,
    WalletTransactionStatusResponse,
)
from app.services.admin_pricing_service import PRICING_ACTIVE_REDIS_KEY
from app.services.entitlement_guard import EntitlementGuard
from app.services.notification_service import NotificationEvent, NotificationService
from app.services.payment_service import payment_email_context
from app.services.topup_pricing import active_topup_bonus_pct, compute_topup_bonus
from app.services.vietqr_subscription import (
    activate_vietqr_subscription,
    cancel_replaced_stripe_subscription,
    resolve_vietqr_plan,
)
from app.services.wallet_service import WalletService, extract_amount_usd
from app.utils.credits import TWO_DP, ZERO_CREDITS
from app.utils.time import ensure_utc

logger = logging.getLogger(__name__)

_TX_CODE_MAX_ATTEMPTS = 5
_FULFILLABLE_STATUSES = ("PENDING", "EXPIRED")
_LOCAL_MOCK_BANK_BIN = "970423"
_LOCAL_MOCK_BANK_NAME = "TPBank"
_LOCAL_MOCK_ACCOUNT_NUMBER = "0000000001"
_LOCAL_MOCK_ACCOUNT_NAME = "VOICEBRIDGE AI SANDBOX"


def _parse_expires_at(metadata: dict[str, Any] | None) -> datetime | None:
    raw = (metadata or {}).get("expiresAt")
    if not raw:
        return None
    try:
        return ensure_utc(datetime.fromisoformat(str(raw)))
    except ValueError:
        return None


def _transfer_id(event: SepayWebhookEvent) -> str | None:
    """Identity of one bank transfer: SePay's own id, else the bank reference."""
    return event.sepay_id or event.reference_code


def _is_settling_transfer(meta: dict[str, Any], event: SepayWebhookEvent) -> bool:
    """True when ``event`` is a redelivery of the transfer that settled the transaction."""
    transfer_id = _transfer_id(event)
    if transfer_id is None:
        # Nothing to tell a retry from a new transfer; never risk crediting twice.
        return True
    settled_by = meta.get("sepayId")
    if settled_by:
        return str(settled_by) == transfer_id
    # Rows settled before sepayId was stored only kept the bank reference.
    return meta.get("bankRefCode") in (event.reference_code, event.sepay_id)


def _reject_stripe_promo_code(promo_code: str | None) -> None:
    """STRIPE_DISCOUNT codes are bound to a Stripe Checkout session; VietQR has no discount."""
    if promo_code:
        raise PromoCodeNotApplicableException(
            "Stripe discount promo codes only apply to Stripe checkout"
        )


def _compute_vnd_amount(amount_usd: Decimal, exchange_rate: int) -> int:
    """Convert USD amount to integer VND rounded half-up to nearest dong."""
    return int((amount_usd * Decimal(exchange_rate)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


class VietQRPaymentService:
    """Generates dynamic VietQR checkout sessions and processes SePay IPN webhooks."""

    def __init__(
        self,
        *,
        wallet_repo: WalletRepository,
        plan_repo: PlanRepository,
        user_repo: UserRepository,
        admin_repo: AdminRepository,
        entitlement_guard: EntitlementGuard,
        wallet_service: WalletService,
        notification_service: NotificationService | None = None,
        redis_client: aioredis.Redis | None = None,
        stripe_client: BaseStripeClient | None = None,
    ) -> None:
        self.wallet_repo = wallet_repo
        self.plan_repo = plan_repo
        self.user_repo = user_repo
        self.admin_repo = admin_repo
        self.entitlement_guard = entitlement_guard
        self.wallet_service = wallet_service
        self.notification_service = notification_service
        self.redis = redis_client
        self._stripe_client = stripe_client

    @property
    def stripe_client(self) -> BaseStripeClient:
        return self._stripe_client or get_stripe_client()

    async def _resolve_usd_to_vnd_rate(self) -> int:
        settings = get_settings()
        if self.redis is not None:
            try:
                cached = await self.redis.get(PRICING_ACTIVE_REDIS_KEY)
                if cached:
                    data = json.loads(cached)
                    rate = int(data.get("usdToVndRate") or 0)
                    if rate > 0:
                        return rate
            except (RedisError, ValueError, TypeError):
                pass
        active = await self.admin_repo.get_active_pricing_config()
        if active is not None and active.usd_to_vnd_rate > 0:
            return int(active.usd_to_vnd_rate)
        return settings.vietqr.default_usd_to_vnd_rate

    def _resolve_bank_details(self) -> tuple[str, str, str, str]:
        settings = get_settings()
        cfg = settings.vietqr
        if settings.app.is_local:
            return (
                cfg.bank_bin.strip() or _LOCAL_MOCK_BANK_BIN,
                cfg.bank_name.strip() or _LOCAL_MOCK_BANK_NAME,
                cfg.account_number.strip() or _LOCAL_MOCK_ACCOUNT_NUMBER,
                cfg.account_name.strip() or _LOCAL_MOCK_ACCOUNT_NAME,
            )
        if not cfg.is_configured:
            raise ServiceUnavailableException("VietQR payment provider is not configured")
        return (
            cfg.bank_bin.strip(),
            cfg.bank_name.strip(),
            cfg.account_number.strip(),
            cfg.account_name.strip(),
        )

    async def _insert_with_unique_tx_code(
        self, build_tx: Callable[[str], PaymentTransaction]
    ) -> PaymentTransaction:
        """Insert a PENDING row under a fresh random ``TRxxxxxx`` code.

        The unique constraint on ``transaction_id`` is the real guard: a concurrent checkout
        that wins the same code makes our insert fail, and we retry with another code.
        """
        for _ in range(_TX_CODE_MAX_ATTEMPTS):
            candidate = f"TR{secrets.randbelow(1_000_000):06d}"
            if await self.wallet_repo.get_transaction_by_provider_id(candidate) is not None:
                continue
            tx = build_tx(candidate)
            try:
                await self.wallet_repo.create_transaction(tx)
                await self.wallet_repo.session.commit()
            except IntegrityError:
                await self.wallet_repo.session.rollback()
                continue
            return tx
        raise ServiceUnavailableException("Unable to allocate a unique VietQR transaction code")

    async def _build_and_save_vietqr_tx(
        self,
        *,
        host_id: str,
        tx_type: str,
        amount_usd: Decimal,
        credits_granted: Decimal,
        bonus_credits: Decimal,
        bucket: str,
        plan: Plan | None = None,
        pack: CreditPack | None = None,
        extra_metadata: dict[str, Any] | None = None,
    ) -> CheckoutSessionResponse:
        settings = get_settings()
        exchange_rate = await self._resolve_usd_to_vnd_rate()
        amount_vnd = _compute_vnd_amount(amount_usd, exchange_rate)
        bank_bin, bank_name, account_number, account_name = self._resolve_bank_details()
        expires_at = datetime.now(UTC) + timedelta(minutes=settings.vietqr.expiry_minutes)
        # Read ids now: a unique-violation rollback expires ORM instances, and lazy-loading
        # them again inside the retry would need sync IO.
        plan_id = plan.id if plan else None
        pack_id = pack.id if pack else None

        def build_tx(tx_code: str) -> PaymentTransaction:
            return PaymentTransaction(
                host_id=host_id,
                transaction_id=tx_code,
                type=tx_type,
                provider="VIETQR",
                amount=credits_granted,
                credits_granted=credits_granted,
                bonus_credits=bonus_credits,
                bucket=bucket,
                plan_id=plan_id,
                credit_pack_id=pack_id,
                status="PENDING",
                metadata_json={
                    "txCode": tx_code,
                    "amountUsd": f"{amount_usd:.2f}",
                    "amountVnd": amount_vnd,
                    "exchangeRate": exchange_rate,
                    "bankBin": bank_bin,
                    "bankName": bank_name,
                    "accountNumber": account_number,
                    "accountName": account_name,
                    "expiresAt": expires_at.isoformat(),
                    **(extra_metadata or {}),
                },
            )

        tx = await self._insert_with_unique_tx_code(build_tx)
        tx_code = tx.transaction_id
        qr_payload = build_vietqr_payload(
            bank_bin=bank_bin,
            account_number=account_number,
            amount_vnd=amount_vnd,
            tx_code=tx_code,
        )
        qr_data_url = await render_vietqr_data_url(qr_payload)

        return CheckoutSessionResponse(
            session_id=None,
            checkout_url=None,
            transaction_id=tx_code,
            provider="VIETQR",
            amount_usd=amount_usd,
            credits_granted=credits_granted,
            bonus_credits=bonus_credits,
            tx_code=tx_code,
            qr_code_data_url=qr_data_url,
            qr_payload=qr_payload,
            amount_vnd=amount_vnd,
            exchange_rate=exchange_rate,
            bank_name=bank_name,
            bank_bin=bank_bin,
            account_number=account_number,
            account_name=account_name,
            expires_at=expires_at,
        )

    async def create_subscription_checkout(
        self, user: User, payload: SubscriptionCheckoutRequest
    ) -> CheckoutSessionResponse:
        """Create a 15-minute dynamic VietQR checkout for a paid subscription plan."""
        _reject_stripe_promo_code(payload.promo_code)
        if payload.plan_code == "FREE":
            raise FreePlanCheckoutNotAllowedException()

        plan = await self.plan_repo.get_plan_by_code(payload.plan_code)
        if plan is None or not plan.is_active:
            raise PlanNotFoundException(f"Plan '{payload.plan_code}' not found")

        current_sub = await self.plan_repo.get_subscription_by_host_id(
            user.id, include_plan=True
        )
        if (
            current_sub is not None
            and current_sub.status == "ACTIVE"
            and current_sub.plan is not None
            and plan.sort_order < current_sub.plan.sort_order
        ):
            raise PlanDowngradeRequiresScheduleException()

        return await self._build_and_save_vietqr_tx(
            host_id=user.id,
            tx_type="SUBSCRIPTION",
            amount_usd=Decimal(plan.price_usd),
            credits_granted=Decimal(plan.monthly_credits),
            bonus_credits=ZERO_CREDITS,
            bucket="PLAN",
            plan=plan,
            extra_metadata={"planCode": plan.code},
        )

    async def create_topup_checkout(
        self, user: User, payload: WalletTopupRequest
    ) -> CheckoutSessionResponse:
        """Create a 15-minute dynamic VietQR checkout for a fixed Credit Pack."""
        _reject_stripe_promo_code(payload.promo_code)
        pack = await self.plan_repo.get_credit_pack_by_code(payload.pack_code)
        if pack is None or not pack.is_active:
            raise CreditPackNotFoundException(f"Credit pack '{payload.pack_code}' not found")

        sub = await self.plan_repo.get_subscription_by_host_id(user.id, include_plan=True)
        bonus_pct = active_topup_bonus_pct(sub)
        bonus_credits, total_credits = compute_topup_bonus(Decimal(pack.base_credits), bonus_pct)

        return await self._build_and_save_vietqr_tx(
            host_id=user.id,
            tx_type="TOP_UP",
            amount_usd=Decimal(pack.price_usd),
            credits_granted=total_credits,
            bonus_credits=bonus_credits,
            bucket="TOPUP",
            pack=pack,
            extra_metadata={"packCode": pack.code, "bonusPct": bonus_pct},
        )

    async def get_transaction_status(
        self, host_id: str, transaction_id: str
    ) -> WalletTransactionStatusResponse:
        """Return transaction status for the authenticated host, lazily expiring overdue QR."""
        raw_id = transaction_id.strip()
        lookup_id = raw_id.upper() if raw_id.upper().startswith("TR") else raw_id
        tx = await self.wallet_repo.get_transaction_by_provider_id(lookup_id)
        if tx is None or tx.host_id != host_id:
            raise PaymentTransactionNotFoundException()

        expires_at = _parse_expires_at(tx.metadata_json)
        now = datetime.now(UTC)
        if tx.provider == "VIETQR" and tx.status == "PENDING" and expires_at and expires_at <= now:
            locked = await self.wallet_repo.get_transaction_by_provider_id(
                lookup_id, for_update=True
            )
            if locked is not None and locked.status == "PENDING":
                locked.status = "EXPIRED"
                await self.wallet_repo.session.commit()
                tx = locked

        raw_vnd = (tx.metadata_json or {}).get("amountVnd")
        amount_vnd = int(raw_vnd) if raw_vnd is not None else None
        return WalletTransactionStatusResponse(
            transaction_id=tx.transaction_id,
            provider=tx.provider,
            type=tx.type,
            status=tx.status,
            amount_usd=extract_amount_usd(tx),
            amount_vnd=amount_vnd,
            credits_granted=Decimal(tx.credits_granted),
            bonus_credits=Decimal(tx.bonus_credits),
            expires_at=expires_at,
            completed_at=tx.completed_at,
        )

    async def handle_sepay_webhook(
        self,
        raw_body: bytes,
        *,
        authorization: str | None,
        signature: str | None,
    ) -> VietQRWebhookResponse:
        """Verify SePay IPN, match TRxxxxxx, and fulfill credits/plan atomically & idempotently.

        Only PENDING and EXPIRED rows can change. Any other status (SUCCEEDED, REFUNDED, ...)
        is settled: a retry of the transfer that settled it is a no-op, while a different
        transfer on the same code is recorded for an admin refund, never credited again.
        """
        settings = get_settings()
        verify_sepay_webhook_auth(
            raw_body=raw_body,
            authorization=authorization,
            signature=signature,
            api_key=settings.vietqr.webhook_api_key,
            webhook_secret=settings.vietqr.webhook_secret,
            env=settings.env,
        )
        event = parse_sepay_webhook(raw_body)
        if event.transfer_type != "in" or not event.tx_code:
            return VietQRWebhookResponse(status="ignored", tx_code=event.tx_code)

        tx = await self.wallet_repo.get_transaction_by_provider_id(
            event.tx_code, for_update=True
        )
        if tx is None or tx.provider != "VIETQR":
            logger.warning(
                "SePay transfer references unknown VietQR code %s (transfer=%s, amount=%s)",
                event.tx_code,
                _transfer_id(event),
                event.transfer_amount,
            )
            return VietQRWebhookResponse(status="unmatched", tx_code=event.tx_code)

        now = datetime.now(UTC)
        if tx.status not in _FULFILLABLE_STATUSES:
            return await self._handle_transfer_on_settled_tx(tx, event, now)

        rejection = await self._validate_tx_for_fulfillment(tx, event, now)
        if rejection is not None:
            await self.wallet_repo.session.commit()
            logger.warning(
                "VietQR transfer needs manual review: %s (tx=%s, transfer=%s, amount=%s)",
                rejection,
                tx.transaction_id,
                _transfer_id(event),
                event.transfer_amount,
            )
            return VietQRWebhookResponse(status=rejection, tx_code=event.tx_code)

        return await self._fulfill_vietqr_transaction(tx, event, now)

    async def _handle_transfer_on_settled_tx(
        self, tx: PaymentTransaction, event: SepayWebhookEvent, now: datetime
    ) -> VietQRWebhookResponse:
        meta = dict(tx.metadata_json or {})
        if _is_settling_transfer(meta, event):
            return VietQRWebhookResponse(status="already_processed", tx_code=tx.transaction_id)

        transfer_id = _transfer_id(event)
        duplicates: list[dict[str, Any]] = list(meta.get("duplicatePayments") or [])
        if all(item.get("transferId") != transfer_id for item in duplicates):
            duplicates.append(
                {
                    "transferId": transfer_id,
                    "bankRefCode": event.reference_code,
                    "amountVnd": event.transfer_amount,
                    "receivedAt": now.isoformat(),
                }
            )
            meta["duplicatePayments"] = duplicates
            tx.metadata_json = meta
            await self.wallet_repo.session.commit()
            logger.error(
                "Second transfer on settled VietQR code needs refund (tx=%s, status=%s, "
                "transfer=%s, amount=%s)",
                tx.transaction_id,
                tx.status,
                transfer_id,
                event.transfer_amount,
            )
        return VietQRWebhookResponse(
            status="duplicate_manual_review", tx_code=tx.transaction_id
        )

    async def _validate_tx_for_fulfillment(
        self, tx: PaymentTransaction, event: SepayWebhookEvent, now: datetime
    ) -> str | None:
        cfg = get_settings().vietqr
        meta = dict(tx.metadata_json or {})
        bank_ref = event.reference_code or event.sepay_id
        expires_at = _parse_expires_at(meta)
        grace = timedelta(minutes=cfg.late_payment_grace_minutes)
        if expires_at is None or now > expires_at + grace:
            tx.status = "EXPIRED"
            meta["lateBankRef"] = bank_ref
            meta["lateTransferAmount"] = event.transfer_amount
            tx.metadata_json = meta
            return "expired_manual_review"

        # Fail closed when the expected amount is unknown; overpaying is accepted (the extra
        # is recorded for a partial refund), underpaying by the tolerance or more is not.
        expected_vnd = int(meta.get("amountVnd") or 0)
        if expected_vnd <= 0 or expected_vnd - event.transfer_amount >= cfg.amount_tolerance_vnd:
            meta["amountMismatch"] = {
                "expectedVnd": expected_vnd,
                "receivedVnd": event.transfer_amount,
                "bankRefCode": bank_ref,
            }
            tx.metadata_json = meta
            return "amount_mismatch"

        host = await self.user_repo.get_by_id(tx.host_id)
        if host is None or host.status == "DELETED":
            meta["refundRequired"] = "HOST_DELETED"
            meta["bankRefCode"] = bank_ref
            tx.metadata_json = meta
            return "host_deleted_refund_required"

        return None

    async def _fulfill_vietqr_transaction(
        self, tx: PaymentTransaction, event: SepayWebhookEvent, now: datetime
    ) -> VietQRWebhookResponse:
        meta = dict(tx.metadata_json or {})
        meta["bankRefCode"] = event.reference_code or event.sepay_id or event.tx_code
        meta["sepayId"] = _transfer_id(event)
        meta["sepayGateway"] = event.gateway
        meta["receivedAmountVnd"] = event.transfer_amount
        overpaid_vnd = event.transfer_amount - int(meta.get("amountVnd") or 0)
        if overpaid_vnd >= get_settings().vietqr.amount_tolerance_vnd:
            meta["overpaidVnd"] = overpaid_vnd
            logger.warning(
                "VietQR transfer overpaid by %s VND (tx=%s)", overpaid_vnd, tx.transaction_id
            )
        tx.metadata_json = meta

        is_sub = tx.type == "SUBSCRIPTION"
        period_end: datetime | None = None
        plan: Plan | None = None
        replaced_stripe_sub_id: str | None = None

        if is_sub:
            plan = await resolve_vietqr_plan(self.plan_repo, tx)
            activation = await activate_vietqr_subscription(
                plan_repo=self.plan_repo,
                wallet_repo=self.wallet_repo,
                tx=tx,
                plan=plan,
                now=now,
                grant_description=f"VietQR monthly plan credits ({plan.code})",
            )
            wallet = activation.wallet
            period_end = activation.period_end
            replaced_stripe_sub_id = activation.replaced_stripe_sub_id
            redis_deltas: dict[str, Decimal] = (
                {"plan": activation.plan_redis_delta}
                if activation.plan_redis_delta != ZERO_CREDITS
                else {}
            )
        else:
            granted = Decimal(tx.credits_granted or 0).quantize(TWO_DP, rounding=ROUND_HALF_UP)
            pack_code = str(meta.get("packCode") or "PACK")
            wallet = await self.wallet_service.grant_bucket_credits(
                host_id=tx.host_id,
                bucket="TOPUP",
                amount=granted,
                event_type="GRANT_TOPUP",
                reference_id=tx.transaction_id,
                description=f"VietQR top-up {pack_code} ({tx.transaction_id})",
            )
            redis_deltas = {"topup": granted} if granted > ZERO_CREDITS else {}

        tx.status = "SUCCEEDED"
        tx.completed_at = now
        await self.wallet_repo.session.commit()

        if redis_deltas:
            await self.wallet_service.apply_bucket_deltas_to_redis(wallet, **redis_deltas)
        if is_sub:
            await self.entitlement_guard.invalidate(tx.host_id)
        if replaced_stripe_sub_id:
            await cancel_replaced_stripe_subscription(
                tx=tx, session=self.wallet_repo.session, stripe_client=self.stripe_client
            )

        await self._send_payment_email(
            tx=tx, wallet=wallet, plan=plan, period_end=period_end
        )
        return VietQRWebhookResponse(status="processed", tx_code=tx.transaction_id)

    async def _send_payment_email(
        self,
        *,
        tx: PaymentTransaction,
        wallet: Wallet,
        plan: Plan | None,
        period_end: datetime | None,
    ) -> None:
        if self.notification_service is None:
            return
        try:
            user = await self.user_repo.get_by_id(tx.host_id)
            if user is None or user.status == "DELETED":
                return
            is_sub = tx.type == "SUBSCRIPTION"
            pack_code = str((tx.metadata_json or {}).get("packCode") or "PACK")
            item_name = f"{plan.name} plan" if is_sub and plan else f"Credit pack {pack_code}"
            await self.notification_service.send(
                event=NotificationEvent.PAYMENT_SUCCEEDED,
                to_email=user.email,
                context=payment_email_context(
                    tx,
                    purchase_type="PLAN" if is_sub else "TOPUP",
                    item_name=item_name,
                    plan_name=plan.name if plan else None,
                    credits_granted=Decimal(tx.credits_granted),
                    balance_after=wallet.total_credits,
                    period_end=period_end,
                ),
                dedup_key=f"vietqr_tx:{tx.transaction_id}",
            )
        except Exception:
            logger.warning(
                "Failed sending VietQR PAYMENT_SUCCEEDED email for %s",
                tx.transaction_id,
                exc_info=True,
            )
