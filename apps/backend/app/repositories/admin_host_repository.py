"""Repository for System Admin Host 360°, Room Rescue, and Anti-Abuse queries (FR-605)."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.plan import Plan, Subscription
from app.models.room import Room, TranscriptShareLink
from app.models.user import DeletedAccountRecord, User, UserProfile
from app.models.wallet import PaymentTransaction, WalletPromoGrant


class AdminHostRepository:
    """Read and helper write queries for Admin Host 360° & Anti-Abuse operations."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    @staticmethod
    def _escape_like(term: str) -> str:
        return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")

    async def list_hosts(
        self,
        *,
        search: str | None = None,
        plan_code: str | None = None,
        status: str | None = None,
        skip: int = 0,
        limit: int = 20,
    ) -> tuple[list[User], int]:
        """Return paginated host/admin users matching optional search, plan, and status."""
        base_stmt = select(User)
        count_stmt = select(func.count(User.id))

        cleaned_search = (search or "").strip()
        if cleaned_search:
            pattern = f"%{self._escape_like(cleaned_search)}%"
            base_stmt = base_stmt.outerjoin(UserProfile, UserProfile.user_id == User.id)
            count_stmt = count_stmt.outerjoin(UserProfile, UserProfile.user_id == User.id)
            search_filter = or_(
                User.email.ilike(pattern, escape="\\"),
                User.id.ilike(pattern, escape="\\"),
                UserProfile.full_name.ilike(pattern, escape="\\"),
            )
            base_stmt = base_stmt.where(search_filter)
            count_stmt = count_stmt.where(search_filter)

        cleaned_plan = (plan_code or "").strip().upper()
        if cleaned_plan:
            base_stmt = base_stmt.join(Subscription, Subscription.host_id == User.id).join(
                Plan, Plan.id == Subscription.plan_id
            )
            count_stmt = count_stmt.join(Subscription, Subscription.host_id == User.id).join(
                Plan, Plan.id == Subscription.plan_id
            )
            base_stmt = base_stmt.where(Plan.code == cleaned_plan)
            count_stmt = count_stmt.where(Plan.code == cleaned_plan)

        cleaned_status = (status or "").strip().upper()
        if cleaned_status:
            base_stmt = base_stmt.where(User.status == cleaned_status)
            count_stmt = count_stmt.where(User.status == cleaned_status)

        total = int((await self.session.execute(count_stmt)).scalar() or 0)
        items_stmt = (
            base_stmt.options(
                selectinload(User.profile),
                selectinload(User.wallet),
                selectinload(User.subscription),
            )
            .order_by(User.created_at.desc())
            .offset(skip)
            .limit(limit)
        )
        items = list((await self.session.execute(items_stmt)).scalars().all())
        return items, total

    async def get_host_360(self, host_id: str) -> User | None:
        """Load a user with profile, wallet, and subscription for 360° inspection."""
        stmt = (
            select(User)
            .where(User.id == host_id)
            .options(
                selectinload(User.profile),
                selectinload(User.wallet),
                selectinload(User.subscription),
            )
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def list_host_promo_grants(
        self,
        host_id: str,
        *,
        limit: int = 20,
    ) -> list[WalletPromoGrant]:
        """Return recent promo grants for a host, newest created first."""
        stmt = (
            select(WalletPromoGrant)
            .where(WalletPromoGrant.host_id == host_id)
            .order_by(WalletPromoGrant.created_at.desc())
            .limit(limit)
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def list_host_recent_transactions(
        self,
        host_id: str,
        *,
        limit: int = 20,
    ) -> list[PaymentTransaction]:
        """Return recent payment transactions for a host."""
        stmt = (
            select(PaymentTransaction)
            .where(PaymentTransaction.host_id == host_id)
            .order_by(PaymentTransaction.created_at.desc())
            .limit(limit)
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def list_host_recent_rooms_with_details(
        self,
        host_id: str,
        *,
        limit: int = 20,
    ) -> list[Room]:
        """Return recent rooms for a host with transcript and share links eager-loaded."""
        stmt = (
            select(Room)
            .where(Room.host_id == host_id)
            .options(
                selectinload(Room.transcripts),
                selectinload(Room.share_links),
            )
            .order_by(Room.created_at.desc())
            .limit(limit)
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def list_host_open_rooms(self, host_id: str) -> list[Room]:
        """Return ACTIVE or PAUSED rooms owned by a host."""
        stmt = (
            select(Room)
            .where(Room.host_id == host_id, Room.status.in_(("ACTIVE", "PAUSED")))
            .order_by(Room.created_at.desc())
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def get_share_link_by_id(self, link_id: uuid.UUID) -> TranscriptShareLink | None:
        """Fetch a transcript share link by primary key."""
        stmt = select(TranscriptShareLink).where(TranscriptShareLink.id == link_id)
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def list_deleted_cooldowns(
        self,
        *,
        email_hash: str | None = None,
        active_only: bool = True,
        now: datetime,
        skip: int = 0,
        limit: int = 20,
    ) -> tuple[list[DeletedAccountRecord], int]:
        """List deleted account cooldown records with optional email-hash & active filter."""
        base_stmt = select(DeletedAccountRecord)
        count_stmt = select(func.count(DeletedAccountRecord.id))

        if email_hash:
            base_stmt = base_stmt.where(DeletedAccountRecord.email_hash == email_hash)
            count_stmt = count_stmt.where(DeletedAccountRecord.email_hash == email_hash)

        if active_only:
            base_stmt = base_stmt.where(DeletedAccountRecord.re_register_allowed_at > now)
            count_stmt = count_stmt.where(DeletedAccountRecord.re_register_allowed_at > now)

        total = int((await self.session.execute(count_stmt)).scalar() or 0)
        items_stmt = (
            base_stmt.order_by(DeletedAccountRecord.deleted_at.desc())
            .offset(skip)
            .limit(limit)
        )
        items = list((await self.session.execute(items_stmt)).scalars().all())
        return items, total

    async def get_deleted_cooldown_by_id(
        self,
        record_id: uuid.UUID,
    ) -> DeletedAccountRecord | None:
        """Fetch a deleted account cooldown record by ID."""
        stmt = select(DeletedAccountRecord).where(DeletedAccountRecord.id == record_id)
        return (await self.session.execute(stmt)).scalar_one_or_none()
