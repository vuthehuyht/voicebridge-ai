"""Unit tests for AdminOperationsService and TTS kill-switch filter (ADM-06 / FR-609)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import fakeredis.aioredis
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import InvalidAdminDateRangeException, RoomNotFoundException
from app.models.admin import AdminAuditLog
from app.models.room import Room, RoomTranscript
from app.models.user import User
from app.repositories.admin_operations_repository import AdminOperationsRepository
from app.repositories.admin_repository import AdminRepository
from app.schemas.requests.admin_operations import (
    AdminForceEndRoomRequest,
    AdminUpdateKillswitchRequest,
    AdminUpdateSystemBannerRequest,
)
from app.services.admin_audit_service import AdminAuditService
from app.services.admin_operations_service import (
    AI_ERROR_5XX_REDIS_KEY,
    AdminOperationsService,
    read_public_system_banner,
)
from app.services.listener_presence import listeners_key, tts_count_key
from app.services.tts_pipeline import filter_killswitched_langs


def test_filter_killswitched_langs() -> None:
    pending = {"vi-VN": "Xin chao", "en-US": "Hello", "ja-JP": "Konnichiwa"}
    assert filter_killswitched_langs(pending, None) == pending
    assert filter_killswitched_langs(pending, json.dumps({"textOnlyGlobal": True})) == {}
    assert filter_killswitched_langs(
        pending, json.dumps({"disabledProviders": ["azure_speech"]})
    ) == {"en-US": "Hello", "ja-JP": "Konnichiwa"}
    assert filter_killswitched_langs(
        pending, json.dumps({"disabledProviders": ["aws_polly"], "disabledLanguages": ["vi-VN"]})
    ) == {}


async def test_admin_operations_service_lifecycle(db_session: AsyncSession) -> None:
    now = datetime.now(UTC)
    fake_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)

    admin = User(id="ops-svc-adm", email="opssvcadm@example.com", role="ADMIN", status="ACTIVE")
    host = User(id="ops-svc-host", email="opssvchost@example.com", role="HOST", status="ACTIVE")
    db_session.add_all([admin, host])
    await db_session.flush()

    room = Room(
        id="room-svc-1",
        host_id=host.id,
        room_code="LIVE99",
        title="Keynote",
        status="ACTIVE",
        source_language="vi-VN",
        target_languages=["en-US"],
        host_token_hash="h_svc",
        started_at=now - timedelta(minutes=5),
    )
    db_session.add(room)
    await db_session.flush()
    db_session.add(RoomTranscript(room_id=room.id, export_status="FAILED"))
    await db_session.commit()

    import time

    now_ts = time.time()
    await fake_redis.zadd(
        listeners_key("room-svc-1"),
        {"l1": now_ts, "l2": now_ts, "stale": now_ts - 200},
    )
    await fake_redis.hset(tts_count_key("room-svc-1"), "en-US", "2")
    await fake_redis.hset(AI_ERROR_5XX_REDIS_KEY, "azure_speech", "12")
    await fake_redis.hset("wallet:{h1}:journal:room-svc-1", "stt", "10")
    await fake_redis.hset("wallet:{h2}:journal_inflight:room-2", "stt", "5")

    mock_room_service = AsyncMock()
    from types import SimpleNamespace

    mock_room_service.transition_state.return_value = SimpleNamespace(
        room_id=room.id,
        room_code=room.room_code,
        status="ENDED",
        ended_at=now,
    )

    service = AdminOperationsService(
        ops_repo=AdminOperationsRepository(session=db_session),
        room_service=mock_room_service,
        audit_service=AdminAuditService(admin_repo=AdminRepository(session=db_session)),
        redis_client=fake_redis,
    )

    live = await service.list_live_rooms()
    assert live.total == 1
    assert live.items[0].listener_count == 2
    assert live.items[0].tts_languages == ["en-US"]

    with pytest.raises(RoomNotFoundException):
        await service.force_end_room(
            admin=admin,
            room_id="MISSING",
            payload=AdminForceEndRoomRequest(reason="Missing check"),
            ip_address="127.0.0.1",
        )

    forced = await service.force_end_room(
        admin=admin,
        room_id="room-svc-1",
        payload=AdminForceEndRoomRequest(reason="Abuse detected"),
        ip_address="127.0.0.1",
    )
    assert forced.status == "ENDED"
    mock_room_service.transition_state.assert_awaited_once()

    ks = await service.update_killswitch(
        admin=admin,
        payload=AdminUpdateKillswitchRequest(
            textOnlyGlobal=False,
            disabledProviders=["AZURE_SPEECH", "unknown_provider"],
            disabledLanguages=["vi-VN"],
            reason="Azure degradation",
        ),
        ip_address="127.0.0.1",
    )
    assert ks.disabled_providers == ["azure_speech"]
    assert ks.provider_error_counts_5xx == {"azure_speech": 12}

    banner = await service.update_system_banner(
        admin=admin,
        payload=AdminUpdateSystemBannerRequest(
            enabled=True,
            severity="critical",
            messageVi="=Bao tri he thong",
            messageEn="System maintenance",
            expiresAt=now + timedelta(hours=2),
            reason="Incident notice",
        ),
        ip_address="127.0.0.1",
    )
    assert banner.enabled is True
    public_banner = await read_public_system_banner(fake_redis)
    assert public_banner.enabled is True

    health = await service.get_worker_health()
    assert health.failed_transcript_exports == 1
    assert health.pending_billing_journals == 1
    assert health.inflight_billing_journals == 1
    assert health.redis_ok is True

    with pytest.raises(InvalidAdminDateRangeException):
        await service.list_audit_logs(date_from=now, date_to=now - timedelta(days=1))

    csv_text = await service.export_audit_logs_csv()
    assert csv_text.startswith("\ufeffID,CreatedAt,")
    assert "ROOM_FORCE_END" in csv_text

    audits = (await db_session.execute(select(AdminAuditLog))).scalars().all()
    assert {"ROOM_FORCE_END", "AI_KILLSWITCH_UPDATE", "SYSTEM_BANNER_UPDATE"}.issubset(
        {a.action for a in audits}
    )
