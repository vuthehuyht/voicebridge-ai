"""Hourly Credit & Subscription Expiration Sweep Worker (FR-509.3).

Executes 5 idempotent maintenance steps guarded by a Redis distributed lock across ECS tasks:
1. Expire overdue promo_credits -> 0.00 + credit_ledger (preserves 100% of topup_credits).
2. Downgrade expired paid subscriptions (cancel_at_period_end or VIETQR) to FREE & reset
   plan_credits.
3. Downgrade Stripe PAST_DUE subscriptions after the 3-day Grace Period to FREE & reset
   plan_credits.
4. Send deduplicated VietQR renewal reminders (T-7/T-3/T-1) & Promo expiry reminders (T-3)
   AFTER releasing the database session back to the pool.
5. Flush Redis usage journals (FR-502) a crashed ingest worker left behind for rooms that are
   still ACTIVE/PAUSED, or ended within the journal TTL, so no one has to change the room's
   state before the usage reaches PostgreSQL.
6. Purge expired transcript/summary S3 artifacts whose `room_transcripts.expires_at` has passed
   and mark their rows `DELETED` via TranscriptRetentionService.
Also: expire overdue PENDING VietQR QRs, start the next prepaid VietQR cycle after an early
renewal (step 3b), and retry Stripe cancels a VietQR switch left pending.

Each host mutation commits in its own short transaction to prevent AB-BA deadlocks between
Step 1 (Wallet) and Step 2/3 (Subscription -> Wallet) and minimize lock duration against live
per-second billing flushes.
"""

import asyncio
import logging
import math
import uuid
from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import redis.asyncio as aioredis
from redis.exceptions import RedisError, WatchError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.integrations.s3 import S3Client, get_s3_client
from app.integrations.stripe import BaseStripeClient, get_stripe_client
from app.models.plan import CreditLedger, Plan, Subscription
from app.models.room import RoomTranscript
from app.models.wallet import PaymentTransaction, Wallet
from app.repositories.admin_repository import AdminRepository
from app.repositories.plan_repository import PlanRepository
from app.repositories.room_repository import RoomRepository
from app.repositories.wallet_repository import WalletRepository
from app.services.admin_pricing_service import resolve_active_billing_config
from app.services.billing_engine import flush_usage_journal
from app.services.entitlement_guard import EntitlementGuard
from app.services.notification_service import NotificationEvent, NotificationService
from app.services.transcript_retention import TranscriptRetentionService
from app.services.usage_journal import USAGE_JOURNAL_TTL_SECONDS, UsageJournal
from app.services.vietqr_subscription import (
    PENDING_STRIPE_CANCEL_KEY,
    cancel_replaced_stripe_subscription,
    roll_vietqr_cycle,
)
from app.services.wallet_service import WalletService
from app.utils.credits import ZERO_CREDITS, ledger_bucket_breakdown
from app.utils.time import ensure_utc

logger = logging.getLogger(__name__)

SWEEP_LOCK_KEY = "lock:cron:credit_sweep"
STRIPE_PAST_DUE_GRACE_DAYS = 3
VIETQR_REMINDER_MILESTONES = (1, 3, 7)
EXPIRED_TRANSCRIPT_BATCH = 100


@dataclass(slots=True)
class SweepSummary:
    """Counters returned by a single CreditSweepWorker execution."""

    expired_promos: int = 0
    expired_subscriptions: int = 0
    past_due_downgraded: int = 0
    expired_vietqr_transactions: int = 0
    vietqr_cycles_rolled: int = 0
    stripe_cancels_retried: int = 0
    vietqr_reminders_sent: int = 0
    promo_reminders_sent: int = 0
    recovered_usage_journals: int = 0
    expired_transcripts_deleted: int = 0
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


