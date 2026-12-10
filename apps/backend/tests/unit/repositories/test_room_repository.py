"""Unit tests for RoomRepository (app.repositories.room_repository)."""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.room import Room, RoomTranscript, UsageLedger
from app.models.user import User
from app.repositories.room_repository import RoomRepository


async def test_room_repository_lifecycle_and_ledger(db_session: AsyncSession) -> None:
    repo = RoomRepository(session=db_session)
    host_id = "room-host-201"
    room_id = "room-session-201"

    # Seed User
    user = User(id=host_id, email="room201@example.com")
    db_session.add(user)
    await db_session.flush()

    # Create Room
    room = Room(
        id=room_id,
        host_id=host_id,
        title="Engineering Standup",
        source_language="en-US",
        target_languages=["vi-VN", "ja-JP"],
        status="ACTIVE",
        host_token_hash="token_hash_abc",
        started_at=datetime.now(UTC),
    )
    created_room = await repo.create(room)
    assert created_room.id == room_id
    assert created_room.status == "ACTIVE"

    # List by host
    host_rooms = await repo.list_by_host(host_id=host_id)
    assert len(host_rooms) == 1
    assert host_rooms[0].title == "Engineering Standup"

    # Update status to CLOSED
    now = datetime.now(UTC)
    updated = await repo.update_status(room_id=room_id, status="CLOSED", ended_at=now)
    assert updated is not None
    assert updated.status == "CLOSED"
    assert updated.ended_at is not None

    # Record Transcript
    transcript = RoomTranscript(
        room_id=room_id,
        s3_key_master=f"transcripts/{room_id}/master.json",
        summary_status="PENDING",
    )
    saved_transcript = await repo.save_transcript(transcript)
    assert saved_transcript.room_id == room_id

    # Fetch transcript
    fetched_transcript = await repo.get_transcript_by_room_id(room_id)
    assert fetched_transcript is not None
    assert fetched_transcript.summary_status == "PENDING"

    # Record Usage Ledger
    ledger = UsageLedger(
        room_id=room_id,
        interval_index=1,
        start_time=now,
        end_time=now,
        audio_seconds=Decimal("10.00"),
        stt_cost=Decimal("0.004000"),
        total_cost=Decimal("0.004000"),
    )
    saved_ledger = await repo.record_usage_ledger(ledger)
    assert saved_ledger.interval_index == 1

    # List ledgers
    ledgers = await repo.list_usage_ledgers(room_id)
    assert len(ledgers) == 1
    assert ledgers[0].total_cost == Decimal("0.004000")


async def test_room_repository_has_active_rooms(db_session: AsyncSession) -> None:
    repo = RoomRepository(session=db_session)
    host_a = "host-active-check-a"
    host_b = "host-active-check-b"
    db_session.add_all(
        [
            User(id=host_a, email="hosta@example.com"),
            User(id=host_b, email="hostb@example.com"),
        ]
    )
    await db_session.flush()

    assert await repo.has_active_rooms(host_a) is False

    # Non-active rooms do not trigger active-room guard
    await repo.create(
        Room(
            id="room-idle-a",
            host_id=host_a,
            title="Idle Lobby",
            status="IDLE",
            host_token_hash="hash-1",
        )
    )
    await repo.create(
        Room(
            id="room-closed-a",
            host_id=host_a,
            title="Ended Room",
            status="CLOSED",
            host_token_hash="hash-2",
        )
    )
    assert await repo.has_active_rooms(host_a) is False

    # Adding an ACTIVE room flips only host_a to True
    await repo.create(
        Room(
            id="room-live-a",
            host_id=host_a,
            title="Live Room",
            status="ACTIVE",
            host_token_hash="hash-3",
        )
    )
    assert await repo.has_active_rooms(host_a) is True
    assert await repo.has_active_rooms(host_b) is False

    # Closing the active room clears the guard; PAUSED rooms still block deletion
    await repo.update_status("room-live-a", status="PAUSED")
    assert await repo.has_active_rooms(host_a) is True

    await repo.update_status("room-live-a", status="CLOSED", ended_at=datetime.now(UTC))
    assert await repo.has_active_rooms(host_a) is False


