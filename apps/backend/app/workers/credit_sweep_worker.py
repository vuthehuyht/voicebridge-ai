"""Hourly Credit & Subscription Expiration Sweep Worker (FR-509.3).

Executes 4 idempotent maintenance steps guarded by a Redis distributed lock across ECS tasks:
1. Expire overdue promo_credits -> 0.00 + credit_ledger (preserves 100% of topup_credits).
2. Downgrade expired paid subscriptions (cancel_at_period_end or VIETQR) to FREE & reset
   plan_credits.
3. Downgrade Stripe PAST_DUE subscriptions after the 3-day Grace Period to FREE & reset
   plan_credits.
4. Send deduplicated VietQR renewal reminders (T-7/T-3/T-1) & Promo expiry reminders (T-3)
   AFTER releasing the database session back to the pool.

Each host mutation commits in its own short transaction to prevent AB-BA deadlocks between
Step 1 (Wallet) and Step 2/3 (Subscription -> Wallet) and minimize lock duration against live
per-second billing flushes.
"""

import asyncio
import logging
import math
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import redis.asyncio as aioredis
from redis.exceptions import RedisError, WatchError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.models.plan import CreditLedger, Plan, Subscription
from app.models.wallet import Wallet
from app.repositories.plan_repository import PlanRepository
from app.repositories.wallet_repository import ZERO_CREDITS, WalletRepository
from app.services.entitlement_guard import EntitlementGuard
from app.services.notification_service import NotificationEvent, NotificationService
from app.services.wallet_service import WalletService

logger = logging.getLogger(__name__)

SWEEP_LOCK_KEY = "lock:cron:credit_sweep"
STRIPE_PAST_DUE_GRACE_DAYS = 3
VIETQR_REMINDER_MILESTONES = (1, 3, 7)


@dataclass(slots=True)
class SweepSummary:
    """Counters returned by a single CreditSweepWorker execution."""

    expired_promos: int = 0
    expired_subscriptions: int = 0
    past_due_downgraded: int = 0
    vietqr_reminders_sent: int = 0
    promo_reminders_sent: int = 0
    skipped_lock_held: bool = False


@dataclass(frozen=True, slots=True)
class _PendingNotification:
    """Plain DTO collected inside the DB session so SES calls run after releasing the connection."""

    host_id: str
    to_email: str
    event: NotificationEvent
    context: dict[str, Any]
    dedup_key: str
    dedup_ttl_seconds: int


def _ensure_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def _select_vietqr_milestone(days_remaining: int) -> int | None:
    """Map remaining days (1..7) to the tightest reminder milestone (1, 3, or 7)."""
    for milestone in VIETQR_REMINDER_MILESTONES:
        if days_remaining <= milestone:
            return milestone
    return None


