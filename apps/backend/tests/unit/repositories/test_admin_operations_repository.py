"""Unit tests for AdminOperationsRepository (ADM-06 / FR-609)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.admin import AdminAuditLog
from app.models.room import Room, RoomTranscript
from app.models.user import User
from app.repositories.admin_operations_repository import AdminOperationsRepository


async def test_admin_operations_repository_queries(db_session: AsyncSession) -> None:
    now = datetime.now(UTC)
    admin = User(id="ops-adm-1", email="opsadm@example.com", role="ADMIN", status="ACTIVE")
    host = User(id="ops-host-1", email="opshost@example.com", role="HOST", status="ACTIVE")
    db_session.add_all([admin, host])
    await db_session.flush()

    r_active = Room(
        id="room-ops-1",
        host_id=host.id,
        room_code="OPS_1",
        title="Live Summit",
        status="ACTIVE",
        source_language="vi-VN",
        target_languages=["en-US"],
        host_token_hash="hash_1",
        started_at=now - timedelta(minutes=10),
    )
    r_ended = Room(
        id="room-ops-2",
        host_id=host.id,
        room_code="OPSX2",
        title="Ended Session",
        status="ENDED",
        source_language="vi-VN",
        target_languages=["en-US"],
        host_token_hash="hash_2",
    )
    db_session.add_all([r_active, r_ended])
    await db_session.flush()

    db_session.add(
        RoomTranscript(
            room_id=r_ended.id,
            export_status="FAILED",
        )
    )
    db_session.add_all(
        [
            AdminAuditLog(
                admin_id=admin.id,
                action="ROOM_FORCE_END",
                target_type="ROOM",
                target_id=r_ended.id,
                reason="Emergency test",
                ip_address="127.0.0.1",
            ),
            AdminAuditLog(
                admin_id=admin.id,
                action="PROMO_CREATE",
                target_type="PROMO_CODE",
                target_id="VIP50",
                reason="Campaign",
                ip_address="127.0.0.1",
            ),
        ]
    )
    await db_session.commit()

    repo = AdminOperationsRepository(session=db_session)

    # Escaped LIKE `_`: searching `OPS_1` matches OPS_1, not OPSX2
    rooms, total_rooms = await repo.list_active_rooms(q="OPS_1")
    assert total_rooms == 1
    assert rooms[0][0].id == "room-ops-1"
    assert await repo.count_active_rooms() == 1
    assert await repo.count_failed_transcript_exports() == 1

    found = await repo.get_room_with_host("OPS_1")
    assert found is not None
    assert found[1].email == "opshost@example.com"

    logs, total_logs = await repo.list_audit_logs(action="ROOM_FORCE_END")
    assert total_logs == 1
    assert logs[0][0].target_id == r_ended.id
    assert logs[0][1] is not None
    assert logs[0][1].email == "opsadm@example.com"

    exported = await repo.list_audit_logs_for_export(q="Campaign")
    assert len(exported) == 1
    assert exported[0][0].action == "PROMO_CREATE"
