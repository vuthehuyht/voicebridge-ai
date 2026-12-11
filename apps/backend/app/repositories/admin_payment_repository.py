"""Repository queries for System Admin Payment Reconciliation & Refunds (ADM-04 / FR-607)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User, UserProfile
from app.models.wallet import PaymentTransaction


class AdminPaymentRepository:
    """Data-access layer for platform-wide payment transactions & atomic row locking."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    def _build_filters(
        self,
        *,
        provider: str | None = None,
        status: str | None = None,
        tx_type: str | None = None,
        q: str | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
    ) -> list[Any]:
        filters: list[Any] = []
        if provider and provider.strip():
            filters.append(PaymentTransaction.provider == provider.strip().upper())
        if status and status.strip():
            filters.append(PaymentTransaction.status == status.strip().upper())
        if tx_type and tx_type.strip():
            filters.append(PaymentTransaction.type == tx_type.strip().upper())
        if q and q.strip():
            term = f"%{q.strip()}%"
            filters.append(
                or_(
                    PaymentTransaction.transaction_id.ilike(term),
                    User.email.ilike(term),
                    UserProfile.full_name.ilike(term),
                    User.id.ilike(term),
                )
            )
        if date_from is not None:
            filters.append(PaymentTransaction.created_at >= date_from)
        if date_to is not None:
            filters.append(PaymentTransaction.created_at <= date_to)
        return filters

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
    ) -> tuple[list[tuple[PaymentTransaction, User, UserProfile | None]], int]:
        """Return paginated platform transactions joined with host user and VAT profile."""
        filters = self._build_filters(
            provider=provider,
            status=status,
            tx_type=tx_type,
            q=q,
            date_from=date_from,
            date_to=date_to,
        )

        count_stmt = (
            select(func.count(PaymentTransaction.id))
            .select_from(PaymentTransaction)
            .join(User, PaymentTransaction.host_id == User.id)
            .outerjoin(UserProfile, UserProfile.user_id == User.id)
        )
        if filters:
            count_stmt = count_stmt.where(*filters)
        total = int((await self.session.execute(count_stmt)).scalar_one() or 0)

        rows_stmt = (
            select(PaymentTransaction, User, UserProfile)
            .join(User, PaymentTransaction.host_id == User.id)
            .outerjoin(UserProfile, UserProfile.user_id == User.id)
        )
        if filters:
            rows_stmt = rows_stmt.where(*filters)
        rows_stmt = (
            rows_stmt.order_by(PaymentTransaction.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        rows: list[tuple[PaymentTransaction, User, UserProfile | None]] = [
            (r[0], r[1], r[2]) for r in (await self.session.execute(rows_stmt)).all()
        ]
        return rows, total

    async def list_transactions_for_export(
        self,
        *,
        provider: str | None = None,
        status: str | None = None,
        tx_type: str | None = None,
        q: str | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        limit: int = 5000,
    ) -> list[tuple[PaymentTransaction, User, UserProfile | None]]:
        """Return filtered transactions up to `limit` for accounting/VAT CSV export."""
        filters = self._build_filters(
            provider=provider,
            status=status,
            tx_type=tx_type,
            q=q,
            date_from=date_from,
            date_to=date_to,
        )
        stmt = (
            select(PaymentTransaction, User, UserProfile)
            .join(User, PaymentTransaction.host_id == User.id)
            .outerjoin(UserProfile, UserProfile.user_id == User.id)
        )
        if filters:
            stmt = stmt.where(*filters)
        stmt = stmt.order_by(PaymentTransaction.created_at.desc()).limit(limit)
        return [(r[0], r[1], r[2]) for r in (await self.session.execute(stmt)).all()]

    async def get_transaction_for_update(self, tx_id: str) -> PaymentTransaction | None:
        """Lock and fetch a PaymentTransaction by UUID id or string transaction_id."""
        cleaned = tx_id.strip()
        try:
            parsed_uuid = uuid.UUID(cleaned)
        except ValueError:
            parsed_uuid = None

        if parsed_uuid is not None:
            stmt = (
                select(PaymentTransaction)
                .where(PaymentTransaction.id == parsed_uuid)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
            tx = (await self.session.execute(stmt)).scalar_one_or_none()
            if tx is not None:
                return tx

        fallback_stmt = (
            select(PaymentTransaction)
            .where(PaymentTransaction.transaction_id == cleaned)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        return (await self.session.execute(fallback_stmt)).scalar_one_or_none()

    async def get_transaction_with_host(
        self, tx_pk: uuid.UUID
    ) -> tuple[PaymentTransaction, User, UserProfile | None] | None:
        """Fetch a PaymentTransaction joined with User and optional UserProfile."""
        stmt = (
            select(PaymentTransaction, User, UserProfile)
            .join(User, PaymentTransaction.host_id == User.id)
            .outerjoin(UserProfile, UserProfile.user_id == User.id)
            .where(PaymentTransaction.id == tx_pk)
        )
        row = (await self.session.execute(stmt)).first()
        if row is None:
            return None
        return row[0], row[1], row[2]
