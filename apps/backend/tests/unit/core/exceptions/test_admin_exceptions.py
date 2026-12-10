"""Unit tests for System Admin domain exceptions."""

from app.core.exceptions.admin import (
    AdminAccessRequiredException,
    AuditReasonRequiredException,
    InvalidAdminDateRangeException,
)


def test_admin_exception_status_and_error_codes() -> None:
    forbidden = AdminAccessRequiredException()
    assert forbidden.status_code == 403
    assert forbidden.error_code == "ADMIN_ACCESS_REQUIRED"

    reason_err = AuditReasonRequiredException()
    assert reason_err.status_code == 422
    assert reason_err.error_code == "AUDIT_REASON_REQUIRED"

    date_err = InvalidAdminDateRangeException("Custom invalid range")
    assert date_err.status_code == 422
    assert date_err.error_code == "INVALID_ADMIN_DATE_RANGE"
    assert date_err.message == "Custom invalid range"
