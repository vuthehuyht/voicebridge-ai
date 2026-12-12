"""VietQR Dynamic Payment & SePay Webhook IPN Service (EP03-S3, FR-501.2 / FR-502.2)."""

from __future__ import annotations

import json
import logging
import secrets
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
    ServiceUnavailableException,
    WalletNotFoundException,
)
from app.integrations.stripe import BaseStripeClient, get_stripe_client
from app.integrations.vietqr import (
    SepayWebhookEvent,
    build_vietqr_payload,
    parse_sepay_webhook,
    render_vietqr_data_url,
    verify_sepay_webhook_auth,
)
from app.models.plan import CreditLedger, CreditPack, Plan, Subscription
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
from app.services.payment_service import SUBSCRIPTION_CYCLE_DAYS, payment_email_context
from app.services.topup_pricing import active_topup_bonus_pct, compute_topup_bonus
from app.services.wallet_service import WalletService, extract_amount_usd
from app.utils.credits import TWO_DP, ZERO_CREDITS, ledger_bucket_breakdown
from app.utils.time import ensure_utc

logger = logging.getLogger(__name__)

_TX_CODE_MAX_ATTEMPTS = 5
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
        if not settings.app.is_local and (not cfg.is_configured or not cfg.account_name.strip()):
            raise ServiceUnavailableException("VietQR payment provider is not configured")
        bank_bin = cfg.bank_bin.strip() or "970423"
        bank_name = cfg.bank_name.strip() or "TPBank"
        account_number = cfg.account_number.strip() or _LOCAL_MOCK_ACCOUNT_NUMBER
        account_name = cfg.account_name.strip() or _LOCAL_MOCK_ACCOUNT_NAME
        return bank_bin, bank_name, account_number, account_name

    async def _generate_unique_tx_code(self) -> str:
        for _ in range(_TX_CODE_MAX_ATTEMPTS):
            candidate = f"TR{secrets.randbelow(1_000_000):06d}"
            existing = await self.wallet_repo.get_transaction_by_provider_id(candidate)
            if existing is None:
                return candidate
        raise RuntimeError("Unable to allocate unique VietQR transaction code")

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

        tx_code = await self._generate_unique_tx_code()
        qr_payload = build_vietqr_payload(
            bank_bin=bank_bin,
            account_number=account_number,
            amount_vnd=amount_vnd,
            tx_code=tx_code,
        )
        qr_data_url = await render_vietqr_data_url(qr_payload)

        metadata: dict[str, Any] = {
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
        }

        tx = PaymentTransaction(
            host_id=host_id,
            transaction_id=tx_code,
            type=tx_type,
            provider="VIETQR",
            amount=credits_granted,
            credits_granted=credits_granted,
            bonus_credits=bonus_credits,
            bucket=bucket,
            plan_id=plan.id if plan else None,
            credit_pack_id=pack.id if pack else None,
            status="PENDING",
            metadata_json=metadata,
        )
        try:
            await self.wallet_repo.create_transaction(tx)
            await self.wallet_repo.session.commit()
        except IntegrityError:
            await self.wallet_repo.session.rollback()
            raise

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
        """Verify SePay IPN, match TRxxxxxx, and fulfill credits/plan atomically & idempotently."""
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
            return VietQRWebhookResponse(status="unmatched", tx_code=event.tx_code)
        if tx.status == "SUCCEEDED":
            return VietQRWebhookResponse(status="already_processed", tx_code=event.tx_code)

        now = datetime.now(UTC)
        rejection = await self._validate_tx_for_fulfillment(tx, event, now)
        if rejection is not None:
            await self.wallet_repo.session.commit()
            return VietQRWebhookResponse(status=rejection, tx_code=event.tx_code)

        return await self._fulfill_vietqr_transaction(tx, event, now)

    async def _validate_tx_for_fulfillment(
        self, tx: PaymentTransaction, event: SepayWebhookEvent, now: datetime
    ) -> str | None:
        meta = dict(tx.metadata_json or {})
        expires_at = _parse_expires_at(meta)
        if tx.status == "EXPIRED" or (expires_at is not None and expires_at < now):
            tx.status = "EXPIRED"
            meta["lateBankRef"] = event.reference_code or event.sepay_id
            meta["lateTransferAmount"] = event.transfer_amount
            tx.metadata_json = meta
            return "expired_manual_review"

        expected_vnd = int(meta.get("amountVnd") or 0)
        tolerance = get_settings().vietqr.amount_tolerance_vnd
        if expected_vnd > 0 and abs(event.transfer_amount - expected_vnd) >= tolerance:
            meta["amountMismatch"] = {
                "expectedVnd": expected_vnd,
                "receivedVnd": event.transfer_amount,
                "bankRefCode": event.reference_code or event.sepay_id,
            }
            tx.metadata_json = meta
            return "amount_mismatch"

        host = await self.user_repo.get_by_id(tx.host_id)
        if host is None or host.status == "DELETED":
            meta["refundRequired"] = "HOST_DELETED"
            meta["bankRefCode"] = event.reference_code or event.sepay_id
            tx.metadata_json = meta
            return "host_deleted_refund_required"

        return None

    async def _fulfill_vietqr_transaction(
        self, tx: PaymentTransaction, event: SepayWebhookEvent, now: datetime
    ) -> VietQRWebhookResponse:
        meta = dict(tx.metadata_json or {})
        meta["bankRefCode"] = event.reference_code or event.sepay_id or event.tx_code
        meta["sepayGateway"] = event.gateway
        meta["receivedAmountVnd"] = event.transfer_amount

        replaced_stripe_sub_id: str | None = None
        is_sub = tx.type == "SUBSCRIPTION"
        period_end: datetime | None = None
        plan: Plan | None = None

        if is_sub:
            plan = await self._resolve_plan(tx)
            wallet, plan_delta, replaced_stripe_sub_id, period_end = (
                await self._activate_vietqr_subscription(tx=tx, plan=plan, now=now)
            )
            redis_deltas: dict[str, Decimal] = (
                {"plan": plan_delta} if plan_delta != ZERO_CREDITS else {}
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
        tx.metadata_json = meta
        await self.wallet_repo.session.commit()

        if redis_deltas:
            await self.wallet_service.apply_bucket_deltas_to_redis(wallet, **redis_deltas)
        if is_sub:
            await self.entitlement_guard.invalidate(tx.host_id)
        if replaced_stripe_sub_id:
            await self._best_effort_cancel_stripe_sub(replaced_stripe_sub_id)

        await self._send_payment_email(
            tx=tx, wallet=wallet, plan=plan, period_end=period_end
        )
        return VietQRWebhookResponse(status="processed", tx_code=tx.transaction_id)

    async def _resolve_plan(self, tx: PaymentTransaction) -> Plan:
        if tx.plan_id is not None:
            plan = await self.plan_repo.get_plan_by_id(tx.plan_id)
            if plan is not None:
                return plan
        plan_code = str((tx.metadata_json or {}).get("planCode") or "").strip().upper()
        if plan_code:
            plan = await self.plan_repo.get_plan_by_code(plan_code)
            if plan is not None:
                return plan
        raise PlanNotFoundException("Subscription plan on VietQR transaction not found")

    async def _activate_vietqr_subscription(
        self, *, tx: PaymentTransaction, plan: Plan, now: datetime
    ) -> tuple[Wallet, Decimal, str | None, datetime]:
        sub = await self.plan_repo.get_subscription_by_host_id(
            tx.host_id, include_plan=False, for_update=True
        )
        replaced_stripe_sub_id: str | None = None
        is_early_same_plan_renewal = (
            sub is not None
            and sub.plan_id == plan.id
            and sub.status == "ACTIVE"
            and sub.current_period_end is not None
            and ensure_utc(sub.current_period_end) > now
        )
        cycle_start = (
            ensure_utc(sub.current_period_end)
            if is_early_same_plan_renewal and sub is not None and sub.current_period_end is not None
            else now
        )
        period_end = cycle_start + timedelta(days=SUBSCRIPTION_CYCLE_DAYS)

        if sub is None:
            await self.plan_repo.create_subscription(
                Subscription(
                    host_id=tx.host_id,
                    plan_id=plan.id,
                    status="ACTIVE",
                    payment_provider="VIETQR",
                    current_period_start=now,
                    current_period_end=period_end,
                )
            )
        else:
            if sub.payment_provider == "STRIPE" and sub.external_subscription_id:
                replaced_stripe_sub_id = sub.external_subscription_id
            sub.plan_id = plan.id
            sub.status = "ACTIVE"
            sub.payment_provider = "VIETQR"
            sub.external_subscription_id = None
            sub.current_period_start = now
            sub.current_period_end = period_end
            sub.past_due_since = None
            sub.cancel_at_period_end = False
            sub.scheduled_plan_id = None
            await self.plan_repo.session.flush()

        wallet = await self.wallet_repo.get_by_host_id(tx.host_id, for_update=True)
        if wallet is None:
            raise WalletNotFoundException()

        grant_amount = Decimal(plan.monthly_credits).quantize(TWO_DP, rounding=ROUND_HALF_UP)
        old_plan_credits = Decimal(wallet.plan_credits or 0).quantize(
            TWO_DP, rounding=ROUND_HALF_UP
        )
        if is_early_same_plan_renewal:
            wallet.plan_credits = old_plan_credits + grant_amount
            plan_delta = grant_amount
        else:
            if old_plan_credits > ZERO_CREDITS:
                wallet.plan_credits = ZERO_CREDITS
                await self.plan_repo.record_credit_ledger(
                    CreditLedger(
                        host_id=tx.host_id,
                        event_type="CREDIT_EXPIRED",
                        reference_id=f"{tx.transaction_id}_reset",
                        description=f"Previous cycle plan credits reset before VietQR {plan.code}",
                        credits_delta=-old_plan_credits,
                        bucket_breakdown=ledger_bucket_breakdown(plan=-old_plan_credits),
                        balance_after=wallet.total_credits,
                    )
                )
            wallet.plan_credits = grant_amount
            plan_delta = grant_amount - old_plan_credits

        wallet.plan_credits_expires_at = period_end
        await self.wallet_repo.session.flush()
        await self.wallet_repo.session.refresh(wallet)

        await self.plan_repo.record_credit_ledger(
            CreditLedger(
                host_id=tx.host_id,
                event_type="GRANT_PLAN",
                reference_id=tx.transaction_id,
                description=f"VietQR monthly plan credits ({plan.code})",
                credits_delta=grant_amount,
                bucket_breakdown=ledger_bucket_breakdown(plan=grant_amount),
                balance_after=wallet.total_credits,
            )
        )
        return wallet, plan_delta, replaced_stripe_sub_id, period_end

    async def _best_effort_cancel_stripe_sub(self, stripe_sub_id: str) -> None:
        try:
            await self.stripe_client.cancel_subscription(stripe_sub_id)
        except Exception:
            logger.warning(
                "Best-effort Stripe subscription cancel failed during VietQR switch: %s",
                stripe_sub_id,
                exc_info=True,
            )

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
