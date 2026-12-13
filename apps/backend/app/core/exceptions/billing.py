"""Domain-specific exceptions for wallets, payments, plans, and Stripe webhooks."""

from typing import Any

from fastapi import status

from app.core.exceptions.base import (
    AppException,
    BadRequestException,
    ConflictException,
    ForbiddenException,
    NotFoundException,
    ServiceUnavailableException,
    TooManyRequestsException,
    UnauthorizedException,
    ValidationException,
)


class UpgradeRequiredException(ForbiddenException):
    """Operation requires a higher subscription plan tier (HTTP 403 UPGRADE_REQUIRED)."""

    def __init__(
        self,
        message: str = "Upgrade required to access this feature",
        *,
        feature: str,
        required_plan: str,
        current_plan: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        merged_details: dict[str, Any] = {
            "feature": feature,
            "requiredPlan": required_plan,
        }
        if current_plan is not None:
            merged_details["currentPlan"] = current_plan
        if details:
            merged_details.update(details)
        super().__init__(
            message=message,
            details=merged_details,
            error_code="UPGRADE_REQUIRED",
        )


class PaymentRequiredException(AppException):
    """Insufficient wallet balance to proceed (HTTP 402)."""

    def __init__(
        self,
        message: str = "Insufficient wallet balance",
        details: dict[str, Any] | None = None,
        error_code: str = "INSUFFICIENT_FUNDS",
    ) -> None:
        super().__init__(
            message=message,
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            error_code=error_code,
            details=details,
        )


class WalletNotFoundException(NotFoundException):
    """No wallet row exists for the given host (HTTP 404)."""

    def __init__(self, message: str = "Host wallet not found") -> None:
        super().__init__(message=message, error_code="WALLET_NOT_FOUND")


class DuplicateTransactionException(ConflictException):
    """A payment transaction with this provider id was already processed (HTTP 409)."""

    def __init__(self, message: str) -> None:
        super().__init__(message=message, error_code="DUPLICATE_TRANSACTION")


class InvalidTopupAmountException(ValidationException):
    """A top-up amount of zero or less was requested (HTTP 422)."""

    def __init__(
        self, message: str = "Top-up amount must be strictly greater than 0"
    ) -> None:
        super().__init__(message=message, error_code="INVALID_TOPUP_AMOUNT")


class NegativeUsageCostException(ValidationException):
    """A negative usage cost was passed to wallet deduction (HTTP 422)."""

    def __init__(self, message: str = "Usage cost cannot be negative") -> None:
        super().__init__(message=message, error_code="NEGATIVE_USAGE_COST")


class InvalidOrExpiredPromoCodeException(NotFoundException):
    """The promo code does not exist, is inactive, or has expired (HTTP 404)."""

    def __init__(self, message: str = "Promo code is invalid or expired") -> None:
        super().__init__(message=message, error_code="INVALID_OR_EXPIRED_PROMO_CODE")


class PromoCodeRedemptionLimitReachedException(ValidationException):
    """The promo code has already been redeemed the maximum number of times (HTTP 422)."""

    def __init__(
        self, message: str = "Promo code has reached its maximum redemptions limit"
    ) -> None:
        super().__init__(message=message, error_code="PROMO_CODE_REDEMPTION_LIMIT_REACHED")


class PromoCodeAlreadyRedeemedException(ConflictException):
    """This host already redeemed this promo code (HTTP 409, unique-constraint race)."""

    def __init__(self, message: str = "Promo code has already been redeemed") -> None:
        super().__init__(message=message, error_code="PROMO_CODE_ALREADY_REDEEMED")


class PaymentTransactionNotFoundException(NotFoundException):
    """No payment transaction exists for the given id (HTTP 404)."""

    def __init__(self, message: str = "Payment transaction not found") -> None:
        super().__init__(message=message, error_code="PAYMENT_TRANSACTION_NOT_FOUND")


class ReceiptNotAvailableException(BadRequestException):
    """A receipt was requested for a transaction that never succeeded (HTTP 400)."""

    def __init__(
        self, message: str = "Receipt is only available for succeeded transactions"
    ) -> None:
        super().__init__(message=message, error_code="RECEIPT_NOT_AVAILABLE")


class InvalidRedirectUrlException(BadRequestException):
    """The checkout success/cancel redirect URL failed basic validation (HTTP 400)."""

    def __init__(self, message: str = "Invalid redirect URL") -> None:
        super().__init__(message=message, error_code="INVALID_REDIRECT_URL")


class RedirectUrlOriginNotAllowedException(BadRequestException):
    """The checkout redirect URL's origin is not on the allowed-origins list (HTTP 400)."""

    def __init__(self, message: str = "Redirect URL origin is not allowed") -> None:
        super().__init__(message=message, error_code="REDIRECT_URL_ORIGIN_NOT_ALLOWED")


class FreePlanCheckoutNotAllowedException(BadRequestException):
    """A paid checkout session cannot be created for the FREE plan (HTTP 400)."""

    def __init__(
        self, message: str = "Cannot create a paid checkout session for the FREE plan"
    ) -> None:
        super().__init__(message=message, error_code="FREE_PLAN_CHECKOUT_NOT_ALLOWED")


class PlanNotFoundException(NotFoundException):
    """No plan exists for the given plan code (HTTP 404)."""

    def __init__(self, message: str) -> None:
        super().__init__(message=message, error_code="PLAN_NOT_FOUND")


class AlreadySubscribedToPlanException(BadRequestException):
    """The host is already subscribed to the requested plan (HTTP 400)."""

    def __init__(self, message: str) -> None:
        super().__init__(message=message, error_code="ALREADY_SUBSCRIBED_TO_PLAN")


class PlanDowngradeRequiresScheduleException(BadRequestException):
    """Checkout only buys or upgrades; a lower plan starts at the period end (HTTP 400)."""

    def __init__(
        self,
        message: str = (
            "A lower plan takes effect at the end of the current period; "
            "schedule it with POST /api/v1/subscriptions/downgrade"
        ),
    ) -> None:
        super().__init__(message=message, error_code="PLAN_DOWNGRADE_REQUIRES_SCHEDULE")


class PlanDowngradeNotAvailableException(BadRequestException):
    """The requested plan change cannot be scheduled as a downgrade (HTTP 400)."""

    def __init__(self, message: str) -> None:
        super().__init__(message=message, error_code="PLAN_DOWNGRADE_NOT_AVAILABLE")


class PlanStripePriceNotConfiguredException(ServiceUnavailableException):
    """A scheduled plan change needs the plan's Stripe Price, which is not configured (503)."""

    def __init__(self, plan_code: str) -> None:
        super().__init__(
            message=f"Plan {plan_code} has no Stripe price configured",
            error_code="PLAN_STRIPE_PRICE_NOT_CONFIGURED",
        )


class CreditPackNotFoundException(NotFoundException):
    """No credit pack exists for the given pack code (HTTP 404)."""

    def __init__(self, message: str) -> None:
        super().__init__(message=message, error_code="CREDIT_PACK_NOT_FOUND")


class WebhookSigningSecretNotConfiguredException(BadRequestException):
    """The Stripe webhook signing secret is missing from configuration (HTTP 400)."""

    def __init__(
        self, message: str = "Stripe webhook signing secret is not configured"
    ) -> None:
        super().__init__(message=message, error_code="WEBHOOK_SIGNING_SECRET_NOT_CONFIGURED")


class InvalidWebhookPayloadException(BadRequestException):
    """The Stripe webhook body is not valid JSON (HTTP 400)."""

    def __init__(self, message: str = "Invalid Stripe webhook JSON payload") -> None:
        super().__init__(message=message, error_code="INVALID_WEBHOOK_PAYLOAD")


class MalformedWebhookEventException(BadRequestException):
    """The Stripe webhook JSON does not match the expected event structure (HTTP 400)."""

    def __init__(
        self, message: str = "Malformed Stripe webhook event structure"
    ) -> None:
        super().__init__(message=message, error_code="MALFORMED_WEBHOOK_EVENT")


class StripeCustomerProfileMissingException(BadRequestException):
    """The host has no Stripe customer profile yet for this payment-method operation."""

    def __init__(
        self,
        message: str = "No Stripe customer profile found. Create a SetupIntent first.",
    ) -> None:
        super().__init__(message=message, error_code="STRIPE_CUSTOMER_PROFILE_MISSING")


class PaymentMethodNotOwnedException(ForbiddenException):
    """The Stripe payment method does not belong to the authenticated host (HTTP 403)."""

    def __init__(
        self, message: str = "Payment method does not belong to your account"
    ) -> None:
        super().__init__(message=message, error_code="PAYMENT_METHOD_NOT_OWNED")


class PaymentMethodNotFoundException(NotFoundException):
    """No payment method exists for the given id (HTTP 404)."""

    def __init__(self, message: str = "Payment method not found") -> None:
        super().__init__(message=message, error_code="PAYMENT_METHOD_NOT_FOUND")


class AutoTopupPaymentMethodRequiredException(BadRequestException):
    """Auto Top-up cannot be enabled before a default payment card is saved (HTTP 400)."""

    def __init__(
        self, message: str = "Please save a payment card before enabling Auto Top-up."
    ) -> None:
        super().__init__(message=message, error_code="AUTO_TOPUP_PAYMENT_METHOD_REQUIRED")


class AutoTopupThresholdRequiredException(BadRequestException):
    """Auto Top-up requires a threshold credits value when being enabled (HTTP 400)."""

    def __init__(
        self, message: str = "thresholdCredits is required when enabling Auto Top-up"
    ) -> None:
        super().__init__(message=message, error_code="AUTO_TOPUP_THRESHOLD_REQUIRED")


class AutoTopupPackCodeRequiredException(BadRequestException):
    """Auto Top-up requires a credit pack code when being enabled (HTTP 400)."""

    def __init__(
        self, message: str = "packCode is required when enabling Auto Top-up"
    ) -> None:
        super().__init__(message=message, error_code="AUTO_TOPUP_PACK_CODE_REQUIRED")


class FreePlanCancellationNotAllowedException(BadRequestException):
    """The FREE plan has no subscription to cancel (HTTP 400)."""

    def __init__(self, message: str = "Cannot cancel the FREE plan") -> None:
        super().__init__(message=message, error_code="FREE_PLAN_CANCELLATION_NOT_ALLOWED")


class SubscriptionAlreadyCancelledException(BadRequestException):
    """The subscription is already scheduled for or has completed cancellation (HTTP 400)."""

    def __init__(self, message: str = "Subscription is already cancelled") -> None:
        super().__init__(message=message, error_code="SUBSCRIPTION_ALREADY_CANCELLED")


class DefaultPlanNotConfiguredException(NotFoundException):
    """The FREE plan catalog row is missing, so no default plan can be assigned (HTTP 404)."""

    def __init__(self, message: str = "Default FREE plan is not configured") -> None:
        super().__init__(message=message, error_code="DEFAULT_PLAN_NOT_CONFIGURED")


class InsufficientWalletBalanceException(PaymentRequiredException):
    """The wallet's 3-bucket balance cannot cover the requested deduction (HTTP 402)."""

    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(
            message=message,
            details=details,
            error_code="INSUFFICIENT_WALLET_BALANCE",
        )


class DeletedHostSubscriptionCancelFailedException(ServiceUnavailableException):
    """Stripe could not cancel a deleted host's subscription; 503 makes Stripe redeliver."""

    def __init__(
        self, message: str = "Could not cancel the Stripe subscription of a deleted account"
    ) -> None:
        super().__init__(
            message=message,
            error_code="DELETED_HOST_SUBSCRIPTION_CANCEL_FAILED",
        )


class PromoCodeTypeMismatchException(ValidationException):
    """A promo code was used on the wrong flow (CREDIT_GRANT vs STRIPE_DISCOUNT) (HTTP 422)."""

    def __init__(
        self, message: str = "Promo code type does not match this redemption flow"
    ) -> None:
        super().__init__(message=message, error_code="PROMO_CODE_TYPE_MISMATCH")


class PromoCodeNotApplicableException(ValidationException):
    """The Stripe promo code does not apply to this item type or payment provider (HTTP 422)."""

    def __init__(
        self, message: str = "Promo code is not applicable to this checkout item"
    ) -> None:
        super().__init__(message=message, error_code="PROMO_CODE_NOT_APPLICABLE")


class PromoCodeMinAmountNotMetException(ValidationException):
    """The checkout amount is below the promo code's minimum order requirement (HTTP 422)."""

    def __init__(
        self, message: str = "Order amount does not meet the minimum required for this promo code"
    ) -> None:
        super().__init__(message=message, error_code="PROMO_CODE_MIN_AMOUNT_NOT_MET")


class PromoCodeBelowStripeMinimumException(ValidationException):
    """The discounted one-time charge is above $0 but below Stripe's $0.50 minimum (HTTP 422)."""

    def __init__(
        self, message: str = "Discounted amount is below the minimum Stripe charge of $0.50"
    ) -> None:
        super().__init__(message=message, error_code="PROMO_CODE_BELOW_STRIPE_MINIMUM")


class PromoCodeCheckoutPendingException(ConflictException):
    """The host already has an open checkout session reserving this promo code (HTTP 409)."""

    def __init__(
        self,
        message: str = "You already have a pending checkout using this promo code",
    ) -> None:
        super().__init__(message=message, error_code="PROMO_CODE_CHECKOUT_PENDING")


class PromoPreviewRateLimitedException(TooManyRequestsException):
    """A host checked too many discount codes in one minute (HTTP 429)."""

    def __init__(self, *, retry_after: int = 60) -> None:
        super().__init__(
            message="Too many promo code checks. Please retry later.",
            details={"retryAfter": retry_after},
            error_code="PROMO_PREVIEW_RATE_LIMITED",
        )


class PromoCodeStripeSyncException(ServiceUnavailableException):
    """Syncing a STRIPE_DISCOUNT promo code with the Stripe API failed (HTTP 503)."""

    def __init__(
        self, message: str = "Failed to sync promo code with Stripe"
    ) -> None:
        super().__init__(message=message, error_code="PROMO_CODE_STRIPE_SYNC_FAILED")


class InvalidVietQRWebhookAuthException(UnauthorizedException):
    """VietQR/SePay webhook request failed API key or HMAC authentication (HTTP 401)."""

    def __init__(
        self, message: str = "Invalid VietQR webhook authentication credentials"
    ) -> None:
        super().__init__(message=message, error_code="INVALID_VIETQR_WEBHOOK_AUTH")


class StripeWebhookSignatureException(BadRequestException):
    """Stripe webhook request failed `Stripe-Signature` verification (HTTP 400)."""

    def __init__(self, message: str = "Invalid Stripe webhook signature") -> None:
        super().__init__(message=message, error_code="STRIPE_WEBHOOK_SIGNATURE_INVALID")