async def test_room_repository_code_lookup_and_open_counts(db_session: AsyncSession) -> None:
    repo = RoomRepository(session=db_session)
    host_id = "host-room-code-1"
    db_session.add(User(id=host_id, email="roomcode@example.com"))
    await db_session.flush()

    await repo.create(
        Room(
            id="rm_code_1",
            host_id=host_id,
            room_code="849-201",
            title="Townhall",
            status="IDLE",
            host_token_hash="h1",
        )
    )
    await repo.create(
        Room(
            id="rm_code_2",
            host_id=host_id,
            room_code="849-202",
            title="Ended Session",
            status="ENDED",
            host_token_hash="h2",
        )
    )

    found = await repo.get_by_room_code("849-201")
    assert found is not None
    assert found.id == "rm_code_1"
    assert await repo.get_by_room_code("999-999") is None

    assert await repo.count_open_rooms_by_host(host_id) == 1
    assert await repo.count_by_host(host_id) == 2
    assert await repo.count_by_host(host_id, status="ENDED") == 1

    ended_only = await repo.list_by_host(host_id, status="ENDED")
    assert [r.id for r in ended_only] == ["rm_code_2"]


async def test_lock_for_update_takes_a_no_key_update_row_lock_on_the_room(
    db_session: AsyncSession,
) -> None:
    from sqlalchemy.dialects import postgresql

    repo = RoomRepository(session=db_session)
    statements: list[str] = []
    real_execute = db_session.execute

    async def _capture(stmt, *args, **kwargs):  # type: ignore[no-untyped-def]
        statements.append(str(stmt.compile(dialect=postgresql.dialect())))
        return await real_execute(stmt, *args, **kwargs)

    db_session.execute = _capture  # type: ignore[method-assign]
    try:
        await repo.lock_for_update("rm-lock-missing")
    finally:
        db_session.execute = real_execute  # type: ignore[method-assign]

    assert len(statements) == 1
    assert "FROM rooms" in statements[0]
    assert statements[0].rstrip().endswith("FOR NO KEY UPDATE")


async def test_get_by_id_for_update_locks_room_and_returns_row_or_none(
    db_session: AsyncSession,
) -> None:
    from sqlalchemy.dialects import postgresql

    repo = RoomRepository(session=db_session)
    host_id = "host-for-update-1"
    room_id = "rm-for-update-1"
    db_session.add(User(id=host_id, email="forupdate@example.com"))
    await db_session.flush()
    await repo.create(
        Room(
            id=room_id,
            host_id=host_id,
            title="Locked Room",
            status="ACTIVE",
            host_token_hash="h-lock",
        )
    )

    statements: list[str] = []
    populate_flags: list[bool] = []
    real_execute = db_session.execute

    async def _capture(stmt, *args, **kwargs):  # type: ignore[no-untyped-def]
        statements.append(str(stmt.compile(dialect=postgresql.dialect())))
        populate_flags.append(bool(stmt.get_execution_options().get("populate_existing")))
        return await real_execute(stmt, *args, **kwargs)

    db_session.execute = _capture  # type: ignore[method-assign]
    try:
        found = await repo.get_by_id_for_update(room_id)
        missing = await repo.get_by_id_for_update("rm-missing")
    finally:
        db_session.execute = real_execute  # type: ignore[method-assign]

    assert found is not None
    assert found.id == room_id
    assert missing is None
    assert len(statements) == 2
    assert statements[0].rstrip().endswith("FOR NO KEY UPDATE")
    assert statements[1].rstrip().endswith("FOR NO KEY UPDATE")
    assert populate_flags == [True, True]


