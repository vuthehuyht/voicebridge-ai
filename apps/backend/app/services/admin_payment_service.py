"""Business logic for System Admin Payments, Manual VietQR Reconcile & Refunds (ADM-04 / FR-607)."""

from __future__ import annotations

import csv
import io
import math
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from app.core.exceptions import (
    InvalidAdminDateRangeException,
    PaymentTransactionNotFoundException,
    PlanNotFoundException,
    StripeRefundFailedException,
    StripeRefundReferenceMissingException,
    TransactionNotReconcilableException,
    TransactionNotRefundableException,
    WalletNotFoundException,
)
from app.integrations.stripe import BaseStripeClient
from app.models.plan import CreditLedger, Plan, Subscription
from app.models.user import User, UserProfile
from app.models.wallet import PaymentTransaction, Wallet
from app.repositories.admin_payment_repository import AdminPaymentRepository
from app.repositories.plan_repository import PlanRepository
from app.repositories.wallet_repository import CreditBucket, WalletRepository
from app.schemas.requests.admin_payments import (
    AdminReconcileTransactionRequest,
    AdminRefundTransactionRequest,
)
from app.schemas.responses.admin_payments import (
    AdminTransactionActionResponse,
    AdminTransactionItem,
    AdminTransactionListResponse,
    AdminTransactionVatInfo,
)
from app.services.admin_audit_service import AdminAuditService
from app.services.entitlement_guard import EntitlementGuard
from app.services.wallet_service import WalletService, extract_amount_usd
from app.utils.credits import TWO_DP, ZERO_CREDITS, ledger_bucket_breakdown, usd_to_cents
from app.utils.time import ensure_utc

DEFAULT_SUBSCRIPTION_DAYS = 30
_VALID_BUCKETS: tuple[CreditBucket, ...] = ("PROMO", "PLAN", "TOPUP")


def _csv_safe_cell(value: str | None) -> str:
    """Neutralize spreadsheet formula injection on CSV cells."""
    if not value:
        return ""
    text = str(value)
    if text.startswith(("\t", "\r")) or text.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + text
    return text


def _normalize_date_bounds(
    date_from: datetime | None,
    date_to: datetime | None,
) -> tuple[datetime | None, datetime | None]:
    """Normalize optional date filters to UTC and reject inverted ranges."""
    norm_from = ensure_utc(date_from) if date_from is not None else None
    norm_to = ensure_utc(date_to) if date_to is not None else None
    if norm_from is not None and norm_to is not None and norm_from > norm_to:
        raise InvalidAdminDateRangeException("dateFrom must not be later than dateTo.")
    return norm_from, norm_to


def _map_vat_info(profile: UserProfile | None) -> AdminTransactionVatInfo | None:
    if profile is None:
        return None
    if not any([profile.company_name, profile.tax_code, profile.company_address]):
        return None
    return AdminTransactionVatInfo(
        company_name=profile.company_name,
        tax_code=profile.tax_code,
        address=profile.company_address,
    )


def _map_transaction(
    tx: PaymentTransaction,
    host: User,
    profile: UserProfile | None,
) -> AdminTransactionItem:
    meta = tx.metadata_json or {}
    clawed_raw = meta.get("creditsClawedBack")
    clawed_back = (
        float(Decimal(str(clawed_raw)).quantize(TWO_DP, rounding=ROUND_HALF_UP))
        if clawed_raw is not None
        else None
    )
    amount_usd = extract_amount_usd(tx).quantize(TWO_DP, rounding=ROUND_HALF_UP)
    credits_granted = Decimal(tx.credits_granted or 0).quantize(TWO_DP, rounding=ROUND_HALF_UP)
    bonus_credits = Decimal(tx.bonus_credits or 0).quantize(TWO_DP, rounding=ROUND_HALF_UP)
    return AdminTransactionItem(
        id=str(tx.id),
        transaction_id=tx.transaction_id,
        host_id=tx.host_id,
        host_email=host.email,
        host_full_name=profile.full_name if profile is not None else None,
        type=tx.type,
        provider=tx.provider,
        status=tx.status,
        amount_usd=float(amount_usd),
        credits_granted=float(credits_granted),
        bonus_credits=float(bonus_credits),
        bucket=tx.bucket,
        bank_ref_code=str(meta["bankRefCode"]) if meta.get("bankRefCode") else None,
        refund_id=str(meta["refundId"]) if meta.get("refundId") else None,
        credits_clawed_back=clawed_back,
        created_at=tx.created_at,
        completed_at=tx.completed_at,
        vat_info=_map_vat_info(profile),
    )