class CreditSweepWorker:
    """Background worker sweeping expired credits, subscriptions, grace periods, and reminders."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        redis_client: aioredis.Redis | None = None,
        notification_service: NotificationService | None = None,
    ) -> None:
        self.session_factory = session_factory
        self.redis = redis_client
        self.notification_service = notification_service or NotificationService(
            redis_client=redis_client
        )

    async def _acquire_lock(self, owner_id: str, ttl_seconds: int) -> bool:
        if self.redis is None:
            return True
        try:
            acquired = await self.redis.set(SWEEP_LOCK_KEY, owner_id, ex=ttl_seconds, nx=True)
            return bool(acquired)
        except RedisError as exc:
            logger.warning("Failed to acquire credit sweep lock: %s", exc)
            return False

    async def _release_lock(self, owner_id: str) -> None:
        """Atomically delete the distributed lock only if still owned by owner_id.

        Uses Redis WATCH/MULTI/EXEC so it is atomic on both ElastiCache Redis and fakeredis
        without requiring optional Lua dependencies.
        """
        if self.redis is None:
            return
        try:
            async with self.redis.pipeline(transaction=True) as pipe:
                pipe_ops: Any = pipe
                await pipe_ops.watch(SWEEP_LOCK_KEY)
                current_owner = await pipe_ops.get(SWEEP_LOCK_KEY)
                if current_owner == owner_id:
                    pipe_ops.multi()
                    pipe_ops.delete(SWEEP_LOCK_KEY)
                    await pipe_ops.execute()
                else:
                    await pipe_ops.unwatch()
        except WatchError:
            # Another worker modified or expired the lock concurrently; leave it untouched.
            return
        except RedisError as exc:
            logger.warning("Failed to release credit sweep lock: %s", exc)

    async def _downgrade_subscription_to_free(
        self,
        *,
        sub: Subscription,
        free_plan: Plan,
        wallet_repo: WalletRepository,
        plan_repo: PlanRepository,
        reason: str,
    ) -> Wallet | None:
        """Downgrade a FOR UPDATE-locked subscription to FREE and reset plan_credits to 0."""
        wallet = await wallet_repo.get_by_host_id(sub.host_id, for_update=True)
        if wallet is not None and wallet.plan_credits > ZERO_CREDITS:
            expired_plan_credits = wallet.plan_credits
            wallet.plan_credits = ZERO_CREDITS
            wallet.plan_credits_expires_at = None
            await plan_repo.record_credit_ledger(
                CreditLedger(
                    host_id=sub.host_id,
                    event_type="CREDIT_EXPIRED",
                    reference_id=f"sub_expire_{sub.id}",
                    description=reason,
                    credits_delta=-expired_plan_credits,
                    bucket_breakdown={
                        "promo": "0.00",
                        "plan": f"-{expired_plan_credits:.2f}",
                        "topup": "0.00",
                    },
                    balance_after=wallet.total_credits,
                )
            )
        elif wallet is not None:
            wallet.plan_credits_expires_at = None

        sub.plan_id = free_plan.id
        sub.plan = free_plan
        sub.status = "ACTIVE"
        sub.payment_provider = "SYSTEM"
        sub.external_subscription_id = None
        sub.current_period_start = None
        sub.current_period_end = None
        sub.past_due_since = None
        sub.cancel_at_period_end = False
        sub.scheduled_plan_id = None
        sub.scheduled_plan = None

        await plan_repo.session.flush()
        return wallet

    async def run_sweep_once(
        self,
        now: datetime | None = None,
        *,
        use_lock: bool = True,
    ) -> SweepSummary:
        """Execute a single sweep cycle across all expired promos, subscriptions, and reminders."""
        summary = SweepSummary()
        settings = get_settings()
        owner_id = uuid.uuid4().hex
        if use_lock:
            acquired = await self._acquire_lock(owner_id, settings.credit_sweep.lock_ttl_seconds)
            if not acquired:
                summary.skipped_lock_held = True
                return summary

        current_time = _ensure_utc(now) if now is not None else datetime.now(UTC)
        grace_cutoff = current_time - timedelta(days=STRIPE_PAST_DUE_GRACE_DAYS)
        invalidated_host_ids: set[str] = set()
        pending_notifications: list[_PendingNotification] = []

        try:
            async with self.session_factory() as session:
                plan_repo = PlanRepository(session=session)
                wallet_repo = WalletRepository(session=session)
                guard = EntitlementGuard(plan_repo=plan_repo, redis_client=self.redis)
                wallet_svc = WalletService(
                    wallet_repo=wallet_repo,
                    plan_repo=plan_repo,
                    entitlement_guard=guard,
                    redis_client=self.redis,
                )

                # Discover candidate host IDs as scalars so no stale ORM rows enter identity_map.
                expired_promo_host_ids = await wallet_repo.list_host_ids_with_expired_promo(
                    current_time
                )
                expirable_sub_host_ids = await plan_repo.list_expirable_subscription_host_ids(
                    current_time
                )
                overdue_past_due_host_ids = await plan_repo.list_past_due_host_ids_exceeding_grace(
                    grace_cutoff
                )
                free_plan = await plan_repo.get_plan_by_code("FREE")
                # End read transaction before opening short per-host write transactions.
                await session.commit()

                # 1. Sweep expired promo_credits per host (never touch topup_credits)
                for host_id in expired_promo_host_ids:
                    try:
                        locked = await wallet_repo.get_by_host_id(host_id, for_update=True)
                        # Re-verify expiry after acquiring FOR UPDATE lock to prevent TOCTOU.
                        if (
                            locked is None
                            or locked.promo_credits <= ZERO_CREDITS
                            or locked.promo_expires_at is None
                            or _ensure_utc(locked.promo_expires_at) > current_time
                        ):
                            await session.rollback()
                            continue
                        expired_amount: Decimal = locked.promo_credits
                        locked.promo_credits = ZERO_CREDITS
                        locked.promo_expires_at = None
                        await plan_repo.record_credit_ledger(
                            CreditLedger(
                                host_id=locked.host_id,
                                event_type="CREDIT_EXPIRED",
                                reference_id=(
                                    f"promo_expire_{locked.host_id}_"
                                    f"{current_time.date().isoformat()}"
                                ),
                                description="Promotional credits expired",
                                credits_delta=-expired_amount,
                                bucket_breakdown={
                                    "promo": f"-{expired_amount:.2f}",
                                    "plan": "0.00",
                                    "topup": "0.00",
                                },
                                balance_after=locked.total_credits,
                            )
                        )
                        await session.commit()
                        await wallet_svc.sync_wallet_to_redis_if_active(locked.host_id, locked)
                        summary.expired_promos += 1
                    except Exception as exc:
                        await session.rollback()
                        logger.error(
                            "Failed to expire promo credits for host %s: %s", host_id, exc
                        )

                # 2. Sweep expired ACTIVE paid subscriptions per host (cancel or unpaid VIETQR)
                if free_plan is not None:
                    free_plan_id = free_plan.id
                    for host_id in expirable_sub_host_ids:
                        try:
                            # Lock Subscription BEFORE Wallet in canonical order and re-verify
                            # expiry so a concurrent renewal webhook cannot be overwritten.
                            locked_sub = await plan_repo.get_subscription_by_host_id(
                                host_id, include_plan=True, for_update=True
                            )
                            if (
                                locked_sub is None
                                or locked_sub.plan is None
                                or locked_sub.plan.code == "FREE"
                                or locked_sub.status != "ACTIVE"
                                or locked_sub.current_period_end is None
                                or _ensure_utc(locked_sub.current_period_end) > current_time
                                or not (
                                    locked_sub.cancel_at_period_end
                                    or locked_sub.payment_provider == "VIETQR"
                                )
                            ):
                                await session.rollback()
                                continue
                            # Cron expiry only downgrades unpaid/cancelled plans to FREE;
                            # paid-to-paid transitions are activated by payment webhooks.
                            free_target = await plan_repo.get_plan_by_id(free_plan_id)
                            if free_target is None:
                                await session.rollback()
                                continue
                            old_code = locked_sub.plan.code
                            downgraded_wallet = await self._downgrade_subscription_to_free(
                                sub=locked_sub,
                                free_plan=free_target,
                                wallet_repo=wallet_repo,
                                plan_repo=plan_repo,
                                reason=f"Subscription cycle ended ({old_code} -> FREE)",
                            )
                            await session.commit()
                            if downgraded_wallet is not None:
                                await wallet_svc.sync_wallet_to_redis_if_active(
                                    host_id, downgraded_wallet
                                )
                            invalidated_host_ids.add(host_id)
                            summary.expired_subscriptions += 1
                        except Exception as exc:
                            await session.rollback()
                            logger.error(
                                "Failed to expire subscription for host %s: %s", host_id, exc
                            )

                    # 3. Sweep Stripe PAST_DUE subscriptions exceeding 3-day Grace Period per host
                    for host_id in overdue_past_due_host_ids:
                        try:
                            locked_sub = await plan_repo.get_subscription_by_host_id(
                                host_id, include_plan=True, for_update=True
                            )
                            if (
                                locked_sub is None
                                or locked_sub.plan is None
                                or locked_sub.plan.code == "FREE"
                                or locked_sub.status != "PAST_DUE"
                                or locked_sub.past_due_since is None
                                or _ensure_utc(locked_sub.past_due_since) > grace_cutoff
                            ):
                                await session.rollback()
                                continue
                            free_target = await plan_repo.get_plan_by_id(free_plan_id)
                            if free_target is None:
                                await session.rollback()
                                continue
                            downgraded_wallet = await self._downgrade_subscription_to_free(
                                sub=locked_sub,
                                free_plan=free_target,
                                wallet_repo=wallet_repo,
                                plan_repo=plan_repo,
                                reason=(
                                    "Stripe PAST_DUE 3-day grace period exceeded; "
                                    "downgraded to FREE"
                                ),
                            )
                            await session.commit()
                            if downgraded_wallet is not None:
                                await wallet_svc.sync_wallet_to_redis_if_active(
                                    host_id, downgraded_wallet
                                )
                            invalidated_host_ids.add(host_id)
                            summary.past_due_downgraded += 1
                        except Exception as exc:
                            await session.rollback()
                            logger.error(
                                "Failed to downgrade PAST_DUE subscription for host %s: %s",
                                host_id,
                                exc,
                            )

                # Collect reminder DTOs while session is open (eager-loaded host, zero N+1),
                # then exit the session before making external SES HTTP calls.
                vietqr_candidates = await plan_repo.list_vietqr_renewal_candidates(
                    current_time, max_days=7
                )
                for sub in vietqr_candidates:
                    if sub.current_period_end is None or sub.host is None:
                        continue
                    if sub.host.status != "ACTIVE":
                        continue
                    period_end = _ensure_utc(sub.current_period_end)
                    seconds_left = (period_end - current_time).total_seconds()
                    days_remaining = max(1, math.ceil(seconds_left / 86400))
                    milestone = _select_vietqr_milestone(days_remaining)
                    if milestone is None:
                        continue
                    pending_notifications.append(
                        _PendingNotification(
                            host_id=sub.host_id,
                            to_email=sub.host.email,
                            event=NotificationEvent.VIETQR_RENEWAL_REMINDER,
                            context={
                                "planName": sub.plan.name if sub.plan else "Subscription",
                                "daysLeft": milestone,
                                "periodEnd": period_end.date().isoformat(),
                            },
                            dedup_key=(
                                f"vietqr_renew:{sub.id}:{period_end.date().isoformat()}:"
                                f"{milestone}d"
                            ),
                            dedup_ttl_seconds=8 * 86400,
                        )
                    )

                expiring_promos = await wallet_repo.list_wallets_with_expiring_promo(
                    current_time, within_days=3
                )
                for wallet in expiring_promos:
                    if wallet.promo_expires_at is None or wallet.host is None:
                        continue
                    if wallet.host.status != "ACTIVE":
                        continue
                    expires_at = _ensure_utc(wallet.promo_expires_at)
                    pending_notifications.append(
                        _PendingNotification(
                            host_id=wallet.host_id,
                            to_email=wallet.host.email,
                            event=NotificationEvent.PROMO_EXPIRING_SOON,
                            context={
                                "promoCredits": f"{wallet.promo_credits:.2f}",
                                "expiresAt": expires_at.date().isoformat(),
                            },
                            dedup_key=f"promo_exp:{wallet.host_id}:{expires_at.date().isoformat()}",
                            dedup_ttl_seconds=4 * 86400,
                        )
                    )

            # Invalidate Redis entitlement cache AFTER PostgreSQL commits & session close.
            for host_id in invalidated_host_ids:
                await guard.invalidate(host_id)

            # Dispatch SES notifications after releasing the DB connection back to the pool.
            for item in pending_notifications:
                try:
                    sent = await self.notification_service.send(
                        item.event,
                        item.to_email,
                        item.context,
                        dedup_key=item.dedup_key,
                        dedup_ttl_seconds=item.dedup_ttl_seconds,
                    )
                    if sent:
                        if item.event == NotificationEvent.VIETQR_RENEWAL_REMINDER:
                            summary.vietqr_reminders_sent += 1
                        elif item.event == NotificationEvent.PROMO_EXPIRING_SOON:
                            summary.promo_reminders_sent += 1
                except Exception as exc:
                    logger.warning(
                        "Failed to send %s notification to host %s: %s",
                        item.event.value,
                        item.host_id,
                        exc,
                    )

            return summary
        finally:
            if use_lock:
                await self._release_lock(owner_id)

    async def run_forever(self) -> None:
        """Run the sweep loop continuously until cancelled on application shutdown."""
        interval = max(10, get_settings().credit_sweep.interval_seconds)
        logger.info("CreditSweepWorker started (interval=%ss)", interval)
        while True:
            try:
                summary = await self.run_sweep_once()
                if not summary.skipped_lock_held:
                    logger.info("CreditSweepWorker cycle finished: %s", summary)
            except asyncio.CancelledError:
                logger.info("CreditSweepWorker shutting down")
                raise
            except Exception as exc:
                logger.exception("CreditSweepWorker cycle failed: %s", exc)
            await asyncio.sleep(interval)
