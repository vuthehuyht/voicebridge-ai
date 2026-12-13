"""Unit tests for System Admin domain exceptions."""

from app.core.exceptions.admin import (
    AdminAccessRequiredException,
    AdminInsufficientBucketBalanceException,
    AdminInvalidStatusTransitionException,
    AdminSelfActionForbiddenException,
    AdminTranscriptNotFailedException,
    AuditReasonRequiredException,
    InvalidAdminDateRangeException,
    PromoCodeAlreadyExistsException,
    PromoCodeNotFoundException,
    PromoMaxRedemptionsBelowUsedException,
    StripeRefundFailedException,
    StripeRefundReferenceMissingException,
    TransactionNotReconcilableException,
    TransactionNotRefundableException,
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

    self_err = AdminSelfActionForbiddenException()
    assert self_err.status_code == 400
    assert self_err.error_code == "ADMIN_SELF_ACTION_FORBIDDEN"

    status_err = AdminInvalidStatusTransitionException()
    assert status_err.status_code == 400
    assert status_err.error_code == "ADMIN_INVALID_STATUS_TRANSITION"

    bucket_err = AdminInsufficientBucketBalanceException()
    assert bucket_err.status_code == 400
    assert bucket_err.error_code == "ADMIN_INSUFFICIENT_BUCKET_BALANCE"

    export_err = AdminTranscriptNotFailedException()
    assert export_err.status_code == 409
    assert export_err.error_code == "ADMIN_TRANSCRIPT_NOT_FAILED"

    reconcile_err = TransactionNotReconcilableException()
    assert reconcile_err.status_code == 409
    assert reconcile_err.error_code == "TRANSACTION_NOT_RECONCILABLE"

    refund_err = TransactionNotRefundableException()
    assert refund_err.status_code == 409
    assert refund_err.error_code == "TRANSACTION_NOT_REFUNDABLE"

    ref_missing_err = StripeRefundReferenceMissingException()
    assert ref_missing_err.status_code == 409
    assert ref_missing_err.error_code == "STRIPE_REFUND_REFERENCE_MISSING"

    refund_failed_err = StripeRefundFailedException()
    assert refund_failed_err.status_code == 502
    assert refund_failed_err.error_code == "STRIPE_REFUND_FAILED"

    promo_not_found = PromoCodeNotFoundException()
    assert promo_not_found.status_code == 404
    assert promo_not_found.error_code == "PROMO_CODE_NOT_FOUND"

    promo_exists = PromoCodeAlreadyExistsException()
    assert promo_exists.status_code == 409
    assert promo_exists.error_code == "PROMO_CODE_ALREADY_EXISTS"

    promo_below_used = PromoMaxRedemptionsBelowUsedException()
    assert promo_below_used.status_code == 422
    assert promo_below_used.error_code == "PROMO_MAX_REDEMPTIONS_BELOW_USED"

    from app.core.exceptions import DeletedAccountCooldownNotFoundException

    cooldown_missing = DeletedAccountCooldownNotFoundException()
    assert cooldown_missing.status_code == 404
    assert cooldown_missing.error_code == "DELETED_ACCOUNT_COOLDOWN_NOT_FOUND"
