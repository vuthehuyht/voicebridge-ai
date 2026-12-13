"""Domain-specific exceptions for System Admin Portal (FR-604..FR-609)."""

from app.core.exceptions.base import (
    BadGatewayException,
    BadRequestException,
    ConflictException,
    ForbiddenException,
    NotFoundException,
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


class TransactionNotReconcilableException(ConflictException):
    """Manual VietQR reconcile is only permitted for PENDING/EXPIRED VIETQR txs (HTTP 409)."""

    def __init__(
        self,
        message: str = "Transaction cannot be manually reconciled in its current state.",
    ) -> None:
        super().__init__(
            message=message,
            error_code="TRANSACTION_NOT_RECONCILABLE",
        )


class TransactionNotRefundableException(ConflictException):
    """Refund is only permitted for SUCCEEDED STRIPE/VIETQR transactions (HTTP 409)."""

    def __init__(
        self,
        message: str = "Transaction cannot be refunded in its current state.",
    ) -> None:
        super().__init__(
            message=message,
            error_code="TRANSACTION_NOT_REFUNDABLE",
        )


class StripeRefundReferenceMissingException(ConflictException):
    """Stripe transaction lacks payment_intent or charge reference for refund (HTTP 409)."""

    def __init__(
        self,
        message: str = "Stripe payment reference is missing on this transaction.",
    ) -> None:
        super().__init__(
            message=message,
            error_code="STRIPE_REFUND_REFERENCE_MISSING",
        )


class StripeRefundFailedException(BadGatewayException):
    """Stripe returned a failed or canceled refund status (HTTP 502)."""

    def __init__(
        self,
        message: str = "Stripe refund could not be completed.",
    ) -> None:
        super().__init__(
            message=message,
            error_code="STRIPE_REFUND_FAILED",
        )


class PromoCodeNotFoundException(NotFoundException):
    """Promo code record does not exist (HTTP 404)."""

    def __init__(self, message: str = "Promo code not found.") -> None:
        super().__init__(
            message=message,
            error_code="PROMO_CODE_NOT_FOUND",
        )


class PromoCodeAlreadyExistsException(ConflictException):
    """Promo code string already exists (HTTP 409)."""

    def __init__(self, message: str = "Promo code already exists.") -> None:
        super().__init__(
            message=message,
            error_code="PROMO_CODE_ALREADY_EXISTS",
        )


class PromoMaxRedemptionsBelowUsedException(ValidationException):
    """Cannot reduce max_redemptions below current redemptions_count (HTTP 422)."""

    def __init__(
        self,
        message: str = "Max redemptions cannot be less than existing redemptions count.",
    ) -> None:
        super().__init__(
            message=message,
            error_code="PROMO_MAX_REDEMPTIONS_BELOW_USED",
        )


class DeletedAccountCooldownNotFoundException(NotFoundException):
    """Deleted account cooldown record does not exist (HTTP 404)."""

    def __init__(
        self,
        message: str = "Deleted account cooldown record not found.",
    ) -> None:
        super().__init__(
            message=message,
            error_code="DELETED_ACCOUNT_COOLDOWN_NOT_FOUND",
        )