async def test_room_repository_gdpr_list_scrub_and_close_isolated_by_host(
    db_session: AsyncSession,
) -> None:
    from datetime import UTC, datetime

    from app.models.room import RoomTranscript

    repo = RoomRepository(session=db_session)
    host_a = "host-gdpr-a"
    host_b = "host-gdpr-b"
    db_session.add_all(
        [
            User(id=host_a, email="gdpr-a@example.com"),
            User(id=host_b, email="gdpr-b@example.com"),
        ]
    )
    await db_session.flush()

    ended_time = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
    now_time = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)
    await repo.create(
        Room(
            id="rm-gdpr-a-idle",
            host_id=host_a,
            room_code="111-111",
            title="Private Idle",
            status="IDLE",
            host_token_hash="tok-a1",
            listener_passcode="1234",
            branding_config={"logo": "https://x.test/logo.png"},
            speaker_ids=["spk-1"],
        )
    )
    await repo.create(
        Room(
            id="rm-gdpr-a-ended",
            host_id=host_a,
            room_code="222-222",
            title="Private Ended",
            status="ENDED",
            ended_at=ended_time,
            host_token_hash="tok-a2",
        )
    )
    await repo.create(
        Room(
            id="rm-gdpr-b-idle",
            host_id=host_b,
            room_code="333-333",
            title="Other Host Room",
            status="IDLE",
            host_token_hash="tok-b1",
        )
    )
    db_session.add_all(
        [
            RoomTranscript(
                room_id="rm-gdpr-a-ended",
                s3_key_master="transcripts/rm-gdpr-a-ended/master.json",
                s3_key_txt="transcripts/rm-gdpr-a-ended/t.txt",
                summary_status="READY",
                summary_s3_key="transcripts/rm-gdpr-a-ended/summary.json",
            ),
            RoomTranscript(
                room_id="rm-gdpr-b-idle",
                s3_key_master="transcripts/rm-gdpr-b-idle/master.json",
                summary_status="READY",
            ),
        ]
    )
    await db_session.flush()

    room_ids = await repo.list_all_room_ids_by_host(host_a)
    assert set(room_ids) == {"rm-gdpr-a-idle", "rm-gdpr-a-ended"}

    await repo.scrub_and_close_rooms_by_host(host_a, now_time)
    await repo.scrub_transcripts_by_room_ids([])
    await repo.scrub_transcripts_by_room_ids(room_ids)
    db_session.expire_all()

    a_idle = await repo.get_by_id("rm-gdpr-a-idle")
    a_ended = await repo.get_by_id("rm-gdpr-a-ended")
    b_idle = await repo.get_by_id("rm-gdpr-b-idle")
    assert a_idle is not None and a_ended is not None and b_idle is not None
    assert a_idle.status == "CLOSED" and a_idle.ended_at is not None
    assert a_idle.title == "Deleted Room" and a_idle.room_code is None
    assert a_idle.listener_passcode is None and a_idle.host_token_hash == ""
    assert a_idle.branding_config == {} and a_idle.speaker_ids == []
    assert a_ended.status == "ENDED" and a_ended.ended_at is not None
    assert a_ended.title == "Deleted Room" and a_ended.room_code is None
    assert b_idle.status == "IDLE" and b_idle.title == "Other Host Room"

    tr_a = await repo.get_transcript_by_room_id("rm-gdpr-a-ended")
    tr_b = await repo.get_transcript_by_room_id("rm-gdpr-b-idle")
    assert tr_a is not None and tr_a.summary_status == "DELETED"
    assert tr_a.s3_key_master is None and tr_a.summary_s3_key is None
    assert tr_b is not None and tr_b.summary_status == "READY"
    assert tr_b.s3_key_master == "transcripts/rm-gdpr-b-idle/master.json"


async def test_usage_ledger_exists_for_flush_token(db_session: AsyncSession) -> None:
    repo = RoomRepository(session=db_session)
    db_session.add(User(id="room-host-token", email="room_token@example.com"))
    await db_session.flush()
    await repo.create(
        Room(
            id="room-token",
            host_id="room-host-token",
            title="Token lookup",
            source_language="vi-VN",
            target_languages=["en-US"],
            status="ACTIVE",
            host_token_hash="hash-token",
        )
    )
    now = datetime.now(UTC)
    await repo.record_usage_ledger(
        UsageLedger(
            room_id="room-token",
            interval_index=1,
            flush_token="claim-123",
            start_time=now,
            end_time=now,
            audio_seconds=Decimal("1.00"),
            total_cost=Decimal("0.000100"),
        )
    )

    assert await repo.usage_ledger_exists_for_flush_token("claim-123") is True
    assert await repo.usage_ledger_exists_for_flush_token("claim-unknown") is False


