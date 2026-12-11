"""Repository queries for System Admin Live Operations & Audit Logs (ADM-06 / FR-609)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.admin import AdminAuditLog
from app.models.room import Room, RoomTranscript
from app.models.user import User


def _escape_like(term: str) -> str:
    """Escape SQL LIKE wildcard characters (\\, %, _) for literal substring matching."""
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class AdminOperationsRepository:
    """Data-access layer for live rooms, failed transcript exports, and audit logs."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def list_active_rooms(
        self,
        *,
        q: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[tuple[Room, User]], int]:
        """Return paginated ACTIVE rooms joined with their host User."""
        filters: list[Any] = [Room.status == "ACTIVE"]
        if q and q.strip():
            escaped = _escape_like(q.strip())
            term = f"%{escaped}%"
            filters.append(
                or_(
                    Room.room_code.ilike(term, escape="\\"),
                    Room.title.ilike(term, escape="\\"),
                    User.email.ilike(term, escape="\\"),
                    Room.id.ilike(term, escape="\\"),
                )
            )

        count_stmt = (
            select(func.count(Room.id))
            .select_from(Room)
            .join(User, Room.host_id == User.id)
            .where(*filters)
        )
        total = int((await self.session.execute(count_stmt)).scalar_one() or 0)

        rows_stmt = (
            select(Room, User)
            .join(User, Room.host_id == User.id)
            .where(*filters)
            .order_by(Room.started_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        rows = [(r[0], r[1]) for r in (await self.session.execute(rows_stmt)).all()]
        return rows, total

    async def count_active_rooms(self) -> int:
        """Count currently ACTIVE rooms."""
        stmt = select(func.count(Room.id)).where(Room.status == "ACTIVE")
        return int((await self.session.execute(stmt)).scalar_one() or 0)

    async def get_room_with_host(self, room_id: str) -> tuple[Room, User] | None:
        """Fetch a room by id or room_code joined with its host User."""
        cleaned = room_id.strip()
        stmt = (
            select(Room, User)
            .join(User, Room.host_id == User.id)
            .where(or_(Room.id == cleaned, Room.room_code == cleaned.upper()))
        )
        row = (await self.session.execute(stmt)).first()
        if row is None:
            return None
        return row[0], row[1]

    async def count_failed_transcript_exports(self) -> int:
        """Count RoomTranscript rows currently stuck in FAILED export_status."""
        stmt = select(func.count(RoomTranscript.id)).where(
            RoomTranscript.export_status == "FAILED"
        )
        return int((await self.session.execute(stmt)).scalar_one() or 0)

    def _build_audit_filters(
        self,
        *,
        admin_id: str | None = None,
        action: str | None = None,
        target_type: str | None = None,
        q: str | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
    ) -> list[Any]:
        filters: list[Any] = []
        if admin_id and admin_id.strip():
            filters.append(AdminAuditLog.admin_id == admin_id.strip())
        if action and action.strip():
            filters.append(AdminAuditLog.action == action.strip().upper())
        if target_type and target_type.strip():
            filters.append(AdminAuditLog.target_type == target_type.strip().upper())
        if q and q.strip():
            escaped = _escape_like(q.strip())
            term = f"%{escaped}%"
            filters.append(
                or_(
                    AdminAuditLog.action.ilike(term, escape="\\"),
                    AdminAuditLog.target_type.ilike(term, escape="\\"),
                    AdminAuditLog.target_id.ilike(term, escape="\\"),
                    AdminAuditLog.reason.ilike(term, escape="\\"),
                    User.email.ilike(term, escape="\\"),
                )
            )
        if date_from is not None:
            filters.append(AdminAuditLog.created_at >= date_from)
        if date_to is not None:
            filters.append(AdminAuditLog.created_at <= date_to)
        return filters

    async def list_audit_logs(
        self,
        *,
        admin_id: str | None = None,
        action: str | None = None,
        target_type: str | None = None,
        q: str | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[tuple[AdminAuditLog, User | None]], int]:
        """Return paginated immutable admin audit logs with optional admin email."""
        filters = self._build_audit_filters(
            admin_id=admin_id,
            action=action,
            target_type=target_type,
            q=q,
            date_from=date_from,
            date_to=date_to,
        )
        count_stmt = (
            select(func.count(AdminAuditLog.id))
            .select_from(AdminAuditLog)
            .outerjoin(User, AdminAuditLog.admin_id == User.id)
        )
        if filters:
            count_stmt = count_stmt.where(*filters)
        total = int((await self.session.execute(count_stmt)).scalar_one() or 0)

        rows_stmt = (
            select(AdminAuditLog, User)
            .outerjoin(User, AdminAuditLog.admin_id == User.id)
        )
        if filters:
            rows_stmt = rows_stmt.where(*filters)
        rows_stmt = (
            rows_stmt.order_by(AdminAuditLog.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        rows: list[tuple[AdminAuditLog, User | None]] = [
            (r[0], r[1]) for r in (await self.session.execute(rows_stmt)).all()
        ]
        return rows, total

    async def list_audit_logs_for_export(
        self,
        *,
        admin_id: str | None = None,
        action: str | None = None,
        target_type: str | None = None,
        q: str | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        limit: int = 5000,
    ) -> list[tuple[AdminAuditLog, User | None]]:
        """Return filtered audit logs up to `limit` for CSV compliance export."""
        filters = self._build_audit_filters(
            admin_id=admin_id,
            action=action,
            target_type=target_type,
            q=q,
            date_from=date_from,
            date_to=date_to,
        )
        stmt = select(AdminAuditLog, User).outerjoin(User, AdminAuditLog.admin_id == User.id)
        if filters:
            stmt = stmt.where(*filters)
        stmt = stmt.order_by(AdminAuditLog.created_at.desc()).limit(limit)
        return [(r[0], r[1]) for r in (await self.session.execute(stmt)).all()]
