"""Room, RoomTranscript, and UsageLedger Async Repository.

Provides data access methods for Room sessions, compiled Transcripts, and Usage Ledgers.
"""

from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.room import Room, RoomTranscript, UsageLedger
from app.repositories.base import BaseRepository

OPEN_ROOM_STATUSES: tuple[str, ...] = ("IDLE", "ACTIVE", "PAUSED")


class RoomRepository(BaseRepository[Room]):
    """Repository handling Room lifecycle, transcripts, and micro-billing ledger queries."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session=session, model_cls=Room)

    async def get_by_room_code(self, room_code: str) -> Room | None:
        """Fetch a room by its human-friendly share code (e.g., '849-201')."""
        stmt = select(Room).where(Room.room_code == room_code)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_by_host(
        self,
        host_id: str,
        skip: int = 0,
        limit: int = 50,
        status: str | None = None,
    ) -> Sequence[Room]:
        """Fetch rooms created by a specific host ordered by creation time descending."""
        stmt = select(Room).where(Room.host_id == host_id)
        if status:
            stmt = stmt.where(Room.status == status)
        stmt = stmt.order_by(Room.created_at.desc()).offset(skip).limit(limit)
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def count_by_host(self, host_id: str, status: str | None = None) -> int:
        """Count total rooms owned by a host, optionally filtered by status."""
        stmt = select(func.count(Room.id)).where(Room.host_id == host_id)
        if status:
            stmt = stmt.where(Room.status == status)
        result = await self.session.execute(stmt)
        return int(result.scalar_one() or 0)

    async def count_open_rooms_by_host(self, host_id: str) -> int:
        """Count currently open (IDLE, ACTIVE, PAUSED) rooms for concurrent limit enforcement."""
        stmt = select(func.count(Room.id)).where(
            Room.host_id == host_id,
            Room.status.in_(OPEN_ROOM_STATUSES),
        )
        result = await self.session.execute(stmt)
        return int(result.scalar_one() or 0)

    async def has_active_rooms(self, host_id: str) -> bool:
        """Return True if the host currently owns at least one ACTIVE or PAUSED room."""
        stmt = (
            select(Room.id)
            .where(Room.host_id == host_id, Room.status.in_(("ACTIVE", "PAUSED")))
            .limit(1)
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none() is not None

    async def update_status(
        self,
        room_id: str,
        status: str,
        ended_at: datetime | None = None,
    ) -> Room | None:
        """Update active status of a room (e.g. ACTIVE, CLOSED)."""
        values: dict[str, str | datetime] = {"status": status}
        if ended_at is not None:
            values["ended_at"] = ended_at

        stmt = update(Room).where(Room.id == room_id).values(**values).returning(Room)
        result = await self.session.execute(stmt)
        updated = result.scalar_one_or_none()
        if updated:
            await self.session.flush()
        return updated

    async def get_transcript_by_room_id(self, room_id: str) -> RoomTranscript | None:
        """Fetch compiled transcript metadata record for a room."""
        stmt = select(RoomTranscript).where(RoomTranscript.room_id == room_id)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def save_transcript(self, transcript: RoomTranscript) -> RoomTranscript:
        """Persist or merge room transcript artifact metadata."""
        merged = await self.session.merge(transcript)
        await self.session.flush()
        return merged

    async def lock_for_update(self, room_id: str) -> None:
        """Row-lock the room until the transaction ends.

        Serializes writers of one room's billing rows (usage_ledger interval_index, the
        ROOM_USAGE credit_ledger summary) so a read-then-write never races another session.
        FOR NO KEY UPDATE (what an UPDATE of the row takes) still serializes those writers but,
        unlike FOR UPDATE, does not block inserts of rows referencing the room by foreign key.
        """
        stmt = select(Room.id).where(Room.id == room_id).with_for_update(key_share=True)
        await self.session.execute(stmt)

    async def get_by_id_for_update(self, room_id: str) -> Room | None:
        """Fetch a Room row with a FOR NO KEY UPDATE lock until the transaction ends.

        Serializes concurrent state transitions (e.g. PAUSE vs END_ROOM) without blocking
        foreign-key inserts into child tables such as usage_ledger.
        """
        stmt = (
            select(Room)
            .where(Room.id == room_id)
            .with_for_update(key_share=True)
            .execution_options(populate_existing=True)
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def record_usage_ledger(self, ledger: UsageLedger) -> UsageLedger:
        """Record 10-second micro-billing ledger entry."""
        self.session.add(ledger)
        await self.session.flush()
        await self.session.refresh(ledger)
        return ledger

    async def list_usage_ledgers(self, room_id: str) -> Sequence[UsageLedger]:
        """List all 10-second micro-billing ledger entries for a room."""
        stmt = (
            select(UsageLedger)
            .where(UsageLedger.room_id == room_id)
            .order_by(UsageLedger.interval_index.asc())
        )
        result = await self.session.execute(stmt)
        return result.scalars().all()