async def test_max_flushed_journal_seq_only_counts_the_session_below_the_boundary(
    db_session: AsyncSession,
) -> None:
    repo = RoomRepository(session=db_session)
    db_session.add(User(id="room-host-seqs", email="room_seqs@example.com"))
    await db_session.flush()
    await repo.create(
        Room(
            id="room-seqs",
            host_id="room-host-seqs",
            title="Journal seqs",
            source_language="vi-VN",
            target_languages=["en-US"],
            status="ACTIVE",
            host_token_hash="hash-seqs",
        )
    )
    now = datetime.now(UTC)
    for index, seqs in enumerate(({"s1": 3, "s2": 9}, {"s1": 7}, None), start=1):
        await repo.record_usage_ledger(
            UsageLedger(
                room_id="room-seqs",
                interval_index=index,
                journal_seqs=seqs,
                start_time=now,
                end_time=now,
                audio_seconds=Decimal("1.00"),
                total_cost=Decimal("0.000100"),
            )
        )

    assert await repo.max_flushed_journal_seq("room-seqs", "s1", below=10) == 7
    # Claims made after the data loss hold seqs at or above the boundary.
    assert await repo.max_flushed_journal_seq("room-seqs", "s1", below=7) == 3
    assert await repo.max_flushed_journal_seq("room-seqs", "s3", below=10) == 0


async def test_list_room_hosts_open_or_ended_since(db_session: AsyncSession) -> None:
    repo = RoomRepository(session=db_session)
    db_session.add(User(id="room-host-open", email="room_open@example.com"))
    await db_session.flush()
    now = datetime.now(UTC)
    for room_id, status, ended_at in (
        ("rm-open-active", "ACTIVE", None),
        ("rm-open-paused", "PAUSED", None),
        ("rm-open-idle", "IDLE", None),
        ("rm-open-ended-new", "ENDED", now - timedelta(days=1)),
        ("rm-open-ended-old", "ENDED", now - timedelta(days=8)),
    ):
        await repo.create(
            Room(
                id=room_id,
                host_id="room-host-open",
                title=room_id,
                source_language="vi-VN",
                target_languages=["en-US"],
                status=status,
                ended_at=ended_at,
                host_token_hash=f"hash-{room_id}",
            )
        )

    rooms = await repo.list_room_hosts_open_or_ended_since(now - timedelta(days=7))
    assert sorted(rooms) == [
        ("rm-open-active", "room-host-open"),
        ("rm-open-ended-new", "room-host-open"),
        ("rm-open-paused", "room-host-open"),
    ]

    # Speaker-offline scan: ACTIVE rooms only (other tests may have committed their own).
    active = await repo.list_active_room_hosts()
    assert [r for r in active if r[1] == "room-host-open"] == [("rm-open-active", "room-host-open")]


async def test_get_statuses_returns_only_known_rooms(db_session: AsyncSession) -> None:
    repo = RoomRepository(session=db_session)
    db_session.add(User(id="host-statuses", email="statuses@example.com"))
    await db_session.flush()
    for room_id, status in (("rm-st-1", "ACTIVE"), ("rm-st-2", "ENDED")):
        await repo.create(
            Room(
                id=room_id,
                host_id="host-statuses",
                title=room_id,
                source_language="vi-VN",
                target_languages=["en-US"],
                status=status,
                host_token_hash=f"hash-{room_id}",
            )
        )

    statuses = await repo.get_statuses(["rm-st-1", "rm-st-2", "rm-st-missing"])
    assert statuses == {"rm-st-1": "ACTIVE", "rm-st-2": "ENDED"}
    assert await repo.get_statuses([]) == {}


