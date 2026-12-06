"""Business logic for post-session transcript share links (EP08-S5, FR-409)."""

from __future__ import annotations

import hashlib
import logging
import secrets
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import redis.asyncio as aioredis
from redis.exceptions import RedisError
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.exceptions import (
    RoomAccessForbiddenException,
    RoomNotEndedException,
    RoomNotFoundException,
    ShareLinkLimitReachedException,
    ShareLinkNotFoundException,
    ShareLinkRateLimitedException,
    SummaryNotFoundException,
    TranscriptDeletedException,
    TranscriptDownloadNotAllowedException,
    TranscriptNotFoundException,
)
from app.models.room import Room, RoomTranscript, TranscriptShareLink
from app.models.user import User
from app.repositories.room_repository import RoomRepository
from app.repositories.share_link_repository import ShareLinkRepository
from app.schemas.responses.room import TranscriptDownloadResponse
from app.services.ai_summary_service import AiSummaryService
from app.services.entitlement_guard import EntitlementGuard
from app.services.room_service import RoomService, summary_status_for, transcript_status_for
from app.utils.time import ensure_utc

logger = logging.getLogger(__name__)

MAX_ACTIVE_SHARE_LINKS_PER_ROOM = 10
DEFAULT_EXPIRY_CAP_DAYS = 30
PUBLIC_RATE_LIMIT_PER_MINUTE = 60
_EXPORT_FORMAT_ORDER: tuple[str, ...] = ("txt", "md", "srt", "vtt", "csv")


