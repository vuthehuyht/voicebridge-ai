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
