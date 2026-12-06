"""Unit tests for TranscriptExportWorker (app.workers.transcript_export_worker)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import fakeredis.aioredis
import pytest
from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from tests.conftest import TestSessionFactory

from app.core.exceptions import BadGatewayException
from app.integrations.s3 import MockS3Client
from app.integrations.ses import MockSesClient
from app.models.room import Room, RoomTranscript
from app.models.user import User
from app.repositories.room_repository import RoomRepository
from app.services.notification_service import NotificationService
from app.services.room_service import transcript_status_for
from app.services.transcript_log import TranscriptLog, TranscriptRecord
from app.workers.transcript_export_worker import TranscriptExportWorker, retry_delay


async def _seed_ended_room(
    db_session: AsyncSession,
    *,
    room_id: str,
    host_id: str,
    email: str,
    ended_at: datetime,
    export_status: str = "PENDING",
    export_attempts: int = 0,
    updated_at: datetime | None = None,
) -> RoomTranscript:
    if await db_session.get(User, host_id) is None:
        db_session.add(User(id=host_id, email=email))
        await db_session.flush()
    db_session.add(
        Room(
            id=room_id,
            room_code=room_id,
            host_id=host_id,
            title=f"Room {room_id}",
            mode="BROADCAST",
            status="ENDED",
            source_language="en-US",
            target_languages=["vi-VN"],
            max_listeners=10,
            host_token_hash=f"hash-{room_id}",
            started_at=ended_at - timedelta(minutes=10),
            ended_at=ended_at,
        )
    )
    row = RoomTranscript(
        room_id=room_id,
        export_status=export_status,
        export_attempts=export_attempts,
        expires_at=ended_at + timedelta(days=30),
        created_at=ended_at,
        updated_at=updated_at or ended_at,
    )
    db_session.add(row)
    await db_session.commit()
    return row


def _sample_record(seq: int = 0) -> TranscriptRecord:
    return TranscriptRecord(
        segment_id=f"seg-{seq}",
        seq_start=seq,
        seq_end=seq,
        ts=1733565600000 + seq * 1000,
        start_time_ms=seq * 1000,
        end_time_ms=seq * 1000 + 800,
        source_lang="en-US",
        source_text=f"Sentence {seq}",
        translations={"vi-VN": f"Câu {seq}"},
    )


def test_retry_delay_exponential_backoff() -> None:
    assert retry_delay(0, 30) == timedelta(seconds=30)
    assert retry_delay(1, 30) == timedelta(seconds=60)
    assert retry_delay(4, 30) == timedelta(seconds=480)


async def test_export_writes_s3_marks_ready_deletes_log_and_notifies(
    db_session: AsyncSession,
) -> None:
    now = datetime.now(UTC)
    await _seed_ended_room(
        db_session, room_id="rm-exp-1", host_id="h-exp-1", email="exp1@example.com", ended_at=now
    )
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    log = TranscriptLog(redis)
    await log.upsert("rm-exp-1", _sample_record(0))
    await log.upsert("rm-exp-1", _sample_record(1))

    s3 = MockS3Client()
    ses = MockSesClient()
    notif = NotificationService(ses_client=ses, redis_client=redis)
    worker = TranscriptExportWorker(
        session_factory=TestSessionFactory,
        redis_client=redis,
        s3_client=s3,
        notification_service=notif,
    )

    summary = await worker.run_once(now=now)
    assert summary.exported == 1
    assert summary.failed == 0
    assert summary.expired == 0

    row = (
        await db_session.execute(
            select(RoomTranscript)
            .where(RoomTranscript.room_id == "rm-exp-1")
            .execution_options(populate_existing=True)
        )
    ).scalar_one()
    assert row.export_status == "READY"
    assert row.s3_key_master == "transcripts/rm-exp-1/master.json"
    assert await log.exists("rm-exp-1") is False
    assert len(ses.sent_emails) == 1
    assert ses.sent_emails[0].to_email == "exp1@example.com"
    await redis.aclose()


async def test_export_of_a_room_without_segments_is_ready_with_zero(
    db_session: AsyncSession,
) -> None:
    now = datetime.now(UTC)
    await _seed_ended_room(
        db_session,
        room_id="rm-exp-empty",
        host_id="h-exp-empty",
        email="empty@example.com",
        ended_at=now - timedelta(minutes=5),
    )
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    s3 = MockS3Client()
    worker = TranscriptExportWorker(
        session_factory=TestSessionFactory,
        redis_client=redis,
        s3_client=s3,
        notification_service=NotificationService(ses_client=MockSesClient(), redis_client=redis),
    )

    summary = await worker.run_once(now=now)
    assert summary.exported == 1
    master_bytes = await s3.download_bytes("transcripts/rm-exp-empty/master.json")
    assert master_bytes is not None
    assert json.loads(master_bytes.decode("utf-8"))["totalSegments"] == 0
    await redis.aclose()


async def test_missing_log_after_ttl_fails_with_log_expired(
    db_session: AsyncSession,
) -> None:
    now = datetime.now(UTC)
    await _seed_ended_room(
        db_session,
        room_id="rm-exp-ttl",
        host_id="h-exp-ttl",
        email="ttl@example.com",
        ended_at=now - timedelta(hours=13),
    )
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    worker = TranscriptExportWorker(
        session_factory=TestSessionFactory,
        redis_client=redis,
        s3_client=MockS3Client(),
        notification_service=NotificationService(ses_client=MockSesClient(), redis_client=redis),
    )

    summary = await worker.run_once(now=now)
    assert summary.expired == 1
    assert summary.exported == 0

    row = (
        await db_session.execute(
            select(RoomTranscript)
            .where(RoomTranscript.room_id == "rm-exp-ttl")
            .execution_options(populate_existing=True)
        )
    ).scalar_one()
    assert row.export_status == "FAILED"
    assert row.export_error == "LOG_EXPIRED"
    assert row.next_retry_at is None
    assert transcript_status_for(row, max_attempts=5) == "FAILED"
    await redis.aclose()


async def test_redis_read_error_is_retried_not_marked_empty(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = datetime.now(UTC)
    await _seed_ended_room(
        db_session,
        room_id="rm-exp-redis-err",
        host_id="h-exp-rerr",
        email="rerr@example.com",
        ended_at=now,
    )
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    log = TranscriptLog(redis)
    await log.upsert("rm-exp-redis-err", _sample_record(0))

    async def _boom(
        _self: TranscriptLog, _room_id: str, **_kwargs: object
    ) -> list[TranscriptRecord]:
        raise RedisError("redis connection dropped")

    monkeypatch.setattr(TranscriptLog, "read_all", _boom)

    worker = TranscriptExportWorker(
        session_factory=TestSessionFactory,
        redis_client=redis,
        s3_client=MockS3Client(),
        notification_service=NotificationService(ses_client=MockSesClient(), redis_client=redis),
    )

    summary = await worker.run_once(now=now)
    assert summary.failed == 1
    assert summary.exported == 0

    row = (
        await db_session.execute(
            select(RoomTranscript)
            .where(RoomTranscript.room_id == "rm-exp-redis-err")
            .execution_options(populate_existing=True)
        )
    ).scalar_one()
    assert row.export_status == "FAILED"
    assert row.export_attempts == 1
    assert row.next_retry_at is not None
    assert row.next_retry_at.replace(tzinfo=UTC) == now + timedelta(seconds=60)
    assert await log.exists("rm-exp-redis-err") is True
    await redis.aclose()


async def test_s3_error_backs_off_and_stops_after_max_attempts(
    db_session: AsyncSession,
) -> None:
    now = datetime.now(UTC)
    await _seed_ended_room(
        db_session,
        room_id="rm-exp-s3-err",
        host_id="h-exp-s3",
        email="s3@example.com",
        ended_at=now,
    )
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    await TranscriptLog(redis).upsert("rm-exp-s3-err", _sample_record(0))

    class _FailingS3(MockS3Client):
        async def upload_bytes(
            self,
            s3_key: str,
            data: bytes,
            content_type: str = "application/octet-stream",
        ) -> str:
            raise BadGatewayException("S3 timeout")

    worker = TranscriptExportWorker(
        session_factory=TestSessionFactory,
        redis_client=redis,
        s3_client=_FailingS3(),
        notification_service=NotificationService(ses_client=MockSesClient(), redis_client=redis),
    )

    cursor = now
    for attempt in range(1, 6):
        res = await worker.run_once(now=cursor)
        assert res.failed == 1
        row = (
            await db_session.execute(
                select(RoomTranscript)
                .where(RoomTranscript.room_id == "rm-exp-s3-err")
                .execution_options(populate_existing=True)
            )
        ).scalar_one()
        assert row.export_attempts == attempt
        if attempt < 5:
            assert row.next_retry_at is not None
            cursor = row.next_retry_at.replace(tzinfo=UTC)
        else:
            assert row.next_retry_at is None

    # 6th run must not claim anything
    res6 = await worker.run_once(now=cursor + timedelta(hours=1))
    assert res6.exported == 0 and res6.failed == 0 and res6.expired == 0
    await redis.aclose()


async def test_stale_processing_row_is_exported_again(db_session: AsyncSession) -> None:
    now = datetime.now(UTC)
    await _seed_ended_room(
        db_session,
        room_id="rm-exp-stale",
        host_id="h-exp-stale",
        email="stale@example.com",
        ended_at=now - timedelta(minutes=10),
        export_status="PROCESSING",
        export_attempts=1,
        updated_at=now - timedelta(minutes=6),
    )
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    await TranscriptLog(redis).upsert("rm-exp-stale", _sample_record(0))

    worker = TranscriptExportWorker(
        session_factory=TestSessionFactory,
        redis_client=redis,
        s3_client=MockS3Client(),
        notification_service=NotificationService(ses_client=MockSesClient(), redis_client=redis),
    )
    summary = await worker.run_once(now=now)
    assert summary.exported == 1
    await redis.aclose()


async def test_rerun_after_crash_before_ready_overwrites_and_mails_once(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = datetime.now(UTC)
    await _seed_ended_room(
        db_session,
        room_id="rm-exp-crash",
        host_id="h-exp-crash",
        email="crash@example.com",
        ended_at=now,
    )
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    await TranscriptLog(redis).upsert("rm-exp-crash", _sample_record(0))
    s3 = MockS3Client()
    ses = MockSesClient()
    notif = NotificationService(ses_client=ses, redis_client=redis)
    worker = TranscriptExportWorker(
        session_factory=TestSessionFactory,
        redis_client=redis,
        s3_client=s3,
        notification_service=notif,
    )

    real_mark = RoomRepository.mark_transcript_ready

    async def _crash_mark(self: RoomRepository, *args: object, **kwargs: object) -> None:
        raise RuntimeError("DB connection lost before commit")

    monkeypatch.setattr(RoomRepository, "mark_transcript_ready", _crash_mark)
    res1 = await worker.run_once(now=now)
    assert res1.failed == 1
    key_count_after_crash = len(s3.storage)
    assert key_count_after_crash > 0

    monkeypatch.setattr(RoomRepository, "mark_transcript_ready", real_mark)
    res2 = await worker.run_once(now=now + timedelta(minutes=2))
    assert res2.exported == 1
    assert len(s3.storage) == key_count_after_crash
    assert len(ses.sent_emails) == 1
    await redis.aclose()


async def test_one_failing_room_does_not_block_others(db_session: AsyncSession) -> None:
    now = datetime.now(UTC)
    await _seed_ended_room(
        db_session,
        room_id="rm-exp-bad",
        host_id="h-exp-iso",
        email="iso@example.com",
        ended_at=now - timedelta(minutes=2),
    )
    await _seed_ended_room(
        db_session,
        room_id="rm-exp-good",
        host_id="h-exp-iso",
        email="iso@example.com",
        ended_at=now - timedelta(minutes=1),
    )
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    await TranscriptLog(redis).upsert("rm-exp-bad", _sample_record(0))
    await TranscriptLog(redis).upsert("rm-exp-good", _sample_record(0))

    class _SelectiveS3(MockS3Client):
        async def upload_bytes(
            self,
            s3_key: str,
            data: bytes,
            content_type: str = "application/octet-stream",
        ) -> str:
            if "rm-exp-bad" in s3_key:
                raise BadGatewayException("S3 error on bad room")
            return await super().upload_bytes(s3_key, data, content_type)

    worker = TranscriptExportWorker(
        session_factory=TestSessionFactory,
        redis_client=redis,
        s3_client=_SelectiveS3(),
        notification_service=NotificationService(ses_client=MockSesClient(), redis_client=redis),
    )
    summary = await worker.run_once(now=now)
    assert summary.failed == 1
    assert summary.exported == 1
    await redis.aclose()


async def test_stale_processing_on_final_attempt_transitions_to_failed_worker_timeout(
    db_session: AsyncSession,
) -> None:
    now = datetime.now(UTC)
    await _seed_ended_room(
        db_session,
        room_id="rm-exp-timeout",
        host_id="h-exp-timeout",
        email="timeout@example.com",
        ended_at=now - timedelta(minutes=10),
        export_status="PROCESSING",
        export_attempts=5,
        updated_at=now - timedelta(minutes=6),
    )
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    worker = TranscriptExportWorker(
        session_factory=TestSessionFactory,
        redis_client=redis,
        s3_client=MockS3Client(),
        notification_service=NotificationService(ses_client=MockSesClient(), redis_client=redis),
    )
    summary = await worker.run_once(now=now)
    assert summary.failed == 1
    assert summary.exported == 0

    row = (
        await db_session.execute(
            select(RoomTranscript)
            .where(RoomTranscript.room_id == "rm-exp-timeout")
            .execution_options(populate_existing=True)
        )
    ).scalar_one()
    assert row.export_status == "FAILED"
    assert row.export_error == "WORKER_TIMEOUT"
    assert row.next_retry_at is None
    assert transcript_status_for(row, max_attempts=5) == "FAILED"
    await redis.aclose()


async def test_inflight_gdpr_scrub_prevents_ready_overwrite_and_skips_email(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = datetime.now(UTC)
    await _seed_ended_room(
        db_session,
        room_id="rm-exp-scrub-race",
        host_id="h-exp-scrub",
        email="scrub@example.com",
        ended_at=now,
    )
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    await TranscriptLog(redis).upsert("rm-exp-scrub-race", _sample_record(0))
    s3 = MockS3Client()
    ses = MockSesClient()
    worker = TranscriptExportWorker(
        session_factory=TestSessionFactory,
        redis_client=redis,
        s3_client=s3,
        notification_service=NotificationService(ses_client=ses, redis_client=redis),
    )

    real_write = worker._archive.write

    async def _write_while_scrubbed(*args: object, **kwargs: object) -> object:
        keys = await real_write(*args, **kwargs)  # type: ignore[arg-type]
        async with TestSessionFactory() as s:
            await RoomRepository(s).scrub_transcripts_by_room_ids(["rm-exp-scrub-race"])
            await s.commit()
        return keys

    monkeypatch.setattr(worker._archive, "write", _write_while_scrubbed)
    summary = await worker.run_once(now=now)
    assert summary.exported == 0
    assert len(ses.sent_emails) == 0

    row = (
        await db_session.execute(
            select(RoomTranscript)
            .where(RoomTranscript.room_id == "rm-exp-scrub-race")
            .execution_options(populate_existing=True)
        )
    ).scalar_one()
    assert row.export_status == "DELETED"
    await redis.aclose()


async def test_worker_removes_uploaded_files_when_row_was_deleted_mid_export(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.services.transcript_retention import TranscriptRetentionService

    now = datetime.now(UTC)
    room_id = "rm-exp-del-mid"
    await _seed_ended_room(
        db_session,
        room_id=room_id,
        host_id="h-exp-delmid",
        email="delmid@example.com",
        ended_at=now,
    )
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    await TranscriptLog(redis).upsert(room_id, _sample_record(0))
    s3 = MockS3Client()
    ses = MockSesClient()
    worker = TranscriptExportWorker(
        session_factory=TestSessionFactory,
        redis_client=redis,
        s3_client=s3,
        notification_service=NotificationService(ses_client=ses, redis_client=redis),
    )

    real_write = worker._archive.write

    async def _delete_then_upload(*args: object, **kwargs: object) -> object:
        async with TestSessionFactory() as s:
            await TranscriptRetentionService(s, s3, redis).purge(room_id, summary_s3_key=None)
            await s.commit()
        return await real_write(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(worker._archive, "write", _delete_then_upload)
    summary = await worker.run_once(now=now)
    assert summary.exported == 0
    assert not [k for k in s3.storage if k.startswith(f"transcripts/{room_id}/")]
    assert await TranscriptLog(redis).exists(room_id) is False
    assert len(ses.sent_emails) == 0
    await redis.aclose()


async def test_worker_keeps_files_when_another_worker_marked_ready_first(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from sqlalchemy import update

    from app.models.room import RoomTranscript

    now = datetime.now(UTC)
    room_id = "rm-exp-ready-race"
    await _seed_ended_room(
        db_session,
        room_id=room_id,
        host_id="h-exp-readyrace",
        email="readyrace@example.com",
        ended_at=now,
    )
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    await TranscriptLog(redis).upsert(room_id, _sample_record(0))
    s3 = MockS3Client()
    worker = TranscriptExportWorker(
        session_factory=TestSessionFactory,
        redis_client=redis,
        s3_client=s3,
        notification_service=NotificationService(ses_client=MockSesClient(), redis_client=redis),
    )
    real_write = worker._archive.write

    async def _other_worker_finishes_first(*args: object, **kwargs: object) -> object:
        # A worker that reclaimed this row as stale finished first and marked it READY.
        keys = await real_write(*args, **kwargs)  # type: ignore[arg-type]
        async with TestSessionFactory() as s:
            await s.execute(
                update(RoomTranscript)
                .where(RoomTranscript.room_id == room_id)
                .values(export_status="READY", s3_key_master=keys.master)
            )
            await s.commit()
        return keys

    monkeypatch.setattr(worker._archive, "write", _other_worker_finishes_first)
    summary = await worker.run_once(now=now)

    assert summary.exported == 0
    assert f"transcripts/{room_id}/master.json" in s3.storage
    await redis.aclose()
