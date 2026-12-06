"""Unit tests for transcript share link domain exceptions."""

from app.core.exceptions import (
    RoomNotEndedException,
    ShareLinkLimitReachedException,
    ShareLinkNotFoundException,
    ShareLinkRateLimitedException,
)


def test_share_link_not_found_has_fixed_message_and_404() -> None:
    exc = ShareLinkNotFoundException()
    assert exc.status_code == 404
    assert exc.error_code == "SHARE_LINK_NOT_FOUND"
    assert exc.message


def test_share_link_limit_reached_has_409_and_limit_detail() -> None:
    exc = ShareLinkLimitReachedException(limit=10)
    assert exc.status_code == 409
    assert exc.error_code == "SHARE_LINK_LIMIT_REACHED"
    assert exc.details == {"limit": 10}


def test_share_link_rate_limited_has_429_and_retry_after() -> None:
    from app.core.exceptions.base import build_app_error_response

    exc = ShareLinkRateLimitedException(retry_after=42)
    assert exc.status_code == 429
    assert exc.error_code == "SHARE_LINK_RATE_LIMITED"
    assert exc.details == {"retryAfter": 42}
    assert build_app_error_response(exc).headers["Retry-After"] == "42"


def test_room_not_ended_exception_has_409() -> None:
    exc = RoomNotEndedException()
    assert exc.status_code == 409
    assert exc.error_code == "ROOM_NOT_ENDED"
