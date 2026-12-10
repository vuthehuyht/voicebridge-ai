"""Unit tests for AdminAuditService validation and immutable log persistence."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AuditReasonRequiredException
from app.models.user import User
from app.repositories.admin_repository import AdminRepository
from app.services.admin_audit_service import AdminAuditService


async def test_audit_service_validates_reason_length(db_session: AsyncSession) -> None:
    service = AdminAuditService(admin_repo=AdminRepository(session=db_session))

    for bad_reason in ("", "   ", "ab", "x" * 1001):
        with pytest.raises(AuditReasonRequiredException):
            await service.record(
                admin_id="adm-1",
                action="ADJUST_WALLET",
                target_type="WALLET",
                target_id="host-1",
                reason=bad_reason,
            )


async def test_audit_service_sanitizes_payload_and_persists_entry(
    db_session: AsyncSession,
) -> None:
    admin = User(id="adm-audit-1", email="adm-audit@example.com", role="ADMIN", status="ACTIVE")
    db_session.add(admin)
    await db_session.flush()

    repo = AdminRepository(session=db_session)
    service = AdminAuditService(admin_repo=repo)
    uid = uuid.uuid4()
    ts = datetime(2026, 12, 12, 10, 0, tzinfo=UTC)

    entry = await service.record(
        admin_id=admin.id,
        action="UPDATE_PRICING",
        target_type="PRICING_CONFIG",
        target_id=str(uid),
        reason="  Align VND FX rate  ",
        before_state={"rate": 25500, "stt": Decimal("5.50")},
        after_state={"id": uid, "effectiveFrom": ts, "rate": 26000},
        ip_address=" 10.0.0.1 ",
    )
    await db_session.commit()

    assert entry.reason == "Align VND FX rate"
    assert entry.ip_address == "10.0.0.1"
    assert entry.before_json == {"rate": 25500, "stt": "5.50"}
    assert entry.after_json == {
        "id": str(uid),
        "effectiveFrom": ts.isoformat(),
        "rate": 26000,
    }


async def test_audit_service_rejects_blank_identifiers_and_truncates_ip(
    db_session: AsyncSession,
) -> None:
    admin = User(id="adm-audit-2", email="adm-audit2@example.com", role="ADMIN", status="ACTIVE")
    db_session.add(admin)
    await db_session.flush()

    service = AdminAuditService(admin_repo=AdminRepository(session=db_session))
    for kwargs in (
        {"admin_id": "  ", "action": "A", "target_type": "T", "target_id": "1"},
        {"admin_id": admin.id, "action": " ", "target_type": "T", "target_id": "1"},
        {"admin_id": admin.id, "action": "A", "target_type": "", "target_id": "1"},
        {"admin_id": admin.id, "action": "A", "target_type": "T", "target_id": "   "},
    ):
        with pytest.raises(ValueError, match="non-empty"):
            await service.record(reason="Valid reason", **kwargs)

    long_ip = "203.0.113.1, " + "198.51.100.2, " * 6
    entry = await service.record(
        admin_id=admin.id,
        action="FORCE_END",
        target_type="ROOM",
        target_id="rm-1",
        reason="Emergency termination",
        ip_address=long_ip,
    )
    assert entry.ip_address is not None
    assert len(entry.ip_address) == 64