async def test_ensure_transcript_outbox_is_idempotent(db_session: AsyncSession) -> None:
    repo = RoomRepository(session=db_session)
    db_session.add(User(id="host-outbox", email="outbox@example.com"))
    await db_session.flush()
    await repo.create(
        Room(
            id="rm-outbox-1",
            host_id="host-outbox",
            title="Outbox Room",
            status="ENDED",
            host_token_hash="hash-outbox",
        )
    )
    first_exp = datetime.now(UTC) + timedelta(days=30)
    second_exp = first_exp + timedelta(days=30)

    await repo.ensure_transcript_outbox("rm-outbox-1", first_exp)
    await repo.ensure_transcript_outbox("rm-outbox-1", second_exp)
    await db_session.flush()

    rows = (
        (
            await db_session.execute(
                select(RoomTranscript).where(RoomTranscript.room_id == "rm-outbox-1")
            )
        )
        .scalars()
        .all()
    )
    assert len(rows) == 1
    assert rows[0].export_status == "PENDING"
    assert rows[0].expires_at is not None
    assert rows[0].expires_at.replace(tzinfo=UTC) == first_exp


async def test_claim_transcript_exports_picks_due_rows_only_and_respects_limit(
    db_session: AsyncSession,
) -> None:
    repo = RoomRepository(session=db_session)
    db_session.add(User(id="host-claim", email="claim@example.com"))
    await db_session.flush()
    now = datetime.now(UTC)

    specs = [
        ("rm-c-pending", "PENDING", 0, None, now - timedelta(minutes=1)),
        ("rm-c-failed-due", "FAILED", 2, now - timedelta(seconds=10), now - timedelta(minutes=2)),
        ("rm-c-failed-future", "FAILED", 1, now + timedelta(minutes=5), now - timedelta(minutes=2)),
        ("rm-c-failed-max", "FAILED", 5, now - timedelta(minutes=1), now - timedelta(minutes=2)),
        ("rm-c-stale", "PROCESSING", 1, None, now - timedelta(minutes=6)),
        ("rm-c-stale-max", "PROCESSING", 5, None, now - timedelta(minutes=6)),
        ("rm-c-fresh-proc", "PROCESSING", 1, None, now - timedelta(minutes=1)),
    ]
    for room_id, exp_status, attempts, retry_at, updated_at in specs:
        await repo.create(
            Room(
                id=room_id,
                host_id="host-claim",
                title=room_id,
                status="ENDED",
                host_token_hash=f"hash-{room_id}",
            )
        )
        db_session.add(
            RoomTranscript(
                room_id=room_id,
                export_status=exp_status,
                export_attempts=attempts,
                next_retry_at=retry_at,
                created_at=now - timedelta(hours=1),
                updated_at=updated_at,
            )
        )
    await db_session.flush()

    # Respects limit=2 first
    limited = await repo.claim_transcript_exports(
        now, limit=2, max_attempts=5, stale_before=now - timedelta(minutes=5)
    )
    assert len(limited) == 2

    # Claim remaining due row; total claimed across both calls = 3 (pending, failed-due, stale)
    rest = await repo.claim_transcript_exports(
        now, limit=10, max_attempts=5, stale_before=now - timedelta(minutes=5)
    )
    claimed_ids = {r.room_id for r in [*limited, *rest]}
    assert claimed_ids == {"rm-c-pending", "rm-c-failed-due", "rm-c-stale"}
    for row in [*limited, *rest]:
        assert row.export_status == "PROCESSING"

    # Re-claiming immediately returns []
    assert (
        await repo.claim_transcript_exports(
            now, limit=10, max_attempts=5, stale_before=now - timedelta(minutes=5)
        )
        == []
    )


