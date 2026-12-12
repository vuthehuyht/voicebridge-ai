"""VietQR subscription activation shared by the SePay webhook and ADM-04 manual reconcile.

Both paths settle the same payment, so they must produce the same subscription and wallet
state. The cycle rule (spec 01 §5.1, no plan-credit rollover):

* New plan or lapsed plan: start a 30-day cycle now, expire old plan credits, grant new ones.
* Early same-plan renewal: only extend ``current_period_end`` by 30 days. Current plan credits
  keep their expiry; ``CreditSweepWorker`` grants the next cycle at the old period end via
  :func:`roll_vietqr_cycle`.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import PlanNotFoundException, WalletNotFoundException
from app.integrations.stripe import BaseStripeClient, StripeResourceMissingError
from app.models.plan import CreditLedger, Plan, Subscription
from app.models.wallet import PaymentTransaction, Wallet
from app.repositories.plan_repository import PlanRepository
from app.repositories.wallet_repository import WalletRepository
from app.utils.credits import TWO_DP, ZERO_CREDITS, ledger_bucket_breakdown
from app.utils.time import ensure_utc

logger = logging.getLogger(__name__)

VIETQR_CYCLE_DAYS = 30
PENDING_STRIPE_CANCEL_KEY = "pendingStripeCancel"


@dataclass(frozen=True, slots=True)
class VietQRActivation:
    """Outcome of one VietQR subscription payment, for post-commit side effects."""

    wallet: Wallet
    granted_now: Decimal
    plan_redis_delta: Decimal
    period_end: datetime
    replaced_stripe_sub_id: str | None


async def resolve_vietqr_plan(plan_repo: PlanRepository, tx: PaymentTransaction) -> Plan:
    """Plan a VietQR subscription transaction was sold for (by id, then by code snapshot)."""
    if tx.plan_id is not None:
        plan = await plan_repo.get_plan_by_id(tx.plan_id)
        if plan is not None:
            return plan
    plan_code = str((tx.metadata_json or {}).get("planCode") or "").strip().upper()
    if plan_code:
        plan = await plan_repo.get_plan_by_code(plan_code)
        if plan is not None:
            return plan
    raise PlanNotFoundException("Subscription plan on VietQR transaction not found")


def _early_renewal_period_end(
    sub: Subscription | None, plan: Plan, now: datetime
) -> datetime | None:
    """New period end for an early same-plan renewal, or None when it is not one."""
    if sub is None or sub.plan_id != plan.id or sub.status != "ACTIVE":
        return None
    if sub.current_period_end is None or ensure_utc(sub.current_period_end) <= now:
        return None
    return ensure_utc(sub.current_period_end) + timedelta(days=VIETQR_CYCLE_DAYS)


async def activate_vietqr_subscription(
    *,
    plan_repo: PlanRepository,
    wallet_repo: WalletRepository,
    tx: PaymentTransaction,
    plan: Plan,
    now: datetime,
    grant_description: str,
) -> VietQRActivation:
    """Apply a paid VietQR subscription transaction inside the caller's DB transaction.

    Locks Subscription before Wallet (the sweep's canonical order). When a Stripe subscription
    is replaced, its id is recorded on ``tx.metadata_json`` so the cancel survives a crash and
    the sweep retries it until Stripe confirms.
    """
    sub = await plan_repo.get_subscription_by_host_id(
        tx.host_id, include_plan=False, for_update=True
    )
    replaced_stripe_sub_id = _replaced_stripe_sub_id(sub)
    if replaced_stripe_sub_id:
        tx.metadata_json = {
            **(tx.metadata_json or {}),
            PENDING_STRIPE_CANCEL_KEY: replaced_stripe_sub_id,
        }

    renewal_end = _early_renewal_period_end(sub, plan, now)
    if sub is not None and sub.current_period_end is not None and renewal_end is not None:
        current_end = ensure_utc(sub.current_period_end)
        period_end = renewal_end
        _mark_vietqr_paid(sub, period_end=period_end)
        await plan_repo.session.flush()
        wallet = await wallet_repo.get_by_host_id(tx.host_id, for_update=True)
        if wallet is None:
            raise WalletNotFoundException()
        # The sweep grants the next cycle when this expiry passes, so it must not be missing
        # (e.g. a Stripe plan switching over) or later than the cycle that is already paid.
        credits_expire = wallet.plan_credits_expires_at
        if credits_expire is None or ensure_utc(credits_expire) > current_end:
            wallet.plan_credits_expires_at = current_end
            await wallet_repo.session.flush()
        return VietQRActivation(
            wallet=wallet,
            granted_now=ZERO_CREDITS,
            plan_redis_delta=ZERO_CREDITS,
            period_end=period_end,
            replaced_stripe_sub_id=replaced_stripe_sub_id,
        )

    period_end = now + timedelta(days=VIETQR_CYCLE_DAYS)
    if sub is None:
        await plan_repo.create_subscription(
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
        sub.plan_id = plan.id
        sub.current_period_start = now
        _mark_vietqr_paid(sub, period_end=period_end)
        await plan_repo.session.flush()

    grant = Decimal(tx.credits_granted or plan.monthly_credits).quantize(
        TWO_DP, rounding=ROUND_HALF_UP
    )
    wallet, plan_delta = await _reset_and_grant_plan_credits(
        plan_repo=plan_repo,
        wallet_repo=wallet_repo,
        host_id=tx.host_id,
        grant=grant,
        expires_at=period_end,
        reference_id=tx.transaction_id,
        grant_description=grant_description,
    )
    return VietQRActivation(
        wallet=wallet,
        granted_now=grant,
        plan_redis_delta=plan_delta,
        period_end=period_end,
        replaced_stripe_sub_id=replaced_stripe_sub_id,
    )


def _replaced_stripe_sub_id(sub: Subscription | None) -> str | None:
    if sub is not None and sub.payment_provider == "STRIPE" and sub.external_subscription_id:
        return sub.external_subscription_id
    return None


def _mark_vietqr_paid(sub: Subscription, *, period_end: datetime) -> None:
    sub.status = "ACTIVE"
    sub.payment_provider = "VIETQR"
    sub.external_subscription_id = None
    sub.current_period_end = period_end
    sub.past_due_since = None
    sub.cancel_at_period_end = False
    sub.scheduled_plan_id = None


async def _reset_and_grant_plan_credits(
    *,
    plan_repo: PlanRepository,
    wallet_repo: WalletRepository,
    host_id: str,
    grant: Decimal,
    expires_at: datetime,
    reference_id: str,
    grant_description: str,
) -> tuple[Wallet, Decimal]:
    """Expire leftover plan credits, grant a new cycle; return wallet and Redis plan delta."""
    wallet = await wallet_repo.get_by_host_id(host_id, for_update=True)
    if wallet is None:
        raise WalletNotFoundException()

    old_plan_credits = Decimal(wallet.plan_credits or 0).quantize(TWO_DP, rounding=ROUND_HALF_UP)
    if old_plan_credits > ZERO_CREDITS:
        wallet.plan_credits = ZERO_CREDITS
        await plan_repo.record_credit_ledger(
            CreditLedger(
                host_id=host_id,
                event_type="CREDIT_EXPIRED",
                reference_id=f"{reference_id}_reset",
                description="Previous cycle plan credits expired (no rollover)",
                credits_delta=-old_plan_credits,
                bucket_breakdown=ledger_bucket_breakdown(plan=-old_plan_credits),
                balance_after=wallet.total_credits,
            )
        )

    wallet.plan_credits = grant
    wallet.plan_credits_expires_at = expires_at
    await wallet_repo.session.flush()
    await wallet_repo.session.refresh(wallet)

    if grant > ZERO_CREDITS:
        await plan_repo.record_credit_ledger(
            CreditLedger(
                host_id=host_id,
                event_type="GRANT_PLAN",
                reference_id=reference_id,
                description=grant_description,
                credits_delta=grant,
                bucket_breakdown=ledger_bucket_breakdown(plan=grant),
                balance_after=wallet.total_credits,
            )
        )
    return wallet, grant - old_plan_credits


async def roll_vietqr_cycle(
    *,
    plan_repo: PlanRepository,
    wallet_repo: WalletRepository,
    host_id: str,
    now: datetime,
) -> tuple[Wallet, Decimal] | None:
    """Start the next prepaid VietQR cycle once the current plan credits reach their expiry.

    Returns the wallet and Redis plan delta, or ``None`` when nothing is due (re-checked under
    the Subscription -> Wallet locks so a concurrent payment is never overwritten).
    """
    sub = await plan_repo.get_subscription_by_host_id(host_id, include_plan=True, for_update=True)
    if (
        sub is None
        or sub.plan is None
        or sub.status != "ACTIVE"
        or sub.payment_provider != "VIETQR"
        or sub.current_period_end is None
    ):
        return None
    period_end = ensure_utc(sub.current_period_end)
    wallet = await wallet_repo.get_by_host_id(host_id, for_update=True)
    if wallet is None or wallet.plan_credits_expires_at is None:
        return None
    cycle_start = ensure_utc(wallet.plan_credits_expires_at)
    if cycle_start > now or cycle_start >= period_end:
        return None

    # Skip whole cycles the sweep missed so the grant always covers the current one.
    cycle = timedelta(days=VIETQR_CYCLE_DAYS)
    while cycle_start + cycle <= now and cycle_start + cycle < period_end:
        cycle_start += cycle
    cycle_end = min(cycle_start + cycle, period_end)

    sub.current_period_start = cycle_start
    grant = Decimal(sub.plan.monthly_credits).quantize(TWO_DP, rounding=ROUND_HALF_UP)
    return await _reset_and_grant_plan_credits(
        plan_repo=plan_repo,
        wallet_repo=wallet_repo,
        host_id=host_id,
        grant=grant,
        expires_at=cycle_end,
        reference_id=f"vietqr_cycle_{sub.id}_{cycle_start.date().isoformat()}",
        grant_description=f"VietQR prepaid cycle plan credits ({sub.plan.code})",
    )


async def cancel_replaced_stripe_subscription(
    *,
    tx: PaymentTransaction,
    session: AsyncSession,
    stripe_client: BaseStripeClient,
) -> bool:
    """Cancel the Stripe subscription a VietQR payment replaced; clear the marker on success.

    Must run after the activation commit. A failure keeps the marker so CreditSweepWorker
    retries; until then Stripe may still charge the card, hence the ERROR log.
    """
    stripe_sub_id = str((tx.metadata_json or {}).get(PENDING_STRIPE_CANCEL_KEY) or "")
    if not stripe_sub_id:
        return True
    try:
        await stripe_client.cancel_subscription(stripe_sub_id)
    except StripeResourceMissingError:
        # Already gone on Stripe's side: nothing left that could charge the card.
        pass
    except Exception:
        logger.error(
            "Stripe cancel failed after VietQR switch; will retry (tx=%s, stripe_sub=%s)",
            tx.transaction_id,
            stripe_sub_id,
            exc_info=True,
        )
        return False
    meta = dict(tx.metadata_json or {})
    meta.pop(PENDING_STRIPE_CANCEL_KEY, None)
    meta["stripeCancelledSubscriptionId"] = stripe_sub_id
    tx.metadata_json = meta
    await session.commit()
    return True
