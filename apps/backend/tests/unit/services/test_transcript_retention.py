"""Unit tests for TranscriptRetentionService (app.services.transcript_retention)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import fakeredis.aioredis
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BadGatewayException
from app.integrations.s3 import MockS3Client
from app.models.room import Room, RoomTranscript
from app.models.user import User
from app.services.transcript_log import TranscriptLog, TranscriptRecord
from app.services.transcript_retention import TranscriptRetentionService


async def _seed_room_with_transcript(
    db_session: AsyncSession,
    *,
    room_id: str,
    summary_s3_key: str | None = None,
) -> RoomTranscript:
    host_id = f"host-{room_id}"
    if await db_session.get(User, host_id) is None:
        db_session.add(User(id=host_id, email=f"{room_id}@example.com"))
        await db_session.flush()
    db_session.add(
        Room(
            id=room_id,
            host_id=host_id,
            title=room_id,
            status="ENDED",
            host_token_hash=f"hash-{room_id}",
        )
    )
    tr = RoomTranscript(
        room_id=room_id,
        export_status="READY",
        s3_key_master=f"transcripts/{room_id}/master.json",
        s3_key_txt=f"transcripts/{room_id}/transcript.txt",
        s3_key_srt=f"transcripts/{room_id}/srt/",
        s3_key_vtt=f"transcripts/{room_id}/vtt/",
        s3_key_csv=f"transcripts/{room_id}/transcript.csv",
        summary_s3_key=summary_s3_key,
        expires_at=datetime.now(UTC) + timedelta(days=30),
    )
    db_session.add(tr)
    await db_session.commit()
    return tr


async def test_purge_deletes_s3_prefix_summary_redis_and_marks_deleted(
    db_session: AsyncSession,
) -> None:
    room_id = "rm-ret-1"
    await _seed_room_with_transcript(
        db_session, room_id=room_id, summary_s3_key="summaries/rm-ret-1/summary.json"
    )
    s3 = MockS3Client()
    await s3.upload_bytes(f"transcripts/{room_id}/master.json", b"{}")
    await s3.upload_bytes(f"transcripts/{room_id}/transcript.txt", b"txt")
    await s3.upload_bytes("summaries/rm-ret-1/summary.json", b"{}")
    await s3.upload_bytes("summaries/rm-ret-10/summary.json", b"keep-me")

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    log = TranscriptLog(redis)
    await log.upsert(
        room_id,
        TranscriptRecord(
            segment_id="seg-1",
            seq_start=1,
            seq_end=1,
            source_lang="en-US",
            source_text="Hi",
            translations={},
            ts=1000,
        ),
    )

    service = TranscriptRetentionService(db_session, s3, redis)
    await service.purge(room_id, summary_s3_key="summaries/rm-ret-1/summary.json")
    await db_session.commit()

    assert await s3.object_exists(f"transcripts/{room_id}/master.json") is False
    assert await s3.object_exists(f"transcripts/{room_id}/transcript.txt") is False
    assert await s3.object_exists("summaries/rm-ret-1/summary.json") is False
    assert await s3.object_exists("summaries/rm-ret-10/summary.json") is True
    assert await log.exists(room_id) is False

    row = (
        await db_session.execute(
            select(RoomTranscript)
            .where(RoomTranscript.room_id == room_id)
            .execution_options(populate_existing=True)
        )
    ).scalar_one()
    assert row.export_status == "DELETED"
    assert row.s3_key_master is None
    assert row.s3_key_txt is None
    assert row.s3_key_srt is None
    assert row.s3_key_vtt is None
    assert row.s3_key_csv is None
    await redis.aclose()


async def test_purge_keeps_row_when_s3_fails(db_session: AsyncSession) -> None:
    room_id = "rm-ret-fail"
    await _seed_room_with_transcript(db_session, room_id=room_id)

    class _FailingDeleteS3(MockS3Client):
        async def delete_prefix(
            self, prefix: str, *, raise_on_partial_error: bool = False
        ) -> int:
            raise BadGatewayException("S3 delete error")

    service = TranscriptRetentionService(db_session, _FailingDeleteS3(), None)
    with pytest.raises(BadGatewayException):
        await service.purge(room_id, summary_s3_key=None)
    await db_session.rollback()

    row = (
        await db_session.execute(
            select(RoomTranscript)
            .where(RoomTranscript.room_id == room_id)
            .execution_options(populate_existing=True)
        )
    ).scalar_one()
    assert row.export_status == "READY"


async def test_purge_locks_the_transcript_row_before_deleting_files(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.repositories.room_repository import RoomRepository

    room_id = "rm-ret-lock"
    await _seed_room_with_transcript(db_session, room_id=room_id)
    calls: list[str] = []
    real_lock = RoomRepository.lock_transcript_for_update

    async def _spy_lock(self: RoomRepository, rid: str) -> object:
        calls.append("lock")
        return await real_lock(self, rid)

    class _RecordingS3(MockS3Client):
        async def delete_prefix(
            self, prefix: str, *, raise_on_partial_error: bool = False
        ) -> int:
            calls.append("delete_prefix")
            return await super().delete_prefix(
                prefix, raise_on_partial_error=raise_on_partial_error
            )

    monkeypatch.setattr(RoomRepository, "lock_transcript_for_update", _spy_lock)
    await TranscriptRetentionService(db_session, _RecordingS3(), None).purge(
        room_id, summary_s3_key=None
    )

    # An export finishing meanwhile waits on the lock instead of committing READY.
    assert calls[:2] == ["lock", "delete_prefix"]


async def test_purge_revokes_active_share_links(db_session: AsyncSession) -> None:
    from app.models.room import TranscriptShareLink

    room_id = "rm-ret-share"
    await _seed_room_with_transcript(db_session, room_id=room_id)
    now = datetime.now(UTC)
    link = TranscriptShareLink(
        room_id=room_id,
        created_by=f"host-{room_id}",
        token_hash="9" * 64,
        token_hint="ret9",
        expires_at=now + timedelta(days=7),
    )
    db_session.add(link)
    await db_session.commit()

    await TranscriptRetentionService(db_session, MockS3Client(), None).purge(
        room_id, summary_s3_key=None
    )
    await db_session.commit()

    await db_session.refresh(link)
    assert link.revoked_at is not None