async def test_mark_transcript_ready_failed_and_gdpr_scrub(db_session: AsyncSession) -> None:
    repo = RoomRepository(session=db_session)
    db_session.add(User(id="host-mark", email="mark@example.com"))
    await db_session.flush()
    for room_id in ("rm-m-1", "rm-m-2"):
        await repo.create(
            Room(
                id=room_id,
                host_id="host-mark",
                title=room_id,
                status="ENDED",
                host_token_hash=f"hash-{room_id}",
            )
        )
    now = datetime.now(UTC)
    t1 = RoomTranscript(room_id="rm-m-1", export_status="PROCESSING", next_retry_at=now)
    t2 = RoomTranscript(room_id="rm-m-2", export_status="PROCESSING")
    db_session.add_all([t1, t2])
    await db_session.flush()

    marked = await repo.mark_transcript_ready(
        t1.id,
        master="transcripts/rm-m-1/master.json",
        txt="transcripts/rm-m-1/transcript.txt",
        srt_prefix="transcripts/rm-m-1/srt/",
        vtt_prefix="transcripts/rm-m-1/vtt/",
        csv="transcripts/rm-m-1/transcript.csv",
    )
    assert marked is True
    await repo.mark_transcript_failed(t2.id, error="x" * 300, next_retry_at=now)
    await db_session.flush()

    r1 = (
        await db_session.execute(
            select(RoomTranscript)
            .where(RoomTranscript.id == t1.id)
            .execution_options(populate_existing=True)
        )
    ).scalar_one()
    r2 = (
        await db_session.execute(
            select(RoomTranscript)
            .where(RoomTranscript.id == t2.id)
            .execution_options(populate_existing=True)
        )
    ).scalar_one()
    assert r1.export_status == "READY"
    assert r1.next_retry_at is None
    assert r1.s3_key_vtt == "transcripts/rm-m-1/vtt/"
    assert r2.export_status == "FAILED"
    assert r2.export_error is not None and len(r2.export_error) == 255

    # GDPR scrub must mark export_status=DELETED and clear retry/error
    await repo.scrub_transcripts_by_room_ids(["rm-m-2"])
    r2_scrubbed = (
        await db_session.execute(
            select(RoomTranscript)
            .where(RoomTranscript.id == t2.id)
            .execution_options(populate_existing=True)
        )
    ).scalar_one()
    assert r2_scrubbed.export_status == "DELETED"
    assert r2_scrubbed.next_retry_at is None
    assert r2_scrubbed.export_error is None

    # Guard: DELETED row cannot be overwritten back to READY or FAILED
    assert (
        await repo.mark_transcript_ready(
            t2.id,
            master="m",
            txt="t",
            srt_prefix="s/",
            vtt_prefix="v/",
            csv="c",
        )
        is False
    )
    await repo.mark_transcript_failed(t2.id, error="late", next_retry_at=now)
    r2_after = (
        await db_session.execute(
            select(RoomTranscript)
            .where(RoomTranscript.id == t2.id)
            .execution_options(populate_existing=True)
        )
    ).scalar_one()
    assert r2_after.export_status == "DELETED"


async def test_fail_exhausted_stale_transcript_exports_marks_worker_timeout(
    db_session: AsyncSession,
) -> None:
    repo = RoomRepository(session=db_session)
    db_session.add(User(id="host-stale-fail", email="stalefail@example.com"))
    await db_session.flush()
    now = datetime.now(UTC)

    for room_id, attempts, updated_at in [
        ("rm-sf-exhausted", 5, now - timedelta(minutes=6)),
        ("rm-sf-retryable", 4, now - timedelta(minutes=6)),
        ("rm-sf-fresh", 5, now - timedelta(minutes=1)),
    ]:
        await repo.create(
            Room(
                id=room_id,
                host_id="host-stale-fail",
                title=room_id,
                status="ENDED",
                host_token_hash=f"hash-{room_id}",
            )
        )
        db_session.add(
            RoomTranscript(
                room_id=room_id,
                export_status="PROCESSING",
                export_attempts=attempts,
                next_retry_at=now + timedelta(minutes=1),
                created_at=now - timedelta(hours=1),
                updated_at=updated_at,
            )
        )
    await db_session.flush()

    timed_out = await repo.fail_exhausted_stale_transcript_exports(
        max_attempts=5, stale_before=now - timedelta(minutes=5)
    )
    assert timed_out == ["rm-sf-exhausted"]

    exhausted = (
        await db_session.execute(
            select(RoomTranscript)
            .where(RoomTranscript.room_id == "rm-sf-exhausted")
            .execution_options(populate_existing=True)
        )
    ).scalar_one()
    assert exhausted.export_status == "FAILED"
    assert exhausted.export_error == "WORKER_TIMEOUT"
    assert exhausted.next_retry_at is None


