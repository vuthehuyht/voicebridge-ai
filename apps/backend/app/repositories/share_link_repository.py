"""Async repository for post-session transcript share links (FR-409)."""

import uuid
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.room import TranscriptShareLink


class ShareLinkRepository:
    """Data access layer for `transcript_share_links`."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def add(self, link: TranscriptShareLink) -> TranscriptShareLink:
        """Persist a new share link record in the current transaction."""
        self.session.add(link)
        await self.session.flush()
        return link

    async def count_active(self, room_id: str, now: datetime) -> int:
        """Count non-revoked, non-expired share links for a room."""
        stmt = select(func.count(TranscriptShareLink.id)).where(
            TranscriptShareLink.room_id == room_id,
            TranscriptShareLink.revoked_at.is_(None),
            TranscriptShareLink.expires_at > now,
        )
        result = await self.session.execute(stmt)
        return int(result.scalar_one() or 0)

    async def list_for_room(self, room_id: str) -> Sequence[TranscriptShareLink]:
        """List all share links for a room ordered newest first."""
        stmt = (
            select(TranscriptShareLink)
            .where(TranscriptShareLink.room_id == room_id)
            .order_by(TranscriptShareLink.created_at.desc())
        )
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def get_for_room(
        self, room_id: str, link_id: uuid.UUID
    ) -> TranscriptShareLink | None:
        """Fetch a single share link belonging to a room."""
        stmt = select(TranscriptShareLink).where(
            TranscriptShareLink.room_id == room_id,
            TranscriptShareLink.id == link_id,
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_active_by_hash(
        self, token_hash: str, now: datetime
    ) -> TranscriptShareLink | None:
        """Look up an active (non-revoked, non-expired) link by its SHA-256 token hash."""
        stmt = select(TranscriptShareLink).where(
            TranscriptShareLink.token_hash == token_hash,
            TranscriptShareLink.revoked_at.is_(None),
            TranscriptShareLink.expires_at > now,
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def revoke_all_for_room(self, room_id: str, now: datetime) -> int:
        """Revoke every active share link for a room and return the updated count."""
        stmt = (
            update(TranscriptShareLink)
            .where(
                TranscriptShareLink.room_id == room_id,
                TranscriptShareLink.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )
        result = await self.session.execute(stmt)
        return int(getattr(result, "rowcount", 0) or 0)

    async def record_access(self, link_id: uuid.UUID, now: datetime) -> None:
        """Atomically increment access_count and update last_accessed_at."""
        stmt = (
            update(TranscriptShareLink)
            .where(TranscriptShareLink.id == link_id)
            .values(
                access_count=TranscriptShareLink.access_count + 1,
                last_accessed_at=now,
            )
        )
        await self.session.execute(stmt)
