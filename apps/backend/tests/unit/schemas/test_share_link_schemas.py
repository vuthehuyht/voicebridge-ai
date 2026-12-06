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
