"""Unit tests for ADM-06 request and response schemas."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.schemas.requests.admin_operations import (
    AdminForceEndRoomRequest,
    AdminUpdateKillswitchRequest,
    AdminUpdateSystemBannerRequest,
)


def test_admin_operations_request_schemas() -> None:
    force_req = AdminForceEndRoomRequest(reason="  Abuse incident  ")
    assert force_req.reason == "Abuse incident"

    with pytest.raises(ValidationError):
        AdminForceEndRoomRequest(reason="  ")

    ks_req = AdminUpdateKillswitchRequest(
        textOnlyGlobal=False,
        disabledProviders=["azure_speech"],
        disabledLanguages=["vi-VN"],
        reason="Azure 5xx spike",
    )
    assert ks_req.disabled_providers == ["azure_speech"]

    banner_req = AdminUpdateSystemBannerRequest(
        enabled=True,
        severity="warning",
        messageVi="Bảo trì lúc 23:00",
        messageEn="Maintenance at 23:00",
        reason="Scheduled maintenance",
    )
    assert banner_req.severity == "warning"

    with pytest.raises(ValidationError):
        AdminUpdateSystemBannerRequest(severity="unknown", reason="Bad severity")  # type: ignore[arg-type]


def test_admin_operations_response_schemas() -> None:
    from datetime import UTC, datetime

    from app.schemas.responses.admin_operations import (
        AdminAuditLogItem,
        AdminAuditLogListResponse,
        AdminForceEndRoomResponse,
        AdminKillswitchStateResponse,
        AdminLiveRoomItem,
        AdminLiveRoomListResponse,
        AdminWorkerHealthResponse,
        SystemBannerResponse,
    )

    now = datetime(2026, 12, 13, tzinfo=UTC)
    room = AdminLiveRoomItem(
        id="rm-1",
        roomCode="ABC123",
        title="Demo",
        hostId="host-1",
        hostEmail="host@example.com",
        status="ACTIVE",
        sourceLang="en-US",
        targetLangs=["vi-VN"],
        listenerCount=5,
        ttsLanguages=["vi-VN"],
        startedAt=now,
        durationSeconds=60,
    )
    rooms = AdminLiveRoomListResponse(items=[room], total=1, page=1, pageSize=20, totalPages=1)
    assert rooms.model_dump(by_alias=True)["items"][0]["roomCode"] == "ABC123"

    ended = AdminForceEndRoomResponse(roomId="rm-1", roomCode="ABC123", status="ENDED", endedAt=now)
    assert ended.model_dump(by_alias=True)["status"] == "ENDED"

    ks = AdminKillswitchStateResponse(
        textOnlyGlobal=False,
        disabledProviders=["azure_speech"],
        disabledLanguages=[],
        providerErrorCounts5xx={"aws_transcribe": 2},
    )
    assert ks.model_dump(by_alias=True)["providerErrorCounts5xx"]["aws_transcribe"] == 2

    banner = SystemBannerResponse(enabled=True, severity="info", messageVi="vi", messageEn="en")
    assert banner.model_dump(by_alias=True)["enabled"] is True

    health = AdminWorkerHealthResponse(
        failedTranscriptExports=0,
        pendingBillingJournals=1,
        inflightBillingJournals=0,
        activeRoomsCount=2,
        redisOk=True,
        checkedAt=now,
    )
    assert health.model_dump(by_alias=True)["redisOk"] is True

    audit = AdminAuditLogItem(
        id="log-1",
        action="ROOM_FORCE_END",
        targetType="ROOM",
        targetId="rm-1",
        reason="Abuse",
        createdAt=now,
    )
    audits = AdminAuditLogListResponse(items=[audit], total=1, page=1, pageSize=20, totalPages=1)
    assert audits.model_dump(by_alias=True)["total"] == 1
