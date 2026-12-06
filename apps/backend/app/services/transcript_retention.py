"""Transcript retention and GDPR purge service (FR-107, Spec 03 §2.5.2)."""

from __future__ import annotations

from datetime import UTC, datetime

import redis.asyncio as aioredis
from sqlalchemy.ext.asyncio import AsyncSession

from app.integrations.s3 import S3Client
from app.repositories.room_repository import RoomRepository
from app.repositories.share_link_repository import ShareLinkRepository
from app.services.transcript_log import TranscriptLog


class TranscriptRetentionService:
    """Deletes transcript/summary artifacts from S3, clears Redis log, and marks DB DELETED."""

    def __init__(
        self,
        session: AsyncSession,
        s3_client: S3Client,
        redis_client: aioredis.Redis | None = None,
    ) -> None:
        self._session = session
        self._s3 = s3_client
        self._redis = redis_client

    async def purge(self, room_id: str, *, summary_s3_key: str | None = None) -> None:
        """Delete S3 artifacts first, then Redis log, then mark DB DELETED (caller commits).

        The transcript row is locked first, so an export finishing during the purge cannot
        commit READY over it and leave its files behind. A Redis error while dropping the log
        is only logged by `TranscriptLog.delete`: the log still expires with its TTL.
        """
        repo = RoomRepository(self._session)
        await repo.lock_transcript_for_update(room_id)
        prefix = f"transcripts/{room_id}/"
        await self._s3.delete_prefix(prefix, raise_on_partial_error=True)
        if summary_s3_key and not summary_s3_key.startswith(prefix):
            await self._s3.delete_object(summary_s3_key)
        if self._redis is not None:
            await TranscriptLog(self._redis).delete(room_id)
        await ShareLinkRepository(self._session).revoke_all_for_room(
            room_id, datetime.now(UTC)
        )
        await repo.mark_transcript_deleted(room_id)
