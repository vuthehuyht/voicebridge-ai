"""Repository for System Admin Portal queries, pricing configs, and audit logs."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy import case, desc, func, or_, select, text, union, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.admin import AdminAuditLog, PricingConfig
from app.models.plan import CreditLedger
from app.models.room import Room, RoomTranscript, UsageLedger
from app.models.user import User
from app.models.wallet import PaymentTransaction


class AdminRepository:
    """Async PostgreSQL data access for Admin foundation and executive analytics."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_active_pricing_config(self) -> PricingConfig | None:
        """Return the currently active pricing configuration row, if any."""
        stmt = select(PricingConfig).where(PricingConfig.is_active.is_(True)).limit(1)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_pricing_configs(self, *, limit: int = 20) -> list[PricingConfig]:
        """List pricing configuration versions newest-first."""
        stmt = select(PricingConfig).order_by(desc(PricingConfig.version)).limit(limit)
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def lock_pricing_config_updates(self) -> None:
        """Serialize concurrent PricingConfig version rollovers via PG advisory lock."""
        if self.session.get_bind().dialect.name != "postgresql":
            return
        await self.session.execute(
            text("SELECT pg_advisory_xact_lock(:key)").bindparams(key=72617465001)
        )

    async def get_max_pricing_version(self) -> int:
        """Return highest pricing_configs.version or 0 if empty."""
        stmt = select(func.coalesce(func.max(PricingConfig.version), 0))
        return int((await self.session.execute(stmt)).scalar_one() or 0)

    async def deactivate_active_pricing_configs(self) -> None:
        """Mark any active PricingConfig row inactive before inserting the next version."""
        stmt = (
            update(PricingConfig)
            .where(PricingConfig.is_active.is_(True))
            .values(is_active=False)
        )
        await self.session.execute(stmt)
        await self.session.flush()

    async def create_pricing_config(self, config: PricingConfig) -> PricingConfig:
        """Persist a new PricingConfig version in the active transaction."""
        self.session.add(config)
        await self.session.flush()
        return config

    async def append_audit_log(self, entry: AdminAuditLog) -> AdminAuditLog:
        """Persist a new immutable AdminAuditLog entry in the active transaction."""
        self.session.add(entry)
        await self.session.flush()
        return entry

    async def list_audit_logs(
        self,
        *,
        admin_id: str | None = None,
        action: str | None = None,
        target_type: str | None = None,
        start_date: datetime | None = None,
        end_date: datetime | None = None,
        skip: int = 0,
        limit: int = 50,
    ) -> tuple[list[AdminAuditLog], int]:
        """Return filtered audit log entries newest-first along with total count."""
        filters = []
        if admin_id:
            filters.append(AdminAuditLog.admin_id == admin_id)
        if action:
            filters.append(AdminAuditLog.action == action)
        if target_type:
            filters.append(AdminAuditLog.target_type == target_type)
        if start_date is not None:
            filters.append(AdminAuditLog.created_at >= start_date)
        if end_date is not None:
            filters.append(AdminAuditLog.created_at < end_date)

        count_stmt = select(func.count(AdminAuditLog.id)).where(*filters)
        total = int((await self.session.execute(count_stmt)).scalar_one() or 0)

        rows_stmt = (
            select(AdminAuditLog)
            .where(*filters)
            .order_by(desc(AdminAuditLog.created_at))
            .offset(skip)
            .limit(limit)
        )
        rows = list((await self.session.execute(rows_stmt)).scalars().all())
        return rows, total

    async def list_succeeded_payment_transactions(
        self, start: datetime, end: datetime
    ) -> list[PaymentTransaction]:
        """Fetch succeeded revenue-bearing payment transactions in `[start, end)`."""
        event_ts = func.coalesce(PaymentTransaction.completed_at, PaymentTransaction.created_at)
        stmt = (
            select(PaymentTransaction)
            .where(
                PaymentTransaction.status == "SUCCEEDED",
                PaymentTransaction.type.in_(("SUBSCRIPTION", "TOP_UP", "AUTO_TOP_UP", "REFUND")),
                event_ts >= start,
                event_ts < end,
            )
            .order_by(event_ts)
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def aggregate_credit_ledger(
        self, start: datetime, end: datetime
    ) -> list[tuple[str, bool, Decimal]]:
        """Aggregate `credit_ledger` sums by `(event_type, is_positive)` in `[start, end)`."""
        is_positive = case((CreditLedger.credits_delta >= 0, True), else_=False)
        stmt = (
            select(
                CreditLedger.event_type,
                is_positive.label("is_positive"),
                func.coalesce(func.sum(CreditLedger.credits_delta), 0),
            )
            .where(
                CreditLedger.created_at >= start,
                CreditLedger.created_at < end,
            )
            .group_by(CreditLedger.event_type, is_positive)
        )
        result = await self.session.execute(stmt)
        return [
            (str(event_type), bool(pos), Decimal(str(total)))
            for event_type, pos, total in result.all()
        ]

    async def aggregate_usage_cogs(self, start: datetime, end: datetime) -> dict[str, Decimal]:
        """Sum per-component realtime AI & fan-out COGS in `[start, end)`."""
        stmt = select(
            func.coalesce(func.sum(UsageLedger.stt_cost), 0),
            func.coalesce(func.sum(UsageLedger.mt_cost), 0),
            func.coalesce(func.sum(UsageLedger.tts_cost), 0),
            func.coalesce(func.sum(UsageLedger.fanout_cost), 0),
        ).where(
            UsageLedger.created_at >= start,
            UsageLedger.created_at < end,
        )
        row = (await self.session.execute(stmt)).one()
        return {
            "stt": Decimal(str(row[0])),
            "mt": Decimal(str(row[1])),
            "tts": Decimal(str(row[2])),
            "fanout": Decimal(str(row[3])),
        }

    async def sum_summary_cogs(self, start: datetime, end: datetime) -> Decimal:
        """Sum Bedrock AI summary COGS in `[start, end)` including later-purged rows."""
        completed_ts = func.coalesce(
            RoomTranscript.summary_completed_at,
            RoomTranscript.updated_at,
        )
        stmt = select(func.coalesce(func.sum(RoomTranscript.summary_cost_usd), 0)).where(
            RoomTranscript.summary_cost_usd > 0,
            completed_ts >= start,
            completed_ts < end,
        )
        val = (await self.session.execute(stmt)).scalar_one()
        return Decimal(str(val))

    async def count_active_hosts_since(self, since: datetime, until: datetime) -> int:
        """Count distinct hosts who created/ran a room or consumed credits in `[since, until)`."""
        room_hosts = select(Room.host_id.label("host_id")).where(
            or_(
                (Room.created_at >= since) & (Room.created_at < until),
                (Room.started_at.is_not(None))
                & (Room.started_at >= since)
                & (Room.started_at < until),
            )
        )
        ledger_hosts = select(CreditLedger.host_id.label("host_id")).where(
            CreditLedger.event_type.in_(("ROOM_USAGE", "AI_SUMMARY")),
            CreditLedger.created_at >= since,
            CreditLedger.created_at < until,
        )
        combined = union(room_hosts, ledger_hosts).subquery()
        stmt = select(func.count()).select_from(combined)
        return int((await self.session.execute(stmt)).scalar_one() or 0)

    async def count_total_active_hosts(self) -> int:
        """Count active HOST accounts across the platform."""
        stmt = select(func.count(User.id)).where(
            User.role == "HOST",
            User.status == "ACTIVE",
        )
        return int((await self.session.execute(stmt)).scalar_one() or 0)