def _select_vietqr_milestone(days_remaining: int) -> int | None:
    """Map remaining days (1..7) to the tightest reminder milestone (1, 3, or 7)."""
    for milestone in VIETQR_REMINDER_MILESTONES:
        if days_remaining <= milestone:
            return milestone
    return None


@dataclass(frozen=True, slots=True)
class _SweepDeps:
    """Repositories and services bound to the single DB session of one sweep run."""

    session: AsyncSession
    plan_repo: PlanRepository
    wallet_repo: WalletRepository
    guard: EntitlementGuard
    wallet_svc: WalletService

    @classmethod
    def for_session(
        cls, session: AsyncSession, redis_client: aioredis.Redis | None
    ) -> "_SweepDeps":
        plan_repo = PlanRepository(session=session)
        wallet_repo = WalletRepository(session=session)
        guard = EntitlementGuard(plan_repo=plan_repo, redis_client=redis_client)
        return cls(
            session=session,
            plan_repo=plan_repo,
            wallet_repo=wallet_repo,
            guard=guard,
            wallet_svc=WalletService(
                wallet_repo=wallet_repo,
                plan_repo=plan_repo,
                entitlement_guard=guard,
                redis_client=redis_client,
            ),
        )


def _is_expired_paid_subscription(sub: Subscription, now: datetime) -> bool:
    """A paid ACTIVE plan whose period ended and that will not auto-renew via webhook."""
    return (
        sub.plan is not None
        and sub.plan.code != "FREE"
        and sub.status == "ACTIVE"
        and sub.current_period_end is not None
        and ensure_utc(sub.current_period_end) <= now
        # Cron expiry only downgrades unpaid/cancelled plans to FREE;
        # paid-to-paid transitions are activated by payment webhooks.
        and (sub.cancel_at_period_end or sub.payment_provider == "VIETQR")
    )


def _vietqr_expires_at(tx: PaymentTransaction) -> datetime | None:
    raw_exp = (tx.metadata_json or {}).get("expiresAt")
    if not raw_exp:
        return None
    try:
        return ensure_utc(datetime.fromisoformat(str(raw_exp)))
    except ValueError:
        return None


def _is_past_due_beyond_grace(sub: Subscription, grace_cutoff: datetime) -> bool:
    """A paid PAST_DUE plan that has been unpaid since before the grace cutoff."""
    return (
        sub.plan is not None
        and sub.plan.code != "FREE"
        and sub.status == "PAST_DUE"
        and sub.past_due_since is not None
        and ensure_utc(sub.past_due_since) <= grace_cutoff
    )


async def _collect_vietqr_reminders(
    plan_repo: PlanRepository, now: datetime
) -> list[_PendingNotification]:
    """Build T-7/T-3/T-1 VietQR renewal reminders for active hosts."""
    pending: list[_PendingNotification] = []
    for sub in await plan_repo.list_vietqr_renewal_candidates(now, max_days=7):
        if sub.current_period_end is None or sub.host is None or sub.host.status != "ACTIVE":
            continue
        period_end = ensure_utc(sub.current_period_end)
        days_remaining = max(1, math.ceil((period_end - now).total_seconds() / 86400))
        milestone = _select_vietqr_milestone(days_remaining)
        if milestone is None:
            continue
        pending.append(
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
                    f"vietqr_renew:{sub.id}:{period_end.date().isoformat()}:{milestone}d"
                ),
                dedup_ttl_seconds=8 * 86400,
            )
        )
    return pending