def hash_share_token(token: str) -> str:
    """Return the SHA-256 hex digest used to store and look up a share token."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _resolve_link_expiry(
    *,
    now: datetime,
    expires_in_days: int | None,
    transcript_expires_at: datetime | None,
) -> datetime:
    cap = (
        ensure_utc(transcript_expires_at)
        if transcript_expires_at is not None
        else now + timedelta(days=DEFAULT_EXPIRY_CAP_DAYS)
    )
    if expires_in_days is None:
        return cap
    return min(now + timedelta(days=expires_in_days), cap)


def _is_transcript_deleted(transcript: RoomTranscript | None, now: datetime) -> bool:
    if transcript is None:
        return False
    if transcript.export_status == "DELETED":
        return True
    return transcript.expires_at is not None and ensure_utc(transcript.expires_at) <= now


def _order_export_formats(formats: set[str]) -> list[str]:
    ordered = [fmt for fmt in _EXPORT_FORMAT_ORDER if fmt in formats]
    extras = sorted(formats - set(_EXPORT_FORMAT_ORDER))
    return [*ordered, *extras]


@dataclass(frozen=True, slots=True)
class CreatedShareLink:
    """Newly created share link paired with its one-time public URL."""

    link: TranscriptShareLink
    url: str


@dataclass(frozen=True, slots=True)
class SharedTranscriptMetadata:
    """Public metadata returned by GET /api/v1/shared/{token}."""

    room_title: str
    source_lang: str
    target_langs: list[str]
    started_at: datetime | None
    ended_at: datetime | None
    total_duration_sec: int
    export_status: str
    summary_available: bool
    include_summary: bool
    allow_download: bool
    export_formats: list[str]
    link_expires_at: datetime


class ShareLinkService:
    """Manages Host share-link CRUD and unauthenticated public transcript reads."""

    def __init__(
        self,
        *,
        session: AsyncSession,
        room_repo: RoomRepository,
        entitlement_guard: EntitlementGuard,
        redis_client: aioredis.Redis | None,
        room_service: RoomService,
        summary_service: AiSummaryService,
    ) -> None:
        self.session = session
        self.room_repo = room_repo
        self.link_repo = ShareLinkRepository(session=session)
        self.entitlement_guard = entitlement_guard
        self.redis = redis_client
        self.room_service = room_service
        self.summary_service = summary_service

    async def create(
        self,
        host: User,
        room_id: str,
        *,
        expires_in_days: int | None,
        include_summary: bool,
        allow_download: bool,
        now: datetime | None = None,
    ) -> CreatedShareLink:
        """Create a view-only share link for an ENDED room (returns raw URL once)."""
        current_time = ensure_utc(now) if now is not None else datetime.now(UTC)
        room, transcript = await self._validate_create_preconditions(
            host=host,
            room_id=room_id,
            allow_download=allow_download,
            now=current_time,
        )
        token = secrets.token_urlsafe(32)
        link = TranscriptShareLink(
            room_id=room.id,
            created_by=host.id,
            token_hash=hash_share_token(token),
            token_hint=token[-4:],
            include_summary=include_summary,
            allow_download=allow_download,
            expires_at=_resolve_link_expiry(
                now=current_time,
                expires_in_days=expires_in_days,
                transcript_expires_at=transcript.expires_at,
            ),
            created_at=current_time,
        )
        await self.link_repo.add(link)
        await self.session.commit()
        await self.session.refresh(link)
        base_url = get_settings().frontend_base_url.rstrip("/")
        return CreatedShareLink(link=link, url=f"{base_url}/s/{token}")

    async def _validate_create_preconditions(
        self,
        *,
        host: User,
        room_id: str,
        allow_download: bool,
        now: datetime,
    ) -> tuple[Room, RoomTranscript]:
        # Lock the room row first so concurrent creates cannot exceed the 10-link cap.
        room = await self.room_repo.get_by_id_for_update(room_id)
        if room is None:
            raise RoomNotFoundException(f"Room '{room_id}' not found")
        if room.host_id != host.id:
            raise RoomAccessForbiddenException()
        if room.status != "ENDED":
            raise RoomNotEndedException()

        transcript = room.transcripts[-1] if room.transcripts else None
        if transcript is None:
            raise TranscriptNotFoundException()
        if _is_transcript_deleted(transcript, now):
            raise TranscriptDeletedException()

        if allow_download:
            await self.entitlement_guard.require_feature(host.id, "allowListenerDownload")

        active_count = await self.link_repo.count_active(room.id, now)
        if active_count >= MAX_ACTIVE_SHARE_LINKS_PER_ROOM:
            raise ShareLinkLimitReachedException(limit=MAX_ACTIVE_SHARE_LINKS_PER_ROOM)
        return room, transcript

    async def list(self, host: User, room_id: str) -> list[TranscriptShareLink]:
        """List all share links for a Host-owned room, newest first."""
        await self._require_owned_room(host.id, room_id)
        return list(await self.link_repo.list_for_room(room_id))

    async def revoke(self, host: User, room_id: str, link_id: uuid.UUID) -> None:
        """Idempotently revoke a share link owned by the Host."""
        await self._require_owned_room(host.id, room_id)
        link = await self.link_repo.get_for_room(room_id, link_id)
        if link is None:
            raise ShareLinkNotFoundException()
        if link.revoked_at is not None:
            return
        link.revoked_at = datetime.now(UTC)
        await self.session.commit()

    async def check_rate_limit(
        self, client_ip: str, *, now: datetime | None = None
    ) -> None:
        """Enforce 60 req/min/IP via Redis fixed window; fail open on Redis errors."""
        if self.redis is None:
            return
        current_time = ensure_utc(now) if now is not None else datetime.now(UTC)
        epoch_sec = int(current_time.timestamp())
        minute_bucket = epoch_sec // 60
        key = f"share_link:rl:{client_ip}:{minute_bucket}"
        try:
            async with self.redis.pipeline(transaction=True) as pipe:
                pipe.incr(key)
                pipe.expire(key, 60, nx=True)
                count, _ = await pipe.execute()
        except RedisError as exc:
            logger.warning("Share link rate-limit Redis error (fail-open): %s", exc)
            return
        if int(count) > PUBLIC_RATE_LIMIT_PER_MINUTE:
            retry_after = max(1, 60 - (epoch_sec % 60))
            raise ShareLinkRateLimitedException(retry_after=retry_after)

    async def resolve(
        self, token: str, *, now: datetime | None = None
    ) -> tuple[TranscriptShareLink, Room, RoomTranscript]:
        """Resolve an active share token without caching so revokes apply immediately."""
        if not token:
            raise ShareLinkNotFoundException()
        current_time = ensure_utc(now) if now is not None else datetime.now(UTC)
        link = await self.link_repo.get_active_by_hash(hash_share_token(token), current_time)
        if link is None:
            raise ShareLinkNotFoundException()
        room = await self.room_repo.get_by_id(link.room_id)
        if room is None:
            raise ShareLinkNotFoundException()
        transcript = room.transcripts[-1] if room.transcripts else None
        if transcript is None or _is_transcript_deleted(transcript, current_time):
            raise ShareLinkNotFoundException()
        return link, room, transcript

    async def open_metadata(
        self, token: str, *, now: datetime | None = None
    ) -> SharedTranscriptMetadata:
        """Return SCR-07 header metadata and record access count best-effort."""
        current_time = ensure_utc(now) if now is not None else datetime.now(UTC)
        link, room, transcript = await self.resolve(token, now=current_time)

        export_formats: list[str] = []
        if link.allow_download:
            resolved = await self.entitlement_guard.get_entitlements(room.host_id)
            allowed = set(resolved.entitlements.export_formats)
            if transcript.export_formats:
                allowed |= set(transcript.export_formats)
            export_formats = _order_export_formats(allowed)

        summary_available = (
            link.include_summary
            and summary_status_for(transcript, now=current_time) == "READY"
        )
        await self._record_access_best_effort(link.id, current_time)
        return SharedTranscriptMetadata(
            room_title=room.title,
            source_lang=room.source_language,
            target_langs=list(room.target_languages or []),
            started_at=room.started_at,
            ended_at=room.ended_at,
            total_duration_sec=room.total_duration_sec,
            export_status=transcript_status_for(transcript, now=current_time),
            summary_available=summary_available,
            include_summary=link.include_summary,
            allow_download=link.allow_download,
            export_formats=export_formats,
            link_expires_at=link.expires_at,
        )

    async def list_segments(
        self,
        token: str,
        *,
        lang: str | None,
        after_seq: int,
        limit: int,
    ) -> tuple[str, str, Sequence[dict[str, object]]]:
        """Read transcript segments as the room's Host without touching wallets."""
        _link, room, _transcript = await self.resolve(token)
        resolved_lang, segments = await self.room_service.list_transcript_segments(
            room.id,
            host_id=room.host_id,
            listener_room_id=None,
            lang=lang,
            after_seq=after_seq,
            limit=limit,
        )
        return room.id, resolved_lang, segments

    async def read_summary(self, token: str, *, lang: str | None) -> dict[str, object]:
        """Read cached AI summary as the room's Host without invoking Bedrock."""
        link, room, _transcript = await self.resolve(token)
        if not link.include_summary:
            raise SummaryNotFoundException()
        return await self.summary_service.read(
            room.id,
            host_id=room.host_id,
            listener_room_id=None,
            lang=lang,
        )

    async def create_download(
        self, token: str, *, fmt: str, lang: str | None
    ) -> TranscriptDownloadResponse:
        """Issue a presigned S3 download URL when allow_download is enabled."""
        link, room, _transcript = await self.resolve(token)
        if not link.allow_download:
            raise TranscriptDownloadNotAllowedException(
                "Transcript download is not enabled for this share link"
            )
        return await self.room_service.create_transcript_download(
            room.id,
            host_id=room.host_id,
            listener_room_id=None,
            fmt=fmt,
            lang=lang,
        )

    async def _record_access_best_effort(self, link_id: uuid.UUID, now: datetime) -> None:
        try:
            await self.link_repo.record_access(link_id, now)
            await self.session.commit()
        except SQLAlchemyError as exc:
            await self.session.rollback()
            logger.warning("Best-effort share link access update failed: %s", exc)

    async def _require_owned_room(self, host_id: str, room_id: str) -> Room:
        room = await self.room_repo.get_by_id(room_id)
        if room is None:
            raise RoomNotFoundException(f"Room '{room_id}' not found")
        if room.host_id != host_id:
            raise RoomAccessForbiddenException()
        return room
