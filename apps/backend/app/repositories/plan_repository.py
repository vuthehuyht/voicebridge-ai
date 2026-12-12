"""Plan, Subscription, CreditPack, and CreditLedger Async Repository."""

import uuid
from collections.abc import Sequence
from datetime import datetime, timedelta

from sqlalchemy import Select, and_, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.plan import CreditLedger, CreditPack, Plan, Subscription
from app.models.wallet import Wallet
from app.repositories.base import BaseRepository
from app.schemas.entitlements import DEFAULT_CREDIT_PACKS_SEED, DEFAULT_PLANS_SEED
from app.utils.time import ensure_utc


def subscription_change_lock_stmt(host_id: str) -> Select[tuple[None]]:
    """Transaction-scoped PostgreSQL advisory lock keyed by host for Host plan changes."""
    key = func.hashtextextended(f"subscription_change:{host_id}", 0)
    return select(func.pg_advisory_xact_lock(key))


class PlanRepository(BaseRepository[Plan]):
    """Data access layer for fixed plans, credit packs, subscriptions, and credit ledger."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session=session, model_cls=Plan)

    async def seed_default_catalog(self) -> None:
        """Idempotently seed the 4 fixed plans and 3 credit packs if missing."""
        for plan_data in DEFAULT_PLANS_SEED:
            existing = await self.get_plan_by_code(plan_data["code"])
            if existing is None:
                try:
                    async with self.session.begin_nested():
                        self.session.add(
                            Plan(
                                code=plan_data["code"],
                                name=plan_data["name"],
                                price_usd=plan_data["price_usd"],
                                monthly_credits=plan_data["monthly_credits"],
                                topup_bonus_pct=plan_data["topup_bonus_pct"],
                                entitlements=dict(plan_data["entitlements"]),
                                is_active=True,
                                sort_order=plan_data["sort_order"],
                            )
                        )
                        await self.session.flush()
                except IntegrityError:
                    pass

        for pack_data in DEFAULT_CREDIT_PACKS_SEED:
            existing_pack = await self.get_credit_pack_by_code(pack_data["code"])
            if existing_pack is None:
                try:
                    async with self.session.begin_nested():
                        self.session.add(
                            CreditPack(
                                code=pack_data["code"],
                                name=pack_data["name"],
                                price_usd=pack_data["price_usd"],
                                base_credits=pack_data["base_credits"],
                                is_active=True,
                                sort_order=pack_data["sort_order"],
                            )
                        )
                        await self.session.flush()
                except IntegrityError:
                    pass

    async def list_active_plans(self) -> Sequence[Plan]:
        """Return all active subscription plans ordered by sort_order."""
        stmt = select(Plan).where(Plan.is_active.is_(True)).order_by(Plan.sort_order.asc())
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def list_all_plans(self) -> Sequence[Plan]:
        """Return all subscription plans (active and inactive) ordered by sort_order."""
        stmt = select(Plan).order_by(Plan.sort_order.asc())
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def get_plan_by_code(self, code: str) -> Plan | None:
        """Look up a plan by its normalized uppercase code (FREE, PRO, BUSINESS, ENTERPRISE)."""
        stmt = select(Plan).where(Plan.code == code.strip().upper())
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_plan_by_id(self, plan_id: uuid.UUID) -> Plan | None:
        """Look up a plan by primary key UUID."""
        stmt = select(Plan).where(Plan.id == plan_id)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_active_credit_packs(self) -> Sequence[CreditPack]:
        """Return all active fixed top-up credit packs ordered by sort_order."""
        stmt = (
            select(CreditPack)
            .where(CreditPack.is_active.is_(True))
            .order_by(CreditPack.sort_order.asc())
        )
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def list_all_credit_packs(self) -> Sequence[CreditPack]:
        """Return all top-up credit packs (active and inactive) ordered by sort_order."""
        stmt = select(CreditPack).order_by(CreditPack.sort_order.asc())
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def get_credit_pack_by_code(self, code: str) -> CreditPack | None:
        """Look up a credit pack by its normalized uppercase code (PACK_S, PACK_M, PACK_L)."""
        stmt = select(CreditPack).where(CreditPack.code == code.strip().upper())
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def lock_subscription_changes(self, host_id: str) -> None:
        """Serialize one Host's plan changes (cancel, schedule/undo downgrade) until commit.

        Each change calls Stripe before taking the subscription row lock, so two concurrent
        changes could leave Stripe holding one request's state and the DB the other's. An
        advisory lock (not a row lock) spans the Stripe call without blocking webhooks that lock
        the subscription row. SQLite (tests) has no advisory locks and runs one writer anyway.
        """
        if self.session.get_bind().dialect.name != "postgresql":
            return
        await self.session.execute(subscription_change_lock_stmt(host_id))

    async def get_subscription_by_host_id(
        self,
        host_id: str,
        *,
        include_plan: bool = True,
        for_update: bool = False,
    ) -> Subscription | None:
        """Fetch a host's subscription, optionally eager-loading plan and scheduled_plan."""
        stmt = select(Subscription).where(Subscription.host_id == host_id)
        if for_update:
            stmt = stmt.with_for_update().execution_options(populate_existing=True)
        if include_plan:
            stmt = stmt.options(
                selectinload(Subscription.plan),
                selectinload(Subscription.scheduled_plan),
            ).execution_options(populate_existing=True)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_subscription_by_external_id(
        self,
        external_subscription_id: str,
        *,
        for_update: bool = False,
    ) -> Subscription | None:
        """Look up a subscription by its Stripe subscription ID (sub_...)."""
        stmt = (
            select(Subscription)
            .where(Subscription.external_subscription_id == external_subscription_id)
            .options(
                selectinload(Subscription.plan),
                selectinload(Subscription.scheduled_plan),
            )
        )
        if for_update:
            stmt = stmt.with_for_update().execution_options(populate_existing=True)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def mark_subscription_cancelled(self, subscription: Subscription) -> None:
        """Close a subscription for good, dropping any pending renewal or plan change.

        The Stripe id is kept so late webhooks can still be matched to the row and ignored.
        """
        subscription.status = "CANCELLED"
        subscription.past_due_since = None
        subscription.cancel_at_period_end = False
        subscription.scheduled_plan_id = None
        await self.session.flush()

    async def create_subscription(self, subscription: Subscription) -> Subscription:
        """Persist a new host subscription record."""
        self.session.add(subscription)
        await self.session.flush()
        await self.session.refresh(subscription)
        return subscription

    async def record_credit_ledger(self, entry: CreditLedger) -> CreditLedger:
        """Append an immutable credit ledger entry."""
        self.session.add(entry)
        await self.session.flush()
        await self.session.refresh(entry)
        return entry

    async def list_credit_ledger(
        self,
        host_id: str,
        *,
        skip: int = 0,
        limit: int = 50,
    ) -> Sequence[CreditLedger]:
        """List immutable credit ledger entries for a host ordered newest-first."""
        stmt = (
            select(CreditLedger)
            .where(CreditLedger.host_id == host_id)
            .order_by(CreditLedger.created_at.desc())
            .offset(skip)
            .limit(limit)
        )
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def list_credit_ledger_paginated(
        self,
        host_id: str,
        *,
        event_type: str | None = None,
        start_date: datetime | None = None,
        end_date: datetime | None = None,
        skip: int = 0,
        limit: int = 20,
    ) -> tuple[Sequence[CreditLedger], int]:
        """Fetch filtered, paginated credit_ledger rows with total count."""
        conditions = [CreditLedger.host_id == host_id]
        if event_type:
            conditions.append(CreditLedger.event_type == event_type.strip().upper())
        if start_date is not None:
            conditions.append(CreditLedger.created_at >= ensure_utc(start_date))
        if end_date is not None:
            conditions.append(CreditLedger.created_at <= ensure_utc(end_date))

        count_stmt = select(func.count(CreditLedger.id)).where(*conditions)
        total = int((await self.session.execute(count_stmt)).scalar_one() or 0)

        stmt = (
            select(CreditLedger)
            .where(*conditions)
            .order_by(CreditLedger.created_at.desc())
            .offset(skip)
            .limit(limit)
        )
        result = await self.session.execute(stmt)
        return result.scalars().all(), total

    async def list_expirable_subscriptions(self, now: datetime) -> Sequence[Subscription]:
        """Find paid ACTIVE subscriptions whose period ended and must downgrade/expire.

        Covers subscriptions with cancel_at_period_end=True or non-auto-renewing VIETQR plans.
        """
        stmt = (
            select(Subscription)
            .join(Plan, Subscription.plan_id == Plan.id)
            .where(
                Subscription.status == "ACTIVE",
                Plan.code != "FREE",
                Subscription.current_period_end.is_not(None),
                Subscription.current_period_end <= now,
                or_(
                    Subscription.cancel_at_period_end.is_(True),
                    Subscription.payment_provider == "VIETQR",
                ),
            )
            .options(
                selectinload(Subscription.plan),
                selectinload(Subscription.scheduled_plan),
            )
        )
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def list_expirable_subscription_host_ids(self, now: datetime) -> list[str]:
        """Return host IDs of paid ACTIVE subscriptions whose cycle ended (cancel or VIETQR)."""
        stmt = (
            select(Subscription.host_id)
            .join(Plan, Subscription.plan_id == Plan.id)
            .where(
                Subscription.status == "ACTIVE",
                Plan.code != "FREE",
                Subscription.current_period_end.is_not(None),
                Subscription.current_period_end <= now,
                or_(
                    Subscription.cancel_at_period_end.is_(True),
                    Subscription.payment_provider == "VIETQR",
                ),
            )
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def list_vietqr_host_ids_due_cycle_grant(self, now: datetime) -> list[str]:
        """Host IDs of prepaid VietQR plans whose plan credits expired before the period end.

        An early renewal extends ``current_period_end`` without granting credits; the next
        cycle's credits are due once ``wallets.plan_credits_expires_at`` passes.
        """
        stmt = (
            select(Subscription.host_id)
            .join(Plan, Subscription.plan_id == Plan.id)
            .join(Wallet, Wallet.host_id == Subscription.host_id)
            .where(
                Subscription.status == "ACTIVE",
                Subscription.payment_provider == "VIETQR",
                Plan.code != "FREE",
                Subscription.current_period_end.is_not(None),
                Subscription.current_period_end > now,
                Wallet.plan_credits_expires_at.is_not(None),
                Wallet.plan_credits_expires_at <= now,
            )
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def list_past_due_host_ids_exceeding_grace(self, cutoff: datetime) -> list[str]:
        """Return host IDs of Stripe PAST_DUE subscriptions exceeding the 3-day Grace Period."""
        stmt = (
            select(Subscription.host_id)
            .join(Plan, Subscription.plan_id == Plan.id)
            .where(
                Subscription.status == "PAST_DUE",
                Plan.code != "FREE",
                Subscription.past_due_since.is_not(None),
                Subscription.past_due_since <= cutoff,
            )
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def list_past_due_subscriptions_exceeding_grace(
        self, cutoff: datetime
    ) -> Sequence[Subscription]:
        """Find Stripe PAST_DUE subscriptions that have exceeded the 3-day Grace Period."""
        stmt = (
            select(Subscription)
            .join(Plan, Subscription.plan_id == Plan.id)
            .where(
                Subscription.status == "PAST_DUE",
                Plan.code != "FREE",
                Subscription.past_due_since.is_not(None),
                Subscription.past_due_since <= cutoff,
            )
            .options(
                selectinload(Subscription.plan),
                selectinload(Subscription.host),
            )
        )
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def list_vietqr_renewal_candidates(
        self,
        now: datetime,
        *,
        max_days: int = 7,
    ) -> Sequence[Subscription]:
        """Find active paid VIETQR subscriptions expiring within max_days (T-7/T-3/T-1)."""
        upper_bound = now + timedelta(days=max_days)
        stmt = (
            select(Subscription)
            .join(Plan, Subscription.plan_id == Plan.id)
            .where(
                and_(
                    Subscription.status == "ACTIVE",
                    Subscription.payment_provider == "VIETQR",
                    Subscription.cancel_at_period_end.is_(False),
                    Plan.code != "FREE",
                    Subscription.current_period_end.is_not(None),
                    Subscription.current_period_end > now,
                    Subscription.current_period_end <= upper_bound,
                )
            )
            .options(
                selectinload(Subscription.plan),
                selectinload(Subscription.host),
            )
        )
        result = await self.session.execute(stmt)
        return result.scalars().all()
