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


async def test_usage_ledger_flush_token_is_unique_but_optional(db_session: AsyncSession) -> None:
    user = User(id="host-flush-token", email="flush_token@example.com")
    room = Room(
        id="rm-flush-token",
        host_id=user.id,
        title="Flush token uniqueness",
        source_language="vi-VN",
        target_languages=["en-US"],
        status="ACTIVE",
        host_token_hash="hash-ft",
    )

    def _row(index: int, token: str | None) -> UsageLedger:
        now = datetime.now(UTC)
        return UsageLedger(
            room_id=room.id,
            interval_index=index,
            flush_token=token,
            start_time=now,
            end_time=now,
            audio_seconds=Decimal("1.00"),
            total_cost=Decimal("0.000100"),
        )

    # Rows written before the usage journal have no token, and any number of them may exist.
    db_session.add_all([user, room, _row(1, None), _row(2, None), _row(3, "claim-a")])
    await db_session.flush()

    # A second row for the same journal claim would bill that usage twice.
    db_session.add(_row(4, "claim-a"))
    with pytest.raises(IntegrityError):
        await db_session.flush()
    await db_session.rollback()


async def test_usage_ledger_journal_seqs_round_trip(db_session: AsyncSession) -> None:
    user = User(id="host-journal-seqs", email="journal_seqs@example.com")
    room = Room(
        id="rm-journal-seqs",
        host_id=user.id,
        title="Journal seqs",
        source_language="vi-VN",
        target_languages=["en-US"],
        status="ACTIVE",
        host_token_hash="hash-js",
    )
    now = datetime.now(UTC)
    common = {
        "room_id": room.id,
        "start_time": now,
        "end_time": now,
        "audio_seconds": Decimal("1.00"),
        "total_cost": Decimal("0.000100"),
    }
    db_session.add_all(
        [
            user,
            room,
            UsageLedger(interval_index=1, journal_seqs={"session-a": 4}, **common),
            UsageLedger(interval_index=2, **common),
        ]
    )
    await db_session.flush()
    db_session.expire_all()

    stmt = (
        select(UsageLedger.journal_seqs)
        .where(UsageLedger.room_id == "rm-journal-seqs")
        .order_by(UsageLedger.interval_index)
    )
    assert list((await db_session.execute(stmt)).scalars()) == [
        {"session-a": 4},
        None,
    ]


async def test_room_transcript_is_unique_per_room_and_has_export_defaults(
    db_session: AsyncSession,
) -> None:
    user = User(id="host-tr-uq", email="tr_uq@example.com")
    room = Room(
        id="rm-tr-uq",
        host_id=user.id,
        title="Transcript Unique",
        source_language="vi-VN",
        target_languages=["en-US"],
        status="ENDED",
        host_token_hash="hash-tr-uq",
    )
    first = RoomTranscript(room_id=room.id)
    db_session.add_all([user, room, first])
    await db_session.flush()

    assert first.export_status == "PENDING"
    assert first.export_attempts == 0
    assert first.next_retry_at is None
    assert first.export_error is None

    db_session.add(RoomTranscript(room_id=room.id))
    with pytest.raises(IntegrityError):
        await db_session.flush()
    await db_session.rollback()


async def test_room_transcript_export_formats_round_trip(db_session: AsyncSession) -> None:
    user = User(id="host-tr-fmt", email="tr_fmt@example.com")
    r1 = Room(
        id="rm-tr-fmt-1",
        host_id=user.id,
        title="Fmt 1",
        source_language="vi-VN",
        target_languages=["en-US"],
        status="ENDED",
        host_token_hash="hash-f1",
    )
    r2 = Room(
        id="rm-tr-fmt-2",
        host_id=user.id,
        title="Fmt 2",
        source_language="vi-VN",
        target_languages=["en-US"],
        status="ENDED",
        host_token_hash="hash-f2",
    )
    t1 = RoomTranscript(room_id=r1.id, export_formats=["txt", "md"])
    t2 = RoomTranscript(room_id=r2.id, export_formats=None)
    db_session.add_all([user, r1, r2, t1, t2])
    await db_session.flush()
    r1_id, r2_id = r1.id, r2.id
    db_session.expire_all()

    rows = list(
        (
            await db_session.execute(
                select(RoomTranscript.export_formats)
                .where(RoomTranscript.room_id.in_([r1_id, r2_id]))
                .order_by(RoomTranscript.room_id)
            )
        ).scalars()
    )
    assert rows == [["txt", "md"], None]


async def test_room_transcript_summary_defaults(db_session: AsyncSession) -> None:
    user = User(id="host-sum-def", email="sum_def@example.com")
    room = Room(
        id="rm-sum-def",
        host_id=user.id,
        title="Summary Defaults",
        source_language="vi-VN",
        target_languages=["en-US"],
        status="ENDED",
        host_token_hash="hash-sd",
    )
    transcript = RoomTranscript(room_id=room.id)
    db_session.add_all([user, room, transcript])
    await db_session.flush()

    assert transcript.summary_status == "NONE"
    assert transcript.summary_started_at is None