class AdminPaymentService:
    """Orchestrates admin transaction lookup, VAT CSV export, VietQR reconcile, and refunds."""

    def __init__(
        self,
        *,
        payment_repo: AdminPaymentRepository,
        wallet_repo: WalletRepository,
        plan_repo: PlanRepository,
        wallet_service: WalletService,
        entitlement_guard: EntitlementGuard,
        audit_service: AdminAuditService,
        stripe_client: BaseStripeClient,
    ) -> None:
        self._payment_repo = payment_repo
        self._wallet_repo = wallet_repo
        self._plan_repo = plan_repo
        self._wallet_service = wallet_service
        self._entitlement_guard = entitlement_guard
        self._audit = audit_service
        self._stripe = stripe_client

    async def list_transactions(
        self,
        *,
        provider: str | None = None,
        status: str | None = None,
        tx_type: str | None = None,
        q: str | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> AdminTransactionListResponse:
        """Return paginated platform transactions with host & VAT metadata."""
        norm_from, norm_to = _normalize_date_bounds(date_from, date_to)
        rows, total = await self._payment_repo.list_transactions(
            provider=provider,
            status=status,
            tx_type=tx_type,
            q=q,
            date_from=norm_from,
            date_to=norm_to,
            page=page,
            page_size=page_size,
        )
        total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 1
        return AdminTransactionListResponse(
            items=[_map_transaction(tx, host, prof) for tx, host, prof in rows],
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        )

    async def export_transactions_csv(
        self,
        *,
        provider: str | None = None,
        status: str | None = None,
        tx_type: str | None = None,
        q: str | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
    ) -> str:
        """Render filtered transactions with VAT invoicing details as UTF-8 BOM CSV."""
        norm_from, norm_to = _normalize_date_bounds(date_from, date_to)
        rows = await self._payment_repo.list_transactions_for_export(
            provider=provider,
            status=status,
            tx_type=tx_type,
            q=q,
            date_from=norm_from,
            date_to=norm_to,
        )
        buf = io.StringIO()
        buf.write("\ufeff")
        writer = csv.writer(buf)
        writer.writerow(
            [
                "TransactionID",
                "CreatedAt",
                "CompletedAt",
                "HostID",
                "HostEmail",
                "HostName",
                "Type",
                "Provider",
                "Status",
                "AmountUSD",
                "CreditsGranted",
                "BonusCredits",
                "CreditsClawedBack",
                "Bucket",
                "BankRefCode",
                "RefundID",
                "CompanyName",
                "TaxCode",
                "BillingAddress",
            ]
        )
        for tx, host, prof in rows:
            item = _map_transaction(tx, host, prof)
            vat = item.vat_info
            clawed_str = (
                f"{item.credits_clawed_back:.2f}" if item.credits_clawed_back is not None else ""
            )
            writer.writerow(
                [
                    _csv_safe_cell(item.transaction_id),
                    item.created_at.isoformat(),
                    item.completed_at.isoformat() if item.completed_at else "",
                    _csv_safe_cell(item.host_id),
                    _csv_safe_cell(item.host_email),
                    _csv_safe_cell(item.host_full_name),
                    item.type,
                    item.provider,
                    item.status,
                    f"{item.amount_usd:.2f}",
                    f"{item.credits_granted:.2f}",
                    f"{item.bonus_credits:.2f}",
                    clawed_str,
                    item.bucket or "",
                    _csv_safe_cell(item.bank_ref_code),
                    _csv_safe_cell(item.refund_id),
                    _csv_safe_cell(vat.company_name if vat else None),
                    _csv_safe_cell(vat.tax_code if vat else None),
                    _csv_safe_cell(vat.address if vat else None),
                ]
            )
        return buf.getvalue()

    async def _resolve_subscription_plan(self, tx: PaymentTransaction) -> Plan:
        if tx.plan_id is not None:
            plan = await self._plan_repo.get_plan_by_id(tx.plan_id)
            if plan is not None:
                return plan
        plan_code = str((tx.metadata_json or {}).get("planCode") or "").strip().upper()
        if plan_code:
            plan = await self._plan_repo.get_plan_by_code(plan_code)
            if plan is not None:
                return plan
        raise PlanNotFoundException("Subscription plan on transaction could not be resolved.")

    async def _activate_vietqr_subscription(
        self,
        *,
        tx: PaymentTransaction,
        now: datetime,
        reason: str,
    ) -> tuple[Wallet, Decimal, Decimal]:
        """Activate/renew VietQR subscription, resetting plan_credits without rollover."""
        plan = await self._resolve_subscription_plan(tx)
        period_end = now + timedelta(days=DEFAULT_SUBSCRIPTION_DAYS)
        existing_sub = await self._plan_repo.get_subscription_by_host_id(
            tx.host_id, include_plan=False, for_update=True
        )
        if existing_sub is None:
            self._plan_repo.session.add(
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
            existing_sub.plan_id = plan.id
            existing_sub.status = "ACTIVE"
            existing_sub.payment_provider = "VIETQR"
            existing_sub.current_period_start = now
            existing_sub.current_period_end = period_end
            existing_sub.past_due_since = None
            existing_sub.cancel_at_period_end = False
            existing_sub.scheduled_plan_id = None

        wallet = await self._wallet_repo.get_by_host_id(tx.host_id, for_update=True)
        if wallet is None:
            raise WalletNotFoundException()

        grant_amount = Decimal(tx.credits_granted or plan.monthly_credits).quantize(
            TWO_DP, rounding=ROUND_HALF_UP
        )
        old_plan_credits = Decimal(wallet.plan_credits or 0).quantize(
            TWO_DP, rounding=ROUND_HALF_UP
        )
        if old_plan_credits > ZERO_CREDITS:
            await self._plan_repo.record_credit_ledger(
                CreditLedger(
                    host_id=tx.host_id,
                    event_type="CREDIT_EXPIRED",
                    reference_id=tx.transaction_id,
                    description=(
                        f"Expired unused {plan.code} plan credits on manual VietQR reconcile"
                    ),
                    credits_delta=-old_plan_credits,
                    bucket_breakdown=ledger_bucket_breakdown(plan=-old_plan_credits),
                    balance_after=wallet.total_credits - old_plan_credits,
                )
            )

        wallet.plan_credits = grant_amount
        wallet.plan_credits_expires_at = period_end
        await self._wallet_repo.session.flush()
        await self._wallet_repo.session.refresh(wallet)

        if grant_amount > ZERO_CREDITS:
            await self._plan_repo.record_credit_ledger(
                CreditLedger(
                    host_id=tx.host_id,
                    event_type="GRANT_PLAN",
                    reference_id=tx.transaction_id,
                    description=f"Manual VietQR reconcile ({plan.code}): {reason[:120]}",
                    credits_delta=grant_amount,
                    bucket_breakdown=ledger_bucket_breakdown(plan=grant_amount),
                    balance_after=wallet.total_credits,
                )
            )

        return wallet, grant_amount, grant_amount - old_plan_credits

    async def reconcile_vietqr_transaction(
        self,
        *,
        admin: User,
        tx_id: str,
        payload: AdminReconcileTransactionRequest,
        ip_address: str | None,
    ) -> AdminTransactionActionResponse:
        """Manually reconcile a PENDING/EXPIRED VietQR payment idempotently under row lock."""
        tx = await self._payment_repo.get_transaction_for_update(tx_id)
        if tx is None:
            raise PaymentTransactionNotFoundException()
        if tx.provider != "VIETQR" or tx.status not in ("PENDING", "EXPIRED"):
            raise TransactionNotReconcilableException()

        now = datetime.now(UTC)
        before_state: dict[str, Any] = {
            "status": tx.status,
            "completedAt": tx.completed_at.isoformat() if tx.completed_at else None,
            "bankRefCode": (tx.metadata_json or {}).get("bankRefCode"),
        }

        is_subscription = tx.type == "SUBSCRIPTION"
        if is_subscription:
            wallet, granted, plan_redis_delta = await self._activate_vietqr_subscription(
                tx=tx, now=now, reason=payload.reason
            )
            redis_delta_kwargs: dict[str, Decimal] = (
                {"plan": plan_redis_delta} if plan_redis_delta != ZERO_CREDITS else {}
            )
        else:
            granted = Decimal(tx.credits_granted or 0).quantize(TWO_DP, rounding=ROUND_HALF_UP)
            if granted > ZERO_CREDITS:
                wallet = await self._wallet_service.grant_bucket_credits(
                    host_id=tx.host_id,
                    bucket="TOPUP",
                    amount=granted,
                    event_type="GRANT_TOPUP",
                    reference_id=tx.transaction_id,
                    description=(
                        f"Manual VietQR reconcile ({payload.bank_ref_code}): {payload.reason[:100]}"
                    ),
                )
            else:
                wallet = await self._wallet_service.get_wallet(tx.host_id)
            redis_delta_kwargs = {"topup": granted} if granted > ZERO_CREDITS else {}

        tx.status = "SUCCEEDED"
        tx.completed_at = now
        tx.metadata_json = {
            **(tx.metadata_json or {}),
            "bankRefCode": payload.bank_ref_code,
            "reconciledBy": admin.id,
            "reconciledAt": now.isoformat(),
        }

        await self._audit.record(
            admin_id=admin.id,
            action="PAYMENT_RECONCILE",
            target_type="PAYMENT_TRANSACTION",
            target_id=str(tx.id),
            reason=payload.reason,
            before_state=before_state,
            after_state={
                "status": tx.status,
                "bankRefCode": payload.bank_ref_code,
                "creditsGranted": str(granted),
            },
            ip_address=ip_address,
        )
        await self._payment_repo.session.commit()

        if redis_delta_kwargs:
            await self._wallet_service.apply_bucket_deltas_to_redis(wallet, **redis_delta_kwargs)
        if is_subscription:
            await self._entitlement_guard.invalidate(tx.host_id)

        joined = await self._payment_repo.get_transaction_with_host(tx.id)
        if joined is None:
            raise PaymentTransactionNotFoundException()
        item = _map_transaction(*joined)
        return AdminTransactionActionResponse(
            transaction=item,
            credits_delta=float(granted),
            wallet_total_credits=float(wallet.total_credits),
        )

    async def _issue_provider_refund(
        self,
        *,
        tx: PaymentTransaction,
        reason: str,
    ) -> str:
        if tx.provider != "STRIPE":
            return f"vietqr_refund_{tx.id}"
        meta = tx.metadata_json or {}
        payment_intent_id = str(meta.get("stripePaymentIntentId") or "").strip() or None
        charge_id = str(meta.get("stripeChargeId") or "").strip() or None
        if not payment_intent_id and not charge_id:
            raise StripeRefundReferenceMissingException()

        amount_cents = usd_to_cents(extract_amount_usd(tx))
        result = await self._stripe.create_refund(
            payment_intent_id=payment_intent_id,
            charge_id=charge_id,
            amount_cents=amount_cents if amount_cents > 0 else None,
            reason=reason,
            idempotency_key=f"adm_refund_{tx.id}",
        )
        if result.status in ("failed", "canceled"):
            raise StripeRefundFailedException(f"Stripe refund returned status '{result.status}'.")
        return result.id

    async def _clawback_refund_credits(
        self,
        *,
        tx: PaymentTransaction,
        refund_id: str,
        reason: str,
        deduct_credits: bool,
    ) -> tuple[Wallet, Decimal, dict[str, Decimal]]:
        zero_breakdown = {"promo": ZERO_CREDITS, "plan": ZERO_CREDITS, "topup": ZERO_CREDITS}
        target_clawback = Decimal(tx.credits_granted or 0).quantize(TWO_DP, rounding=ROUND_HALF_UP)
        if not deduct_credits or target_clawback <= ZERO_CREDITS:
            wallet = await self._wallet_service.get_wallet(tx.host_id)
            return wallet, ZERO_CREDITS, zero_breakdown

        preferred: CreditBucket | None = next(
            (b for b in _VALID_BUCKETS if b == tx.bucket), None
        )

        wallet, breakdown = await self._wallet_repo.deduct_credits_atomic(
            tx.host_id,
            target_clawback,
            cap_to_balance=True,
            preferred_bucket=preferred,
        )
        clawed_back = breakdown["promo"] + breakdown["plan"] + breakdown["topup"]
        if clawed_back > ZERO_CREDITS:
            await self._plan_repo.record_credit_ledger(
                CreditLedger(
                    host_id=tx.host_id,
                    event_type="REFUND",
                    reference_id=tx.transaction_id,
                    description=f"Admin refund ({refund_id}): {reason[:120]}",
                    credits_delta=-clawed_back,
                    bucket_breakdown=ledger_bucket_breakdown(
                        promo=-breakdown["promo"],
                        plan=-breakdown["plan"],
                        topup=-breakdown["topup"],
                    ),
                    balance_after=wallet.total_credits,
                )
            )
        return wallet, clawed_back, breakdown

    async def refund_transaction(
        self,
        *,
        admin: User,
        tx_id: str,
        payload: AdminRefundTransactionRequest,
        ip_address: str | None,
    ) -> AdminTransactionActionResponse:
        """Refund a SUCCEEDED Stripe/VietQR transaction and optionally claw back credits."""
        tx = await self._payment_repo.get_transaction_for_update(tx_id)
        if tx is None:
            raise PaymentTransactionNotFoundException()
        if tx.status != "SUCCEEDED" or tx.provider not in ("STRIPE", "VIETQR"):
            raise TransactionNotRefundableException()

        refund_id = await self._issue_provider_refund(tx=tx, reason=payload.reason)
        now = datetime.now(UTC)
        before_state: dict[str, Any] = {
            "status": tx.status,
            "creditsGranted": str(tx.credits_granted),
        }

        wallet, clawed_back, breakdown = await self._clawback_refund_credits(
            tx=tx,
            refund_id=refund_id,
            reason=payload.reason,
            deduct_credits=payload.deduct_credits,
        )

        tx.status = "REFUNDED"
        tx.metadata_json = {
            **(tx.metadata_json or {}),
            "refundId": refund_id,
            "refundedBy": admin.id,
            "refundedAt": now.isoformat(),
            "creditsClawedBack": f"{clawed_back:.2f}",
        }

        await self._audit.record(
            admin_id=admin.id,
            action="PAYMENT_REFUND",
            target_type="PAYMENT_TRANSACTION",
            target_id=str(tx.id),
            reason=payload.reason,
            before_state=before_state,
            after_state={
                "status": tx.status,
                "refundId": refund_id,
                "deductCredits": payload.deduct_credits,
                "creditsClawedBack": f"{clawed_back:.2f}",
            },
            ip_address=ip_address,
        )
        await self._payment_repo.session.commit()

        if clawed_back > ZERO_CREDITS:
            await self._wallet_service.apply_bucket_deltas_to_redis(
                wallet,
                promo=-breakdown["promo"],
                plan=-breakdown["plan"],
                topup=-breakdown["topup"],
            )

        joined = await self._payment_repo.get_transaction_with_host(tx.id)
        if joined is None:
            raise PaymentTransactionNotFoundException()
        item = _map_transaction(*joined)
        return AdminTransactionActionResponse(
            transaction=item,
            credits_delta=float(-clawed_back),
            wallet_total_credits=float(wallet.total_credits),
        )
