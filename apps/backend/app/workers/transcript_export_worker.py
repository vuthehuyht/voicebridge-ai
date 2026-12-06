"""Background Outbox Worker exporting ended-room transcripts to S3 (EP08-S2, FR-306)."""

from __future__ import annotations

import asyncio
import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import redis.asyncio as aioredis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.integrations.s3 import S3Client, get_s3_client
from app.models.room import Room
from app.models.user import User
from app.repositories.room_repository import RoomRepository
from app.services.notification_service import NotificationEvent, NotificationService
from app.services.transcript_archive import TranscriptArchive
from app.services.transcript_formats import TranscriptMeta
from app.services.transcript_log import TranscriptLog
from app.utils.time import ensure_utc

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class ExportSummary:
    """Counters returned by a single TranscriptExportWorker cycle."""

    exported: int = 0
    failed: int = 0
    expired: int = 0


def retry_delay(attempts: int, base_seconds: int) -> timedelta:
    """Compute exponential backoff delay: ``base_seconds * 2**attempts``."""
    return timedelta(seconds=base_seconds * (2**attempts))


@dataclass(frozen=True, slots=True)
class _ExportJob:
    """Plain DTO snapshot claimed from DB so Redis/S3 I/O runs without holding a connection."""

    transcript_id: uuid.UUID
    room_id: str
    attempts: int
    meta: TranscriptMeta
    ended_at_or_created: datetime
    host_email: str | None


