"""Unit tests for Room, RoomTranscript, and UsageLedger ORM models (app.models.room)."""

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.room import Room, RoomTranscript, UsageLedger
from app.models.user import User


async def test_room_lifecycle_and_usage_ledger(db_session: AsyncSession) -> None:
    user_id = "room-host-sub"
    room_id = "test-room-uuid"
    user = User(id=user_id, email="room_host@example.com")
    room = Room(
        id=room_id,
        host_id=user_id,
        title="Quarterly Review 2026",
        source_language="vi-VN",
        target_languages=["en-US"],
        status="ACTIVE",
        host_token_hash="hash123",
        started_at=datetime.now(UTC),
    )
    transcript = RoomTranscript(
        room_id=room_id,
        s3_key_master=f"transcripts/{room_id}/master.json",
        summary_status="READY",
        summary_cost_usd=Decimal("0.0500"),
    )
    ledger = UsageLedger(
        room_id=room_id,
        interval_index=1,
        start_time=datetime.now(UTC),
        end_time=datetime.now(UTC),
        audio_seconds=Decimal("10.00"),
        stt_cost=Decimal("0.004000"),
        total_cost=Decimal("0.006500"),
    )

    db_session.add_all([user, room, transcript, ledger])
    await db_session.flush()

    stmt = select(Room).where(Room.id == room_id)
    fetched_room = (await db_session.execute(stmt)).scalar_one()
    assert fetched_room.title == "Quarterly Review 2026"
    assert len(fetched_room.transcripts) == 1
    assert len(fetched_room.usage_ledgers) == 1
    assert fetched_room.transcripts[0].summary_status == "READY"


async def test_room_ep03_tier_fields_and_usage_ledger_credit_columns(
    db_session: AsyncSession,
) -> None:
    from datetime import UTC, datetime, timedelta

    user = User(id="host-room-ep03", email="room_ep03@example.com")
    now = datetime.now(UTC)
    room = Room(
        id="rm-ep03-1",
        host_id=user.id,
        room_code="123-456",
        title="Enterprise Townhall",
        mode="BROADCAST",
        max_listeners=1000,
        allow_listener_download=True,
        scheduled_start_at=now + timedelta(hours=2),
        branding_config={"primaryColor": "#4f46e5"},
        tts_voice_config={"vi-VN": "vi-VN-HoaiMyNeural"},
        profanity_filter_enabled=True,
        speaker_ids=[user.id, "cohost-1"],
        total_credits_used=Decimal("42.50"),
        total_duration_sec=180,
        host_token_hash="hash-ep03",
    )
    transcript = RoomTranscript(
        room_id=room.id,
        expires_at=now + timedelta(days=90),
    )
    ledger = UsageLedger(
        room_id=room.id,
        interval_index=1,
        start_time=now,
        end_time=now + timedelta(seconds=15),
        duration_seconds=Decimal("15.00"),
        listener_seconds=150,
        audio_seconds=Decimal("12.40"),
        total_cost=Decimal("0.015000"),
        credits_deducted=Decimal("3.25"),
        deducted_breakdown={"promo": "3.25", "plan": "0.00", "topup": "0.00"},
    )
    db_session.add_all([user, room, transcript, ledger])
    await db_session.flush()

    assert room.room_code == "123-456"
    assert room.total_credits_used == Decimal("42.50")
    assert transcript.expires_at is not None
    assert ledger.credits_deducted == Decimal("3.25")
    assert ledger.listener_seconds == 150


async def test_usage_ledger_interval_index_is_unique_per_room(db_session: AsyncSession) -> None:
    user = User(id="host-interval-uq", email="interval_uq@example.com")
    rooms = [
        Room(
            id=room_id,
            host_id=user.id,
            title="Interval uniqueness",
            source_language="vi-VN",
            target_languages=["en-US"],
            status="ACTIVE",
            host_token_hash="hash-uq",
        )
        for room_id in ("rm-interval-a", "rm-interval-b")
    ]

    def _interval(room_id: str) -> UsageLedger:
        now = datetime.now(UTC)
        return UsageLedger(
            room_id=room_id,
            interval_index=1,
            start_time=now,
            end_time=now,
            audio_seconds=Decimal("1.00"),
            total_cost=Decimal("0.000100"),
        )

    # The same index in another room is fine; a second one in the same room is not.
    db_session.add_all([user, *rooms, _interval("rm-interval-a"), _interval("rm-interval-b")])
    await db_session.flush()

    db_session.add(_interval("rm-interval-a"))
    with pytest.raises(IntegrityError):
        await db_session.flush()
    await db_session.rollback()
