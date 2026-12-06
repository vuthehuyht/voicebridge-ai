"""Unit tests for ShareLinkRepository (app.repositories.share_link_repository)."""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.room import Room, TranscriptShareLink
from app.models.user import User
from app.repositories.share_link_repository import ShareLinkRepository


async def _seed_room(db_session: AsyncSession, suffix: str) -> tuple[User, Room]:
    user = User(id=f"host-sl-{suffix}", email=f"sl-{suffix}@example.com")
    room = Room(
        id=f"rm-sl-{suffix}",
        host_id=user.id,
        title="Share Repo Room",
        source_language="en-US",
        target_languages=["vi-VN"],
        status="ENDED",
        host_token_hash=f"hash-{suffix}",
    )
    db_session.add_all([user, room])
    await db_session.flush()
    return user, room


async def test_count_active_and_get_active_by_hash_filter_revoked_and_expired(
    db_session: AsyncSession,
) -> None:
    user, room = await _seed_room(db_session, "active")
    repo = ShareLinkRepository(session=db_session)
    now = datetime.now(UTC)

    active = TranscriptShareLink(
        room_id=room.id,
        created_by=user.id,
        token_hash="1" * 64,
        token_hint="0001",
        expires_at=now + timedelta(days=3),
    )
    revoked = TranscriptShareLink(
        room_id=room.id,
        created_by=user.id,
        token_hash="2" * 64,
        token_hint="0002",
        expires_at=now + timedelta(days=3),
        revoked_at=now - timedelta(minutes=1),
    )
    expired = TranscriptShareLink(
        room_id=room.id,
        created_by=user.id,
        token_hash="3" * 64,
        token_hint="0003",
        expires_at=now - timedelta(minutes=1),
    )
    await repo.add(active)
    await repo.add(revoked)
    await repo.add(expired)
    await db_session.flush()

    assert await repo.count_active(room.id, now) == 1
    assert await repo.get_active_by_hash("1" * 64, now) is not None
    assert await repo.get_active_by_hash("2" * 64, now) is None
    assert await repo.get_active_by_hash("3" * 64, now) is None


async def test_list_for_room_newest_first_and_get_for_room(db_session: AsyncSession) -> None:
    user, room = await _seed_room(db_session, "list")
    repo = ShareLinkRepository(session=db_session)
    now = datetime.now(UTC)

    older = TranscriptShareLink(
        room_id=room.id,
        created_by=user.id,
        token_hash="4" * 64,
        token_hint="old1",
        expires_at=now + timedelta(days=7),
        created_at=now - timedelta(hours=2),
    )
    newer = TranscriptShareLink(
        room_id=room.id,
        created_by=user.id,
        token_hash="5" * 64,
        token_hint="new1",
        expires_at=now + timedelta(days=7),
        created_at=now - timedelta(hours=1),
    )
    await repo.add(older)
    await repo.add(newer)
    await db_session.flush()

    items = await repo.list_for_room(room.id)
    assert [item.token_hint for item in items] == ["new1", "old1"]
    assert await repo.get_for_room(room.id, newer.id) is not None
    assert await repo.get_for_room("other-room", newer.id) is None
    assert await repo.get_for_room(room.id, uuid.uuid4()) is None


async def test_revoke_all_for_room_only_touches_active_links(db_session: AsyncSession) -> None:
    user, room = await _seed_room(db_session, "revoke-all")
    repo = ShareLinkRepository(session=db_session)
    now = datetime.now(UTC)
    already_revoked_at = now - timedelta(hours=5)

    active = TranscriptShareLink(
        room_id=room.id,
        created_by=user.id,
        token_hash="6" * 64,
        token_hint="act1",
        expires_at=now + timedelta(days=7),
    )
    already_revoked = TranscriptShareLink(
        room_id=room.id,
        created_by=user.id,
        token_hash="7" * 64,
        token_hint="rev1",
        expires_at=now + timedelta(days=7),
        revoked_at=already_revoked_at,
    )
    await repo.add(active)
    await repo.add(already_revoked)
    await db_session.flush()

    from app.utils.time import ensure_utc

    revoked_count = await repo.revoke_all_for_room(room.id, now)
    assert revoked_count == 1
    await db_session.refresh(active)
    await db_session.refresh(already_revoked)
    assert active.revoked_at is not None
    assert ensure_utc(already_revoked.revoked_at) == already_revoked_at


async def test_record_access_increments_count_and_timestamp(db_session: AsyncSession) -> None:
    user, room = await _seed_room(db_session, "access")
    repo = ShareLinkRepository(session=db_session)
    now = datetime.now(UTC)

    link = TranscriptShareLink(
        room_id=room.id,
        created_by=user.id,
        token_hash="8" * 64,
        token_hint="acc1",
        expires_at=now + timedelta(days=7),
    )
    await repo.add(link)
    await db_session.flush()

    await repo.record_access(link.id, now)
    await db_session.refresh(link)
    assert link.access_count == 1
    assert link.last_accessed_at is not None
