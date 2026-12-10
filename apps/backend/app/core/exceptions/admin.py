"""Domain-specific exceptions for System Admin Portal (FR-604..FR-609)."""

from app.core.exceptions.base import ForbiddenException, ValidationException


class AdminAccessRequiredException(ForbiddenException):
    """Non-admin caller attempted to access a System Admin endpoint (HTTP 403)."""

    def __init__(self) -> None:
        super().__init__(
            message="System administrator privileges are required.",
            error_code="ADMIN_ACCESS_REQUIRED",
        )


class AuditReasonRequiredException(ValidationException):
    """Admin write action omitted a valid audit reason (HTTP 422)."""

    def __init__(self) -> None:
        super().__init__(
            message=(
                "A non-empty audit reason (3-1000 characters) is required "
                "for administrative write actions."
            ),
            error_code="AUDIT_REASON_REQUIRED",
        )


class InvalidAdminDateRangeException(ValidationException):
    """Admin analytics date filter is missing bounds or exceeds allowed span (HTTP 422)."""

    def __init__(self, message: str = "Invalid admin reporting date range.") -> None:
        super().__init__(
            message=message,
            error_code="INVALID_ADMIN_DATE_RANGE",
        )
