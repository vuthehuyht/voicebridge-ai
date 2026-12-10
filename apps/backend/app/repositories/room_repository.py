"""Room, RoomTranscript, and UsageLedger Async Repository.

Provides data access methods for Room sessions, compiled Transcripts, and Usage Ledgers.
"""

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import Decimal
from typing import Literal

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.room import Room, RoomTranscript, UsageLedger
from app.repositories.base import BaseRepository

OPEN_ROOM_STATUSES: tuple[str, ...] = ("IDLE", "ACTIVE", "PAUSED")
ENDED_ROOM_STATUSES: frozenset[str] = frozenset({"ENDED", "CLOSED"})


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

    async def usage_ledger_exists_for_flush_token(self, flush_token: str) -> bool:
        """Whether the usage-journal claim `flush_token` already has its committed row."""
        stmt = select(UsageLedger.id).where(UsageLedger.flush_token == flush_token).limit(1)
        return (await self.session.execute(stmt)).first() is not None

    async def max_flushed_journal_seq(self, room_id: str, session_id: str, *, below: int) -> int:
        """Highest batch seq of billing session `session_id` a committed flush holds, under `below`.

        Rows are filtered in Python because the JSON operators differ between PostgreSQL and
        the SQLite test database; it only runs after a Redis data loss, so the scan is rare.
        """
        stmt = select(UsageLedger.journal_seqs).where(
            UsageLedger.room_id == room_id, UsageLedger.journal_seqs.is_not(None)
        )
        seqs = (await self.session.execute(stmt)).scalars().all()
        held = (int(row[session_id]) for row in seqs if row and session_id in row)
        return max((seq for seq in held if seq < below), default=0)

    async def list_room_hosts_open_or_ended_since(
        self, ended_since: datetime
    ) -> list[tuple[str, str]]:
        """(room_id, host_id) of ACTIVE/PAUSED rooms and rooms ended since `ended_since`."""
        stmt = select(Room.id, Room.host_id).where(
            or_(
                Room.status.in_(("ACTIVE", "PAUSED")),
                Room.ended_at >= ended_since,
            )
        )
        result = await self.session.execute(stmt)
        return [(str(room_id), str(host_id)) for room_id, host_id in result.all()]

    async def list_active_room_hosts(self) -> list[tuple[str, str]]:
        """(room_id, host_id) of every ACTIVE room (speaker-offline auto-PAUSE scan)."""
        stmt = select(Room.id, Room.host_id).where(Room.status == "ACTIVE")
        result = await self.session.execute(stmt)
        return [(str(room_id), str(host_id)) for room_id, host_id in result.all()]

    async def list_usage_ledgers(self, room_id: str) -> Sequence[UsageLedger]:
        """List all 10-second micro-billing ledger entries for a room."""
        stmt = (
            select(UsageLedger)
            .where(UsageLedger.room_id == room_id)
            .order_by(UsageLedger.interval_index.asc())
        )
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def list_all_room_ids_by_host(self, host_id: str) -> list[str]:
        """Return all room IDs owned by a host (including IDLE, PAUSED, ENDED, CLOSED)."""
        stmt = select(Room.id).where(Room.host_id == host_id)
        result = await self.session.execute(stmt)
        return [str(row[0]) for row in result.all()]

    async def scrub_and_close_rooms_by_host(self, host_id: str, ended_at: datetime) -> None:
        """Close any IDLE rooms and scrub PII-bearing room metadata for GDPR deletion."""
        close_stmt = (
            update(Room)
            .where(Room.host_id == host_id, Room.status == "IDLE")
            .values(status="CLOSED", ended_at=ended_at)
        )
        await self.session.execute(close_stmt)

        scrub_stmt = (
            update(Room)
            .where(Room.host_id == host_id)
            .values(
                title="Deleted Room",
                room_code=None,
                listener_passcode=None,
                host_token_hash="",
                branding_config={},
                speaker_ids=[],
            )
        )
        await self.session.execute(scrub_stmt)
        await self.session.flush()

    async def scrub_transcripts_by_room_ids(self, room_ids: Sequence[str]) -> None:
        """Clear S3 transcript/summary pointers and mark room_transcripts rows DELETED."""
        if not room_ids:
            return
        stmt = (
            update(RoomTranscript)
            .where(RoomTranscript.room_id.in_(room_ids))
            .values(
                s3_key_master=None,
                s3_key_txt=None,
                s3_key_srt=None,
                s3_key_vtt=None,
                s3_key_csv=None,
                export_status="DELETED",
                next_retry_at=None,
                export_error=None,
                summary_s3_key=None,
                summary_status="DELETED",
                summary_started_at=None,
            )
        )
        await self.session.execute(stmt)
        await self.session.flush()

    async def get_statuses(self, room_ids: Sequence[str]) -> dict[str, str]:
        """Fetch {room_id: status} for known rooms in a single query."""
        ids = list(dict.fromkeys(room_ids))
        if not ids:
            return {}
        stmt = select(Room.id, Room.status).where(Room.id.in_(ids))
        result = await self.session.execute(stmt)
        return {str(row[0]): str(row[1]) for row in result.all()}

    async def ensure_transcript_outbox(
        self,
        room_id: str,
        expires_at: datetime,
        export_formats: Sequence[str] = (),
    ) -> None:
        """Create a PENDING transcript outbox row for `room_id` if absent (caller locks room)."""
        existing = await self.session.execute(
            select(RoomTranscript.id).where(RoomTranscript.room_id == room_id)
        )
        if existing.scalar_one_or_none() is not None:
            return
        self.session.add(
            RoomTranscript(
                room_id=room_id,
                export_status="PENDING",
                expires_at=expires_at,
                export_formats=list(export_formats),
            )
        )
        await self.session.flush()

    async def list_expired_transcript_room_ids(
        self,
        now: datetime,
        *,
        limit: int,
    ) -> list[str]:
        """Return room_ids whose transcript retention expired and has not been DELETED."""
        if limit <= 0:
            return []
        stmt = (
            select(RoomTranscript.room_id)
            .where(
                RoomTranscript.expires_at.is_not(None),
                RoomTranscript.expires_at <= now,
                RoomTranscript.export_status != "DELETED",
            )
            .order_by(RoomTranscript.expires_at)
            .limit(limit)
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def lock_transcript_for_update(self, room_id: str) -> RoomTranscript | None:
        """Row-lock a room's transcript so a running export cannot mark it READY meanwhile.

        The export worker's `UPDATE ... WHERE export_status = 'PROCESSING'` waits on this lock
        and, once the purge commits, matches no row; the worker then removes what it uploaded.
        """
        stmt = (
            select(RoomTranscript)
            .where(RoomTranscript.room_id == room_id)
            .with_for_update()
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_transcript_export_status(self, transcript_id: uuid.UUID) -> str | None:
        """Current `export_status` of a transcript row, or None if it no longer exists."""
        stmt = select(RoomTranscript.export_status).where(RoomTranscript.id == transcript_id)
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def mark_transcript_deleted(self, room_id: str) -> None:
        """Mark a single room's transcript record DELETED and clear S3/retry fields."""
        await self.scrub_transcripts_by_room_ids([room_id])

    async def claim_transcript_exports(
        self,
        now: datetime,
        *,
        limit: int,
        max_attempts: int,
        stale_before: datetime,
    ) -> list[RoomTranscript]:
        """Claim up to `limit` due/stale transcript export jobs via FOR UPDATE SKIP LOCKED."""
        stmt = (
            select(RoomTranscript)
            .where(
                or_(
                    RoomTranscript.export_status == "PENDING",
                    and_(
                        RoomTranscript.export_status == "FAILED",
                        RoomTranscript.export_attempts < max_attempts,
                        RoomTranscript.next_retry_at <= now,
                    ),
                    and_(
                        RoomTranscript.export_status == "PROCESSING",
                        RoomTranscript.export_attempts < max_attempts,
                        RoomTranscript.updated_at < stale_before,
                    ),
                )
            )
            .order_by(RoomTranscript.created_at)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        rows = list((await self.session.execute(stmt)).scalars().all())
        for row in rows:
            row.export_status = "PROCESSING"
            row.export_attempts = (row.export_attempts or 0) + 1
            row.updated_at = now
        await self.session.flush()
        return rows

    async def fail_exhausted_stale_transcript_exports(
        self,
        *,
        max_attempts: int,
        stale_before: datetime,
    ) -> list[str]:
        """Mark stale PROCESSING rows that exhausted retries as permanently FAILED."""
        stmt = (
            select(RoomTranscript)
            .where(
                RoomTranscript.export_status == "PROCESSING",
                RoomTranscript.export_attempts >= max_attempts,
                RoomTranscript.updated_at < stale_before,
            )
            .with_for_update(skip_locked=True)
        )
        rows = list((await self.session.execute(stmt)).scalars().all())
        for row in rows:
            row.export_status = "FAILED"
            row.export_error = "WORKER_TIMEOUT"
            row.next_retry_at = None
        if rows:
            await self.session.flush()
        return [row.room_id for row in rows]

    async def mark_transcript_ready(
        self,
        transcript_id: uuid.UUID,
        *,
        master: str,
        txt: str,
        srt_prefix: str,
        vtt_prefix: str,
        csv: str,
    ) -> bool:
        """Record uploaded S3 keys and mark PROCESSING row READY; False if concurrently scrubbed."""
        stmt = (
            update(RoomTranscript)
            .where(
                RoomTranscript.id == transcript_id,
                RoomTranscript.export_status == "PROCESSING",
            )
            .values(
                s3_key_master=master,
                s3_key_txt=txt,
                s3_key_srt=srt_prefix,
                s3_key_vtt=vtt_prefix,
                s3_key_csv=csv,
                export_status="READY",
                export_error=None,
                next_retry_at=None,
            )
        )
        result = await self.session.execute(stmt)
        return bool(getattr(result, "rowcount", 0))

    async def mark_transcript_failed(
        self,
        transcript_id: uuid.UUID,
        *,
        error: str,
        next_retry_at: datetime | None,
    ) -> None:
        """Mark PROCESSING row FAILED with a bounded error string and optional retry time."""
        stmt = (
            update(RoomTranscript)
            .where(
                RoomTranscript.id == transcript_id,
                RoomTranscript.export_status == "PROCESSING",
            )
            .values(
                export_status="FAILED",
                export_error=error[:255],
                next_retry_at=next_retry_at,
            )
        )
        await self.session.execute(stmt)

    async def claim_summary(self, transcript: RoomTranscript, *, now: datetime) -> None:
        """Mark transcript summary PROCESSING with the claim timestamp (caller commits)."""
        transcript.summary_status = "PROCESSING"
        transcript.summary_started_at = now
        await self.session.flush()

    async def finish_summary(
        self,
        transcript: RoomTranscript,
        *,
        s3_key: str,
        cost_usd: Decimal,
    ) -> None:
        """Record generated summary S3 key, model cost, and READY status (caller commits)."""
        transcript.summary_status = "READY"
        transcript.summary_s3_key = s3_key
        transcript.summary_cost_usd = cost_usd
        transcript.summary_started_at = None
        transcript.summary_completed_at = datetime.now(UTC)
        await self.session.flush()

    async def reset_summary(
        self,
        transcript: RoomTranscript,
        *,
        status: Literal["NONE", "FAILED"],
    ) -> None:
        """Reset summary status and clear summary_started_at (caller commits)."""
        transcript.summary_status = status
        transcript.summary_started_at = None
        await self.session.flush()
