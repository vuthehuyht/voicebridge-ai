"""Domain-specific exceptions for post-session transcript share links (FR-409)."""

from app.core.exceptions.base import (
    ConflictException,
    NotFoundException,
    TooManyRequestsException,
)


class ShareLinkNotFoundException(NotFoundException):
    """Uniform 404 returned for unknown, revoked, expired, or purged share links."""

    def __init__(self) -> None:
        super().__init__(
            message="Share link not found or expired",
            error_code="SHARE_LINK_NOT_FOUND",
        )


class ShareLinkLimitReachedException(ConflictException):
    """The room already has the maximum number of active share links (HTTP 409)."""

    def __init__(self, *, limit: int = 10) -> None:
        super().__init__(
            message=f"Maximum of {limit} active share links reached for this room",
            details={"limit": limit},
            error_code="SHARE_LINK_LIMIT_REACHED",
        )


class ShareLinkRateLimitedException(TooManyRequestsException):
    """Public share-link endpoint rate limit exceeded (HTTP 429)."""

    def __init__(self, *, retry_after: int = 60) -> None:
        super().__init__(
            message="Too many requests for shared transcript. Please retry later.",
            details={"retryAfter": retry_after},
            error_code="SHARE_LINK_RATE_LIMITED",
        )
