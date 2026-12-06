"""Unit tests for ShareLinkService (app.services.share_link_service)."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import fakeredis.aioredis
import pytest
from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import (
    RoomAccessForbiddenException,
    RoomNotEndedException,
    ShareLinkLimitReachedException,
    ShareLinkNotFoundException,
    ShareLinkRateLimitedException,
    SummaryNotFoundException,
    TranscriptDeletedException,
    TranscriptDownloadNotAllowedException,
    TranscriptNotFoundException,
    UpgradeRequiredException,
)
from app.integrations.s3 import MockS3Client
from app.models.plan import Subscription
from app.models.room import Room, RoomTranscript, TranscriptShareLink
from app.models.user import User
from app.repositories.plan_repository import PlanRepository
from app.repositories.room_repository import RoomRepository
from app.repositories.wallet_repository import WalletRepository
from app.services.ai_summary_service import AiSummaryService
from app.services.entitlement_guard import EntitlementGuard
from app.services.room_service import RoomService
from app.services.share_link_service import ShareLinkService
from app.utils.time import ensure_utc


async def _seed_host_room(
    db_session: AsyncSession,
    *,
    suffix: str,
    plan_code: str = "PRO",
    room_status: str = "ENDED",
    with_transcript: bool = True,
    export_status: str = "READY",
    transcript_expires_at: datetime | None = None,
    summary_status: str = "READY",
    summary_s3_key: str | None = None,
    export_formats: list[str] | None = None,
) -> tuple[User, Room, RoomTranscript | None]:
    plan_repo = PlanRepository(db_session)
    await plan_repo.seed_default_catalog()
    plan = await plan_repo.get_plan_by_code(plan_code)
    assert plan is not None
    now = datetime.now(UTC)
    host = User(id=f"host-sls-{suffix}", email=f"sls-{suffix}@example.com")
    db_session.add(host)
    await db_session.flush()

    db_session.add(
        Subscription(
            host_id=host.id,
            plan_id=plan.id,
            status="ACTIVE",
            current_period_start=now - timedelta(days=1),
            current_period_end=now + timedelta(days=29),
        )
    )

    room = Room(
        id=f"rm-sls-{suffix}",
        host_id=host.id,
        room_code=f"SL-{suffix[:12]}",
        title="Share Link Service Room",
        source_language="en-US",
        target_languages=["vi-VN"],
        status=room_status,
        host_token_hash=f"hash-{suffix}",
        started_at=now - timedelta(minutes=20),
        ended_at=now - timedelta(minutes=5) if room_status == "ENDED" else None,
        total_duration_sec=900,
    )
    db_session.add(room)

    tr: RoomTranscript | None = None
    if with_transcript:
        tr = RoomTranscript(
            room_id=room.id,
            export_status=export_status,
            s3_key_master=f"transcripts/{room.id}/master.json",
            export_formats=export_formats if export_formats is not None else ["txt", "md", "srt"],
            summary_status=summary_status,
            summary_s3_key=summary_s3_key,
            expires_at=transcript_expires_at,
        )
        db_session.add(tr)

    await db_session.commit()
    return host, room, tr


def _build_service(
    db_session: AsyncSession,
    *,
    redis_client: fakeredis.aioredis.FakeRedis | None = None,
    s3_client: MockS3Client | None = None,
) -> ShareLinkService:
    s3 = s3_client or MockS3Client()
    room_repo = RoomRepository(db_session)
    wallet_repo = WalletRepository(db_session)
    plan_repo = PlanRepository(db_session)
    guard = EntitlementGuard(plan_repo, redis_client)
    room_service = RoomService(
        room_repo=room_repo,
        wallet_repo=wallet_repo,
        entitlement_guard=guard,
        redis_client=redis_client,
        s3_client=s3,
    )
    summary_service = AiSummaryService(
        session=db_session,
        entitlement_guard=guard,
        redis_client=redis_client,
        s3=s3,
    )
    return ShareLinkService(
        session=db_session,
        room_repo=room_repo,
        entitlement_guard=guard,
        redis_client=redis_client,
        room_service=room_service,
        summary_service=summary_service,
    )


async def test_create_stores_only_hash_and_caps_expiry(db_session: AsyncSession) -> None:
    now = datetime.now(UTC)
    host, room, _ = await _seed_host_room(
        db_session,
        suffix="create-cap",
        plan_code="BUSINESS",
        transcript_expires_at=now + timedelta(days=5),
    )
    svc = _build_service(db_session)

    created = await svc.create(
        host,
        room.id,
        expires_in_days=30,
        include_summary=True,
        allow_download=True,
        now=now,
    )
    token = created.url.rsplit("/s/", 1)[-1]
    assert created.url.endswith(f"/s/{token}")
    assert created.link.token_hint == token[-4:]
    assert created.link.token_hash == hashlib.sha256(token.encode("utf-8")).hexdigest()
    assert ensure_utc(created.link.expires_at) <= now + timedelta(days=5, seconds=1)

    # NULL transcript.expires_at caps NULL / 30d at 30 days
    host2, room2, _ = await _seed_host_room(
        db_session,
        suffix="create-null",
        plan_code="PRO",
        transcript_expires_at=None,
    )
    created_null = await svc.create(
        host2,
        room2.id,
        expires_in_days=None,
        include_summary=False,
        allow_download=False,
        now=now,
    )
    assert ensure_utc(created_null.link.expires_at) == now + timedelta(days=30)


async def test_create_rejections(db_session: AsyncSession) -> None:
    now = datetime.now(UTC)
    host_active, room_active, _ = await _seed_host_room(
        db_session, suffix="rej-act", room_status="ACTIVE"
    )
    host_no_tr, room_no_tr, _ = await _seed_host_room(
        db_session, suffix="rej-notr", with_transcript=False
    )
    host_del, room_del, _ = await _seed_host_room(
        db_session, suffix="rej-del", export_status="DELETED"
    )
    host_pro, room_pro, _ = await _seed_host_room(
        db_session,
        suffix="rej-pro",
        plan_code="PRO",
        transcript_expires_at=now + timedelta(days=10),
    )
    other_host = User(id="other-host-sls", email="other-sls@example.com")
    db_session.add(other_host)
    await db_session.commit()

    svc = _build_service(db_session)

    with pytest.raises(RoomNotEndedException):
        await svc.create(
            host_active,
            room_active.id,
            expires_in_days=7,
            include_summary=True,
            allow_download=False,
        )
    with pytest.raises(TranscriptNotFoundException):
        await svc.create(
            host_no_tr, room_no_tr.id, expires_in_days=7, include_summary=True, allow_download=False
        )
    with pytest.raises(TranscriptDeletedException):
        await svc.create(
            host_del, room_del.id, expires_in_days=7, include_summary=True, allow_download=False
        )
    with pytest.raises(UpgradeRequiredException):
        await svc.create(
            host_pro, room_pro.id, expires_in_days=7, include_summary=True, allow_download=True
        )
    with pytest.raises(RoomAccessForbiddenException):
        await svc.create(
            other_host, room_pro.id, expires_in_days=7, include_summary=True, allow_download=False
        )

    # 10 active links max, 11th raises 409
    for _ in range(10):
        await svc.create(
            host_pro, room_pro.id, expires_in_days=7, include_summary=True, allow_download=False
        )
    with pytest.raises(ShareLinkLimitReachedException):
        await svc.create(
            host_pro, room_pro.id, expires_in_days=7, include_summary=True, allow_download=False
        )


async def test_revoke_is_idempotent_and_invalid_tokens_share_404(
    db_session: AsyncSession,
) -> None:
    now = datetime.now(UTC)
    host, room, tr = await _seed_host_room(
        db_session,
        suffix="rev-404",
        transcript_expires_at=now + timedelta(days=10),
    )
    svc = _build_service(db_session)
    created = await svc.create(
        host, room.id, expires_in_days=7, include_summary=True, allow_download=False, now=now
    )
    token = created.url.rsplit("/s/", 1)[-1]

    await svc.revoke(host, room.id, created.link.id)
    await svc.revoke(host, room.id, created.link.id)  # idempotent

    with pytest.raises(ShareLinkNotFoundException) as revoked_exc:
        await svc.resolve(token)
    with pytest.raises(ShareLinkNotFoundException) as unknown_exc:
        await svc.resolve("nonexistent-token-value")
    assert revoked_exc.value.error_code == unknown_exc.value.error_code
    assert revoked_exc.value.message == unknown_exc.value.message

    # Expired link -> same 404
    created_exp = await svc.create(
        host, room.id, expires_in_days=1, include_summary=True, allow_download=False, now=now
    )
    exp_token = created_exp.url.rsplit("/s/", 1)[-1]
    with pytest.raises(ShareLinkNotFoundException):
        await svc.resolve(exp_token, now=now + timedelta(days=2))

    # Deleted transcript -> same 404
    created_live = await svc.create(
        host, room.id, expires_in_days=7, include_summary=True, allow_download=False, now=now
    )
    live_token = created_live.url.rsplit("/s/", 1)[-1]
    assert tr is not None
    tr.export_status = "DELETED"
    await db_session.commit()
    with pytest.raises(ShareLinkNotFoundException):
        await svc.resolve(live_token, now=now)


async def test_open_metadata_summary_and_download_guard(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = datetime.now(UTC)
    s3 = MockS3Client()
    room_id = "rm-sls-pub"
    summary_key = f"transcripts/{room_id}/summary/gen-1.json"
    await s3.upload_bytes(
        summary_key,
        (
            b'{"roomId":"rm-sls-pub","roomTitle":"Share Link Service Room",'
            b'"generatedAt":"2026-12-09T10:00:00Z","sourceLang":"en-US",'
            b'"summariesByLang":{"en-US":{"overview":"Summary","keyTakeaways":[],"actionItems":[]}}}'
        ),
    )
    host, room, _ = await _seed_host_room(
        db_session,
        suffix="pub",
        plan_code="PRO",
        transcript_expires_at=now + timedelta(days=10),
        summary_status="READY",
        summary_s3_key=summary_key,
    )
    svc = _build_service(db_session, s3_client=s3)
    created = await svc.create(
        host, room.id, expires_in_days=7, include_summary=True, allow_download=False, now=now
    )
    token = created.url.rsplit("/s/", 1)[-1]

    meta = await svc.open_metadata(token, now=now)
    assert meta.room_title == room.title
    assert meta.export_formats == []
    assert meta.summary_available is True

    refreshed = (
        await db_session.execute(
            select(TranscriptShareLink).where(TranscriptShareLink.id == created.link.id)
        )
    ).scalar_one()
    assert refreshed.access_count == 1

    # read_summary never invokes Bedrock
    bedrock_called = False

    def _fail_bedrock(*_args: object, **_kwargs: object) -> None:
        nonlocal bedrock_called
        bedrock_called = True

    monkeypatch.setattr(svc.summary_service, "generate", _fail_bedrock)
    summary = await svc.read_summary(token, lang="en-US")
    assert summary["roomTitle"] == room.title
    assert bedrock_called is False

    # create_download blocked before any S3 call when allow_download=False
    s3_spy = AsyncMock(side_effect=AssertionError("S3 must not be called"))
    monkeypatch.setattr(s3, "generate_presigned_download_url", s3_spy)
    with pytest.raises(TranscriptDownloadNotAllowedException):
        await svc.create_download(token, fmt="txt", lang=None)
    assert s3_spy.call_count == 0

    # include_summary=False -> 404 on summary
    no_sum = await svc.create(
        host, room.id, expires_in_days=7, include_summary=False, allow_download=False, now=now
    )
    with pytest.raises(SummaryNotFoundException):
        await svc.read_summary(no_sum.url.rsplit("/s/", 1)[-1], lang=None)


async def test_rate_limit_60_per_min_and_fail_open_on_redis_error(
    db_session: AsyncSession,
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    svc = _build_service(db_session, redis_client=redis)
    now = datetime(2026, 12, 9, 10, 0, 15, tzinfo=UTC)

    for _ in range(60):
        await svc.check_rate_limit("203.0.113.5", now=now)
    with pytest.raises(ShareLinkRateLimitedException) as exc_info:
        await svc.check_rate_limit("203.0.113.5", now=now)
    assert exc_info.value.details == {"retryAfter": 45}
    await redis.aclose()

    class _BrokenPipeline:
        async def __aenter__(self) -> _BrokenPipeline:
            return self

        async def __aexit__(self, *_args: object) -> None:
            return None

        def incr(self, _key: str) -> None:
            return None

        def expire(self, _key: str, _ttl: int, *, nx: bool = False) -> None:
            return None

        async def execute(self) -> list[int]:
            raise RedisError("redis down")

    class _BrokenRedis:
        def pipeline(self, *, transaction: bool = True) -> _BrokenPipeline:
            _ = transaction
            return _BrokenPipeline()

    svc_broken = _build_service(db_session, redis_client=_BrokenRedis())  # type: ignore[arg-type]
    await svc_broken.check_rate_limit("203.0.113.5", now=now)