async def test_credit_ledger_ai_summary_unique_per_room(db_session: AsyncSession) -> None:
    from app.models.plan import CreditLedger

    user = User(id="host-sum-uq", email="sum_uq@example.com")
    db_session.add(user)
    await db_session.flush()

    db_session.add(
        CreditLedger(
            host_id=user.id,
            event_type="AI_SUMMARY",
            reference_id="rm_1",
            description="AI summary 1",
            credits_delta=Decimal("-15.00"),
            bucket_breakdown={"promo": "-15.00", "plan": "0.00", "topup": "0.00"},
            balance_after=Decimal("85.00"),
        )
    )
    await db_session.flush()

    db_session.add(
        CreditLedger(
            host_id=user.id,
            event_type="AI_SUMMARY",
            reference_id="rm_1",
            description="AI summary duplicate",
            credits_delta=Decimal("-15.00"),
            bucket_breakdown={"promo": "-15.00", "plan": "0.00", "topup": "0.00"},
            balance_after=Decimal("70.00"),
        )
    )
    with pytest.raises(IntegrityError):
        await db_session.flush()
    await db_session.rollback()

    # Non-AI_SUMMARY event types (e.g. GRANT_TOPUP) may repeat the same reference_id.
    db_session.add(user)
    await db_session.flush()
    db_session.add_all(
        [
            CreditLedger(
                host_id=user.id,
                event_type="GRANT_TOPUP",
                reference_id="rm_1",
                description="Topup 1",
                credits_delta=Decimal("50.00"),
                bucket_breakdown={"promo": "0.00", "plan": "0.00", "topup": "50.00"},
                balance_after=Decimal("50.00"),
            ),
            CreditLedger(
                host_id=user.id,
                event_type="GRANT_TOPUP",
                reference_id="rm_1",
                description="Topup 2",
                credits_delta=Decimal("50.00"),
                bucket_breakdown={"promo": "0.00", "plan": "0.00", "topup": "50.00"},
                balance_after=Decimal("100.00"),
            ),
        ]
    )
    await db_session.flush()


async def test_transcript_share_link_defaults_and_cascade_delete(
    db_session: AsyncSession,
) -> None:
    from datetime import timedelta

    from app.models.room import TranscriptShareLink

    now = datetime.now(UTC)
    user = User(id="host-share-model-1", email="share_model@example.com")
    room = Room(
        id="rm-share-model-1",
        host_id=user.id,
        title="Share Model Room",
        source_language="en-US",
        target_languages=["vi-VN"],
        status="ENDED",
        host_token_hash="hash-share-model",
    )
    link = TranscriptShareLink(
        room_id=room.id,
        created_by=user.id,
        token_hash="a" * 64,
        token_hint="wxyz",
        expires_at=now + timedelta(days=7),
    )
    db_session.add_all([user, room, link])
    await db_session.flush()

    assert link.include_summary is True
    assert link.allow_download is False
    assert link.access_count == 0
    assert link.revoked_at is None
    assert link.last_accessed_at is None

    await db_session.delete(room)
    await db_session.flush()

    remaining = (
        await db_session.execute(
            select(TranscriptShareLink).where(TranscriptShareLink.room_id == room.id)
        )
    ).scalar_one_or_none()
    assert remaining is None


async def test_usage_ledger_analytics_columns_defaults_and_round_trip(
    db_session: AsyncSession,
) -> None:
    user = User(id="host-ul-analytics", email="ul_analytics@example.com")
    room = Room(
        id="rm-ul-analytics",
        host_id=user.id,
        title="Analytics Columns",
        source_language="vi-VN",
        target_languages=["en-US", "ja-JP"],
        status="ENDED",
        host_token_hash="hash-ula",
    )
    now = datetime.now(UTC)
    default_row = UsageLedger(
        room_id=room.id,
        interval_index=1,
        start_time=now,
        end_time=now,
        audio_seconds=Decimal("5.00"),
        total_cost=Decimal("0.001000"),
    )
    populated_row = UsageLedger(
        room_id=room.id,
        interval_index=2,
        start_time=now,
        end_time=now,
        listener_seconds=45,
        peak_listeners=4,
        language_listener_seconds={"en-US": 30, "ja-JP": 15},
        audio_seconds=Decimal("5.00"),
        total_cost=Decimal("0.001000"),
    )
    db_session.add_all([user, room, default_row, populated_row])
    await db_session.flush()
    db_session.expire_all()

    rows = list(
        (
            await db_session.execute(
                select(UsageLedger)
                .where(UsageLedger.room_id == "rm-ul-analytics")
                .order_by(UsageLedger.interval_index)
            )
        ).scalars()
    )
    assert len(rows) == 2
    assert rows[0].peak_listeners == 0
    assert rows[0].language_listener_seconds == {}
    assert rows[1].peak_listeners == 4
    assert rows[1].language_listener_seconds == {"en-US": 30, "ja-JP": 15}