async def _collect_promo_reminders(
    wallet_repo: WalletRepository, now: datetime
) -> list[_PendingNotification]:
    """Build T-3 promo expiry reminders for active hosts."""
    pending: list[_PendingNotification] = []
    for wallet in await wallet_repo.list_wallets_with_expiring_promo(now, within_days=3):
        if wallet.promo_expires_at is None or wallet.host is None:
            continue
        if wallet.host.status != "ACTIVE":
            continue
        expires_at = ensure_utc(wallet.promo_expires_at)
        expiring_credits = await wallet_repo.sum_expiring_promo_credits(
            wallet, cutoff=now + timedelta(days=3)
        )
        pending.append(
            _PendingNotification(
                host_id=wallet.host_id,
                to_email=wallet.host.email,
                event=NotificationEvent.PROMO_EXPIRING_SOON,
                context={
                    "promoCredits": f"{expiring_credits:.2f}",
                    "expiresAt": expires_at.date().isoformat(),
                },
                dedup_key=f"promo_exp:{wallet.host_id}:{expires_at.date().isoformat()}",
                dedup_ttl_seconds=4 * 86400,
            )
        )
    return pending


class CreditSweepWorker:
    """Background worker sweeping expired credits, subscriptions, grace periods, and reminders."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        redis_client: aioredis.Redis | None = None,
        notification_service: NotificationService | None = None,
        s3_client: S3Client | None = None,
        stripe_client: BaseStripeClient | None = None,
    ) -> None:
        self.session_factory = session_factory
        self.redis = redis_client
        self._stripe_client = stripe_client
        self.notification_service = notification_service or NotificationService(
            redis_client=redis_client
        )
        self.s3 = s3_client or get_s3_client()

    @property
    def stripe_client(self) -> BaseStripeClient:
        return self._stripe_client or get_stripe_client()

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
    ) -> tuple[Wallet | None, Decimal]:
        """Downgrade a FOR UPDATE-locked subscription to FREE and reset plan_credits to 0.

        Returns the wallet and its expired plan credits to replay on the live Redis wallet.
        """
        expired_plan_credits = ZERO_CREDITS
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
                    bucket_breakdown=ledger_bucket_breakdown(plan=-expired_plan_credits),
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
        return wallet, Decimal(expired_plan_credits)

    async def run_sweep_once(
        self,
        now: datetime | None = None,
        *,
        use_lock: bool = True,
    ) -> SweepSummary:
        """Execute a single sweep cycle across all expired promos, subscriptions, and reminders."""
        summary = SweepSummary()
        owner_id = uuid.uuid4().hex
        if use_lock:
            ttl_seconds = get_settings().credit_sweep.lock_ttl_seconds
            if not await self._acquire_lock(owner_id, ttl_seconds):
                summary.skipped_lock_held = True
                return summary

        current_time = ensure_utc(now) if now is not None else datetime.now(UTC)
        grace_cutoff = current_time - timedelta(days=STRIPE_PAST_DUE_GRACE_DAYS)
        try:
            async with self.session_factory() as session:
                deps = _SweepDeps.for_session(session, self.redis)
                downgraded = await self._sweep_wallets_and_subscriptions(
                    deps, current_time, grace_cutoff, summary
                )
                # Collected while the session is open (eager-loaded hosts, zero N+1); sent below
                # after the DB connection is back in the pool.
                pending = await _collect_vietqr_reminders(deps.plan_repo, current_time)
                pending += await _collect_promo_reminders(deps.wallet_repo, current_time)

            # Invalidate Redis entitlement cache AFTER PostgreSQL commits & session close.
            for host_id in downgraded:
                await deps.guard.invalidate(host_id)
            await self._dispatch_notifications(pending, summary)
            await self._expire_overdue_vietqr_transactions(current_time, summary)
            await self._retry_pending_stripe_cancels(summary)
            await self._recover_usage_journals(current_time, summary)
            await self._purge_expired_transcripts(current_time, summary)
            return summary
        finally:
            if use_lock:
                await self._release_lock(owner_id)

    async def _sweep_wallets_and_subscriptions(
        self,
        deps: _SweepDeps,
        current_time: datetime,
        grace_cutoff: datetime,
        summary: SweepSummary,
    ) -> set[str]:
        """Run sweep steps 1-3; return host IDs whose plan was downgraded to FREE."""
        plan_repo, wallet_repo = deps.plan_repo, deps.wallet_repo
        # Discover candidate host IDs as scalars so no stale ORM rows enter identity_map.
        expired_promo_host_ids = await wallet_repo.list_host_ids_with_expired_promo(current_time)
        expirable_sub_host_ids = await plan_repo.list_expirable_subscription_host_ids(
            current_time
        )
        overdue_past_due_host_ids = await plan_repo.list_past_due_host_ids_exceeding_grace(
            grace_cutoff
        )
        vietqr_cycle_host_ids = await plan_repo.list_vietqr_host_ids_due_cycle_grant(
            current_time
        )
        free_plan = await plan_repo.get_plan_by_code("FREE")
        # End read transaction before opening short per-host write transactions.
        await deps.session.commit()

        # 1. Expired promo_credits (never touches topup_credits).
        for host_id in expired_promo_host_ids:
            if await self._run_host_step(
                deps,
                host_id,
                "expire promo credits",
                self._expire_promo_for_host(deps, host_id, current_time),
            ):
                summary.expired_promos += 1

        if free_plan is None:
            return set()
        downgraded: set[str] = set()

        # 2. Expired paid subscriptions (cancelled at period end or unpaid VIETQR).
        for host_id in expirable_sub_host_ids:
            if await self._run_host_step(
                deps,
                host_id,
                "expire subscription",
                self._downgrade_host_to_free(
                    deps,
                    host_id,
                    free_plan.id,
                    is_due=lambda sub: _is_expired_paid_subscription(sub, current_time),
                    reason_template="Subscription cycle ended ({old_code} -> FREE)",
                ),
            ):
                downgraded.add(host_id)
                summary.expired_subscriptions += 1

        # 3. Stripe PAST_DUE subscriptions beyond the 3-day grace period.
        for host_id in overdue_past_due_host_ids:
            if await self._run_host_step(
                deps,
                host_id,
                "downgrade PAST_DUE subscription",
                self._downgrade_host_to_free(
                    deps,
                    host_id,
                    free_plan.id,
                    is_due=lambda sub: _is_past_due_beyond_grace(sub, grace_cutoff),
                    reason_template=(
                        "Stripe PAST_DUE 3-day grace period exceeded; downgraded to FREE"
                    ),
                ),
            ):
                downgraded.add(host_id)
                summary.past_due_downgraded += 1

        # 3b. Prepaid VietQR cycles (early renewal): grant next cycle's plan credits.
        for host_id in vietqr_cycle_host_ids:
            if await self._run_host_step(
                deps,
                host_id,
                "roll VietQR prepaid cycle",
                self._roll_vietqr_cycle_for_host(deps, host_id, current_time),
            ):
                summary.vietqr_cycles_rolled += 1
        return downgraded

    @staticmethod
    async def _roll_vietqr_cycle_for_host(
        deps: _SweepDeps, host_id: str, current_time: datetime
    ) -> bool:
        rolled = await roll_vietqr_cycle(
            plan_repo=deps.plan_repo,
            wallet_repo=deps.wallet_repo,
            host_id=host_id,
            now=current_time,
        )
        if rolled is None:
            await deps.session.rollback()
            return False
        wallet, plan_delta = rolled
        await deps.session.commit()
        if plan_delta != ZERO_CREDITS:
            await deps.wallet_svc.apply_bucket_deltas_to_redis(wallet, plan=plan_delta)
        return True

    @staticmethod
    async def _run_host_step(
        deps: _SweepDeps,
        host_id: str,
        action: str,
        step: Coroutine[Any, Any, bool],
    ) -> bool:
        """Run one per-host transaction; a failure rolls back and never stops the sweep."""
        try:
            return await step
        except Exception as exc:
            await deps.session.rollback()
            logger.error("Failed to %s for host %s: %s", action, host_id, exc)
            return False

    @staticmethod
    async def _expire_promo_for_host(
        deps: _SweepDeps, host_id: str, current_time: datetime
    ) -> bool:
        locked = await deps.wallet_repo.get_by_host_id(host_id, for_update=True)
        # Re-verify expiry after acquiring FOR UPDATE lock to prevent TOCTOU.
        if (
            locked is None
            or locked.promo_credits <= ZERO_CREDITS
            or locked.promo_expires_at is None
            or ensure_utc(locked.promo_expires_at) > current_time
        ):
            await deps.session.rollback()
            return False
        expired_amount = await deps.wallet_repo.expire_due_promo_grants(locked, current_time)
        if expired_amount <= ZERO_CREDITS:
            await deps.session.rollback()
            return False
        await deps.plan_repo.record_credit_ledger(
            CreditLedger(
                host_id=locked.host_id,
                event_type="CREDIT_EXPIRED",
                reference_id=f"promo_expire_{locked.host_id}_{current_time.date().isoformat()}",
                description="Promotional credits expired",
                credits_delta=-expired_amount,
                bucket_breakdown=ledger_bucket_breakdown(promo=-expired_amount),
                balance_after=locked.total_credits,
            )
        )
        await deps.session.commit()
        await deps.wallet_svc.apply_bucket_deltas_to_redis(locked, promo=-expired_amount)
        return True

    async def _downgrade_host_to_free(
        self,
        deps: _SweepDeps,
        host_id: str,
        free_plan_id: uuid.UUID,
        *,
        is_due: Callable[[Subscription], bool],
        reason_template: str,
    ) -> bool:
        # Lock Subscription BEFORE Wallet in canonical order and re-verify eligibility so a
        # concurrent renewal webhook cannot be overwritten.
        locked_sub = await deps.plan_repo.get_subscription_by_host_id(
            host_id, include_plan=True, for_update=True
        )
        if locked_sub is None or not is_due(locked_sub):
            await deps.session.rollback()
            return False
        free_target = await deps.plan_repo.get_plan_by_id(free_plan_id)
        if free_target is None:
            await deps.session.rollback()
            return False
        old_code = locked_sub.plan.code if locked_sub.plan is not None else "UNKNOWN"
        wallet, expired_plan_credits = await self._downgrade_subscription_to_free(
            sub=locked_sub,
            free_plan=free_target,
            wallet_repo=deps.wallet_repo,
            plan_repo=deps.plan_repo,
            reason=reason_template.format(old_code=old_code),
        )
        await deps.session.commit()
        if wallet is not None:
            await deps.wallet_svc.apply_bucket_deltas_to_redis(wallet, plan=-expired_plan_credits)
        return True

    async def _dispatch_notifications(
        self, pending: list[_PendingNotification], summary: SweepSummary
    ) -> None:
        for item in pending:
            try:
                sent = await self.notification_service.send(
                    item.event,
                    item.to_email,
                    item.context,
                    dedup_key=item.dedup_key,
                    dedup_ttl_seconds=item.dedup_ttl_seconds,
                )
            except Exception as exc:
                logger.warning(
                    "Failed to send %s notification to host %s: %s",
                    item.event.value,
                    item.host_id,
                    exc,
                )
                continue
            if not sent:
                continue
            if item.event == NotificationEvent.VIETQR_RENEWAL_REMINDER:
                summary.vietqr_reminders_sent += 1
            elif item.event == NotificationEvent.PROMO_EXPIRING_SOON:
                summary.promo_reminders_sent += 1

    async def _expire_overdue_vietqr_transactions(
        self, current_time: datetime, summary: SweepSummary
    ) -> None:
        """Mark PENDING VietQR transactions past their 15-minute TTL as EXPIRED."""
        async with self.session_factory() as session:
            stmt = (
                select(PaymentTransaction)
                .where(
                    PaymentTransaction.provider == "VIETQR",
                    PaymentTransaction.status == "PENDING",
                )
                .order_by(PaymentTransaction.created_at.asc())
                .with_for_update(skip_locked=True)
                .limit(200)
            )
            rows = list((await session.execute(stmt)).scalars().all())
            expired_count = 0
            for tx in rows:
                exp_dt = _vietqr_expires_at(tx)
                # A row without a readable expiry can never be paid automatically (the
                # webhook fails closed on it) and would hold a batch slot forever.
                if exp_dt is None or exp_dt <= current_time:
                    tx.status = "EXPIRED"
                    expired_count += 1
            if expired_count > 0:
                await session.commit()
                summary.expired_vietqr_transactions += expired_count

    async def _retry_pending_stripe_cancels(self, summary: SweepSummary) -> None:
        """Retry cancelling Stripe subscriptions replaced by a VietQR payment (FR-502).

        Until the cancel succeeds Stripe can still charge the Host's card, so every run
        retries the remaining ones; each failure is logged at ERROR by the helper.
        """
        async with self.session_factory() as session:
            wallet_repo = WalletRepository(session=session)
            rows = await wallet_repo.list_vietqr_transactions_pending_stripe_cancel(
                PENDING_STRIPE_CANCEL_KEY
            )
            for tx in rows:
                if await cancel_replaced_stripe_subscription(
                    tx=tx, session=session, stripe_client=self.stripe_client
                ):
                    summary.stripe_cancels_retried += 1
            await session.commit()

    async def _recover_usage_journals(self, current_time: datetime, summary: SweepSummary) -> None:
        """Step 5: flush usage journals no live session or room transition has recovered.

        A live session's journal may be claimed here too; the claim protocol makes that an
        early flush, never a double charge, and the session drops the claimed batches.
        """
        if self.redis is None:
            return
        ended_since = current_time - timedelta(seconds=USAGE_JOURNAL_TTL_SECONDS)
        async with self.session_factory() as session:
            rooms = await RoomRepository(session).list_room_hosts_open_or_ended_since(ended_since)
            try:
                pricing = await resolve_active_billing_config(
                    self.redis, AdminRepository(session=session)
                )
            except Exception as exc:
                logger.warning("Failed to resolve active billing config during sweep: %s", exc)
                pricing = get_settings().billing
        journal = UsageJournal(self.redis)
        for room_id, host_id in rooms:
            try:
                if not await journal.has_unflushed(host_id, room_id):
                    continue
                result = await flush_usage_journal(
                    journal,
                    self.session_factory,
                    host_id=host_id,
                    room_id=room_id,
                    pricing=pricing,
                    cap_to_balance=True,
                )
            except Exception as exc:
                # One room's failure must not stop the others; its journal stays for next time.
                logger.warning("Sweeping usage journal of room %s failed: %s", room_id, exc)
                continue
            if result.claims:
                summary.recovered_usage_journals += 1

    async def _purge_expired_transcripts(
        self,
        current_time: datetime,
        summary: SweepSummary,
    ) -> None:
        """Delete expired transcript/summary S3 packages and mark rows DELETED."""
        async with self.session_factory() as session:
            room_ids = await RoomRepository(session).list_expired_transcript_room_ids(
                current_time, limit=EXPIRED_TRANSCRIPT_BATCH
            )
        for room_id in room_ids:
            try:
                async with self.session_factory() as session:
                    row = (
                        await session.execute(
                            select(RoomTranscript).where(RoomTranscript.room_id == room_id)
                        )
                    ).scalar_one_or_none()
                    if row is None or row.export_status == "DELETED":
                        continue
                    if row.expires_at is None or ensure_utc(row.expires_at) > current_time:
                        continue
                    await TranscriptRetentionService(session, self.s3, self.redis).purge(
                        room_id, summary_s3_key=row.summary_s3_key
                    )
                    await session.commit()
                    summary.expired_transcripts_deleted += 1
            except Exception as exc:
                logger.warning("Purging expired transcript for room %s failed: %s", room_id, exc)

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
