"""Domain-specific exceptions for System Admin Portal (FR-604..FR-609)."""

from app.core.exceptions.base import (
    BadRequestException,
    ConflictException,
    ForbiddenException,
    ValidationException,
)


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


class AdminSelfActionForbiddenException(BadRequestException):
    """Admin cannot suspend or perform destructive self-actions (HTTP 400)."""

    def __init__(
        self,
        message: str = "Administrators cannot perform this status action on their own account.",
    ) -> None:
        super().__init__(
            message=message,
            error_code="ADMIN_SELF_ACTION_FORBIDDEN",
        )


class AdminInvalidStatusTransitionException(BadRequestException):
    """Target host account cannot transition to the requested status (HTTP 400)."""

    def __init__(self, message: str = "Invalid host account status transition.") -> None:
        super().__init__(
            message=message,
            error_code="ADMIN_INVALID_STATUS_TRANSITION",
        )


class AdminInsufficientBucketBalanceException(BadRequestException):
    """Target wallet bucket has insufficient balance for manual debit (HTTP 400)."""

    def __init__(self, message: str = "Insufficient balance in target wallet bucket.") -> None:
        super().__init__(
            message=message,
            error_code="ADMIN_INSUFFICIENT_BUCKET_BALANCE",
        )


class AdminTranscriptNotFailedException(ConflictException):
    """Transcript export retry is only permitted when export_status is FAILED (HTTP 409)."""

    def __init__(
        self,
        message: str = "Transcript export can only be retried when export status is FAILED.",
    ) -> None:
        super().__init__(
            message=message,
            error_code="ADMIN_TRANSCRIPT_NOT_FAILED",
        )
