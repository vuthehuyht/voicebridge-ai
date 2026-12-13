"""Unit tests for transcript share link request/response Pydantic schemas."""

import pytest
from pydantic import ValidationError

from app.schemas.requests.share_link import CreateShareLinkRequest


def test_create_share_link_request_defaults_and_valid_values() -> None:
    req = CreateShareLinkRequest()
    assert req.expires_in_days == 7
    assert req.include_summary is True
    assert req.allow_download is False

    for days in (1, 7, 30, None):
        parsed = CreateShareLinkRequest.model_validate(
            {"expiresInDays": days, "includeSummary": False, "allowDownload": True}
        )
        assert parsed.expires_in_days == days
        assert parsed.include_summary is False
        assert parsed.allow_download is True


def test_create_share_link_request_rejects_unsupported_expiry() -> None:
    with pytest.raises(ValidationError):
        CreateShareLinkRequest.model_validate({"expiresInDays": 14})


def test_share_link_response_schemas() -> None:
    import uuid
    from datetime import UTC, datetime

    from app.schemas.responses.share_link import (
        SharedTranscriptMetaResponse,
        ShareLinkCreatedResponse,
        ShareLinkItemResponse,
        ShareLinkListResponse,
    )

    now = datetime(2026, 12, 13, tzinfo=UTC)
    created = ShareLinkCreatedResponse(
        id=uuid.uuid4(),
        url="https://example.com/s/tok",
        tokenHint="tok...123",
        includeSummary=True,
        allowDownload=False,
        expiresAt=now,
        createdAt=now,
    )
    assert created.model_dump()["tokenHint"] == "tok...123"

    item = ShareLinkItemResponse(
        id=uuid.uuid4(),
        tokenHint="tok...123",
        includeSummary=True,
        allowDownload=False,
        expiresAt=now,
        accessCount=3,
        createdAt=now,
    )
    listed = ShareLinkListResponse(items=[item])
    assert listed.model_dump()["items"][0]["accessCount"] == 3

    meta = SharedTranscriptMetaResponse(
        roomTitle="Standup",
        sourceLang="en-US",
        targetLangs=["vi-VN"],
        totalDurationSec=120,
        exportStatus="READY",
        summaryAvailable=True,
        includeSummary=True,
        allowDownload=True,
        exportFormats=["txt", "srt"],
        linkExpiresAt=now,
    )
    assert meta.model_dump()["roomTitle"] == "Standup"