class TranscriptExportWorker:
    """Claims due `room_transcripts` outbox rows, exports to S3, and notifies the Host."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        redis_client: aioredis.Redis,
        s3_client: S3Client | None = None,
        notification_service: NotificationService | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._redis = redis_client
        self._s3 = s3_client or get_s3_client()
        self._archive = TranscriptArchive(self._s3)
        self._log = TranscriptLog(
            redis_client,
            ttl_seconds=get_settings().audio_ingest.transcript_ttl_seconds,
        )
        self._notifications = notification_service or NotificationService(redis_client=redis_client)

    async def _claim_jobs(self, now: datetime) -> tuple[list[_ExportJob], int]:
        cfg = get_settings().transcript_export
        stale_before = now - timedelta(seconds=cfg.stale_after_seconds)
        async with self._session_factory() as session:
            repo = RoomRepository(session)
            timed_out_rooms = await repo.fail_exhausted_stale_transcript_exports(
                max_attempts=cfg.max_attempts,
                stale_before=stale_before,
            )
            for room_id in timed_out_rooms:
                logger.error(
                    "Transcript export permanently failed due to worker timeout for room %s",
                    room_id,
                )
            rows = await repo.claim_transcript_exports(
                now,
                limit=cfg.batch_size,
                max_attempts=cfg.max_attempts,
                stale_before=stale_before,
            )
            if not rows:
                await session.commit()
                return [], len(timed_out_rooms)

            room_ids = [r.room_id for r in rows]
            room_rows = (
                await session.execute(
                    select(Room, User.email)
                    .outerjoin(User, User.id == Room.host_id)
                    .where(Room.id.in_(room_ids))
                )
            ).all()
            room_by_id: dict[str, tuple[Room, str | None]] = {
                room.id: (room, email) for room, email in room_rows
            }

            jobs: list[_ExportJob] = []
            for row in rows:
                pair = room_by_id.get(row.room_id)
                if pair is None:
                    continue
                room, email = pair
                meta = TranscriptMeta(
                    room_id=room.id,
                    title=room.title,
                    source_lang=room.source_language,
                    target_langs=list(room.target_languages or []),
                    started_at=room.started_at,
                    ended_at=room.ended_at,
                )
                ended_at_or_created = ensure_utc(room.ended_at or row.created_at)
                jobs.append(
                    _ExportJob(
                        transcript_id=row.id,
                        room_id=row.room_id,
                        attempts=row.export_attempts or 1,
                        meta=meta,
                        ended_at_or_created=ended_at_or_created,
                        host_email=email,
                    )
                )
            await session.commit()
            return jobs, len(timed_out_rooms)

    async def _mark_failed(
        self,
        job: _ExportJob,
        *,
        error: str,
        next_retry_at: datetime | None,
    ) -> None:
        async with self._session_factory() as session:
            await RoomRepository(session).mark_transcript_failed(
                job.transcript_id,
                error=error,
                next_retry_at=next_retry_at,
            )
            await session.commit()

    async def _remove_files_if_deleted(self, job: _ExportJob) -> None:
        """Drop what this run uploaded when the transcript was deleted during the export.

        A row that is not PROCESSING any more may also be READY (another worker reclaimed it
        as stale and finished first, writing the same keys); its files must stay.
        """
        try:
            async with self._session_factory() as session:
                status = await RoomRepository(session).get_transcript_export_status(
                    job.transcript_id
                )
            if status not in (None, "DELETED"):
                return
            await self._s3.delete_prefix(f"transcripts/{job.room_id}/")
        except Exception as exc:
            logger.warning("Failed to clean orphaned S3 files for room %s: %s", job.room_id, exc)

    async def _notify_host(self, job: _ExportJob) -> None:
        if not job.host_email:
            return
        try:
            await self._notifications.send(
                NotificationEvent.TRANSCRIPT_READY,
                job.host_email,
                {"roomTitle": job.meta.title},
                dedup_key=f"transcript_ready:{job.room_id}",
                dedup_ttl_seconds=30 * 86400,
            )
        except Exception as exc:
            logger.warning("Failed to send TRANSCRIPT_READY email for %s: %s", job.room_id, exc)

    async def _export_one(self, job: _ExportJob, now: datetime, summary: ExportSummary) -> None:
        cfg = get_settings().transcript_export
        ttl_seconds = get_settings().audio_ingest.transcript_ttl_seconds
        try:
            records = await self._log.read_all(job.room_id)
            if (
                not records
                and not await self._log.exists(job.room_id)
                and (now - job.ended_at_or_created) > timedelta(seconds=ttl_seconds)
            ):
                logger.error("Transcript log expired before export for room %s", job.room_id)
                await self._mark_failed(job, error="LOG_EXPIRED", next_retry_at=None)
                summary.expired += 1
                return

            keys = await self._archive.write(job.meta, records)
            async with self._session_factory() as session:
                marked = await RoomRepository(session).mark_transcript_ready(
                    job.transcript_id,
                    master=keys.master,
                    txt=keys.txt,
                    srt_prefix=keys.srt_prefix,
                    vtt_prefix=keys.vtt_prefix,
                    csv=keys.csv,
                )
                await session.commit()
            await self._log.delete(job.room_id)
            if not marked:
                await self._remove_files_if_deleted(job)
                logger.info(
                    "Skipped READY transition for room %s (no longer PROCESSING)",
                    job.room_id,
                )
                return
            await self._notify_host(job)
            summary.exported += 1
        except Exception as exc:
            next_retry = (
                now + retry_delay(job.attempts, cfg.retry_base_seconds)
                if job.attempts < cfg.max_attempts
                else None
            )
            if next_retry is None:
                logger.error(
                    "Transcript export permanently failed for room %s after %d attempts: %s",
                    job.room_id,
                    job.attempts,
                    exc,
                )
            else:
                logger.warning(
                    "Transcript export failed for room %s (attempt %d/%d): %s",
                    job.room_id,
                    job.attempts,
                    cfg.max_attempts,
                    exc,
                )
            await self._mark_failed(job, error=str(exc), next_retry_at=next_retry)
            summary.failed += 1

    async def run_once(self, now: datetime | None = None) -> ExportSummary:
        """Claim due outbox jobs and process each independently."""
        current_time = ensure_utc(now) if now is not None else datetime.now(UTC)
        summary = ExportSummary()
        jobs, timed_out_count = await self._claim_jobs(current_time)
        summary.failed += timed_out_count
        for job in jobs:
            await self._export_one(job, current_time, summary)
        return summary

    async def run_forever(self) -> None:
        """Poll outbox continuously until cancelled on application shutdown."""
        interval = max(1, get_settings().transcript_export.interval_seconds)
        logger.info("TranscriptExportWorker started (interval=%ss)", interval)
        while True:
            try:
                summary = await self.run_once()
                if summary.exported or summary.failed or summary.expired:
                    logger.info("TranscriptExportWorker cycle finished: %s", summary)
            except asyncio.CancelledError:
                logger.info("TranscriptExportWorker shutting down")
                raise
            except Exception as exc:
                logger.exception("TranscriptExportWorker cycle failed: %s", exc)
            await asyncio.sleep(interval)