async def test_ensure_transcript_outbox_saves_export_formats(db_session: AsyncSession) -> None:
    repo = RoomRepository(session=db_session)
    db_session.add(User(id="host-outbox-fmt", email="outbox_fmt@example.com"))
    await db_session.flush()
    await repo.create(
        Room(
            id="rm-outbox-fmt",
            host_id="host-outbox-fmt",
            title="Outbox Fmt",
            status="ENDED",
            host_token_hash="hash-ofmt",
        )
    )
    await repo.ensure_transcript_outbox(
        "rm-outbox-fmt", datetime.now(UTC) + timedelta(days=30), export_formats=["txt", "md"]
    )
    row = (
        await db_session.execute(
            select(RoomTranscript).where(RoomTranscript.room_id == "rm-outbox-fmt")
        )
    ).scalar_one()
    assert row.export_formats == ["txt", "md"]


async def test_list_expired_transcript_room_ids(db_session: AsyncSession) -> None:
    repo = RoomRepository(session=db_session)
    db_session.add(User(id="host-exp-q", email="expq@example.com"))
    await db_session.flush()
    now = datetime.now(UTC)

    specs = [
        ("rm-eq-old-ready", "READY", now - timedelta(days=2)),
        ("rm-eq-deleted", "DELETED", now - timedelta(days=3)),
        ("rm-eq-failed", "FAILED", now - timedelta(days=1)),
        ("rm-eq-future", "READY", now + timedelta(days=1)),
    ]
    for room_id, status, exp in specs:
        await repo.create(
            Room(
                id=room_id,
                host_id="host-exp-q",
                title=room_id,
                status="ENDED",
                host_token_hash=f"hash-{room_id}",
            )
        )
        db_session.add(RoomTranscript(room_id=room_id, export_status=status, expires_at=exp))
    await db_session.flush()

    assert await repo.list_expired_transcript_room_ids(now, limit=10) == [
        "rm-eq-old-ready",
        "rm-eq-failed",
    ]
    assert await repo.list_expired_transcript_room_ids(now, limit=1) == ["rm-eq-old-ready"]


async def test_lock_transcript_for_update_and_export_status(db_session: AsyncSession) -> None:
    repo = RoomRepository(session=db_session)
    db_session.add(User(id="host-lock-tr", email="lock_tr@example.com"))
    await db_session.flush()
    await repo.create(
        Room(
            id="rm-lock-tr",
            host_id="host-lock-tr",
            title="Lock transcript",
            status="ENDED",
            host_token_hash="hash-locktr",
        )
    )
    assert await repo.lock_transcript_for_update("rm-lock-tr") is None

    await repo.ensure_transcript_outbox(
        "rm-lock-tr", datetime.now(UTC) + timedelta(days=7), export_formats=[]
    )
    locked = await repo.lock_transcript_for_update("rm-lock-tr")
    assert locked is not None and locked.export_status == "PENDING"
    assert await repo.get_transcript_export_status(locked.id) == "PENDING"
    assert await repo.get_transcript_export_status(uuid.uuid4()) is None


async def test_summary_claim_finish_reset(db_session: AsyncSession) -> None:
    repo = RoomRepository(session=db_session)
    db_session.add(User(id="host-sum-repo", email="sum_repo@example.com"))
    await db_session.flush()
    await repo.create(
        Room(
            id="rm-sum-repo",
            host_id="host-sum-repo",
            title="Summary repo",
            status="ENDED",
            host_token_hash="hash-sumrepo",
        )
    )
    now = datetime.now(UTC)
    await repo.ensure_transcript_outbox("rm-sum-repo", now + timedelta(days=7), export_formats=[])
    transcript = await repo.lock_transcript_for_update("rm-sum-repo")
    assert transcript is not None

    await repo.claim_summary(transcript, now=now)
    assert transcript.summary_status == "PROCESSING"
    assert transcript.summary_started_at is not None

    await repo.finish_summary(
        transcript,
        s3_key="transcripts/rm-sum-repo/summary/abc.json",
        cost_usd=Decimal("0.0123"),
    )
    assert transcript.summary_status == "READY"
    assert transcript.summary_s3_key == "transcripts/rm-sum-repo/summary/abc.json"
    assert transcript.summary_cost_usd == Decimal("0.0123")

    await repo.reset_summary(transcript, status="FAILED")
    assert transcript.summary_status == "FAILED"
    assert transcript.summary_started_at is None
