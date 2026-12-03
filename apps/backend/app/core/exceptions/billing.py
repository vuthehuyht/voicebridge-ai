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
        self, message: str = "Insufficient wallet balance", details: dict[str, Any] | None = None
    ) -> None:
        super().__init__(
            message=message,
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            error_code="INSUFFICIENT_FUNDS",
            details=details,
        )


class WalletNotFoundException(NotFoundException):
    """No wallet row exists for the given host (HTTP 404)."""

    def __init__(self, message: str = "Host wallet not found") -> None:
        super().__init__(message=message)


class DuplicateTransactionException(ConflictException):
    """A payment transaction with this provider id was already processed (HTTP 409)."""

    def __init__(self, message: str) -> None:
        super().__init__(message=message)


class InvalidTopupAmountException(ValidationException):
    """A top-up amount of zero or less was requested (HTTP 422)."""

    def __init__(
        self, message: str = "Top-up amount must be strictly greater than 0"
    ) -> None:
        super().__init__(message=message)


class NegativeUsageCostException(ValidationException):
    """A negative usage cost was passed to wallet deduction (HTTP 422)."""

    def __init__(self, message: str = "Usage cost cannot be negative") -> None:
        super().__init__(message=message)


class InvalidOrExpiredPromoCodeException(NotFoundException):
    """The promo code does not exist, is inactive, or has expired (HTTP 404)."""

    def __init__(self, message: str = "Promo code is invalid or expired") -> None:
        super().__init__(message=message)


class PromoCodeRedemptionLimitReachedException(ValidationException):
    """The promo code has already been redeemed the maximum number of times (HTTP 422)."""

    def __init__(
        self, message: str = "Promo code has reached its maximum redemptions limit"
    ) -> None:
        super().__init__(message=message)


class PromoCodeAlreadyRedeemedException(ConflictException):
    """This host already redeemed this promo code (HTTP 409, unique-constraint race)."""

    def __init__(self, message: str = "Promo code has already been redeemed") -> None:
        super().__init__(message=message)


class PaymentTransactionNotFoundException(NotFoundException):
    """No payment transaction exists for the given id (HTTP 404)."""

    def __init__(self, message: str = "Payment transaction not found") -> None:
        super().__init__(message=message)


class ReceiptNotAvailableException(BadRequestException):
    """A receipt was requested for a transaction that never succeeded (HTTP 400)."""

    def __init__(
        self, message: str = "Receipt is only available for succeeded transactions"
    ) -> None:
        super().__init__(message=message)


class InvalidRedirectUrlException(BadRequestException):
    """The checkout success/cancel redirect URL failed basic validation (HTTP 400)."""

    def __init__(self, message: str = "Invalid redirect URL") -> None:
        super().__init__(message=message)


class RedirectUrlOriginNotAllowedException(BadRequestException):
    """The checkout redirect URL's origin is not on the allowed-origins list (HTTP 400)."""

    def __init__(self, message: str = "Redirect URL origin is not allowed") -> None:
        super().__init__(message=message)


class FreePlanCheckoutNotAllowedException(BadRequestException):
    """A paid checkout session cannot be created for the FREE plan (HTTP 400)."""

    def __init__(
        self, message: str = "Cannot create a paid checkout session for the FREE plan"
    ) -> None:
        super().__init__(message=message)


class PlanNotFoundException(NotFoundException):
    """No plan exists for the given plan code (HTTP 404)."""

    def __init__(self, message: str) -> None:
        super().__init__(message=message)


class AlreadySubscribedToPlanException(BadRequestException):
    """The host is already subscribed to the requested plan (HTTP 400)."""

    def __init__(self, message: str) -> None:
        super().__init__(message=message)


class PlanDowngradeRequiresScheduleException(BadRequestException):
    """Checkout only buys or upgrades; a lower plan starts at the period end (HTTP 400)."""

    def __init__(
        self,
        message: str = (
            "A lower plan takes effect at the end of the current period; "
            "schedule it with POST /api/v1/subscriptions/downgrade"
        ),
    ) -> None:
        super().__init__(message=message)
        self.error_code = "PLAN_DOWNGRADE_REQUIRES_SCHEDULE"


class PlanDowngradeNotAvailableException(BadRequestException):
    """The requested plan change cannot be scheduled as a downgrade (HTTP 400)."""

    def __init__(self, message: str) -> None:
        super().__init__(message=message)
        self.error_code = "PLAN_DOWNGRADE_NOT_AVAILABLE"


class PlanStripePriceNotConfiguredException(ServiceUnavailableException):
    """A scheduled plan change needs the plan's Stripe Price, which is not configured (503)."""

    def __init__(self, plan_code: str) -> None:
        super().__init__(message=f"Plan {plan_code} has no Stripe price configured")
        self.error_code = "PLAN_STRIPE_PRICE_NOT_CONFIGURED"


class CreditPackNotFoundException(NotFoundException):
    """No credit pack exists for the given pack code (HTTP 404)."""

    def __init__(self, message: str) -> None:
        super().__init__(message=message)


class WebhookSigningSecretNotConfiguredException(BadRequestException):
    """The Stripe webhook signing secret is missing from configuration (HTTP 400)."""

    def __init__(
        self, message: str = "Stripe webhook signing secret is not configured"
    ) -> None:
        super().__init__(message=message)


class InvalidWebhookPayloadException(BadRequestException):
    """The Stripe webhook body is not valid JSON (HTTP 400)."""

    def __init__(self, message: str = "Invalid Stripe webhook JSON payload") -> None:
        super().__init__(message=message)


class MalformedWebhookEventException(BadRequestException):
    """The Stripe webhook JSON does not match the expected event structure (HTTP 400)."""

    def __init__(
        self, message: str = "Malformed Stripe webhook event structure"
    ) -> None:
        super().__init__(message=message)


class StripeCustomerProfileMissingException(BadRequestException):
    """The host has no Stripe customer profile yet for this payment-method operation."""

    def __init__(
        self,
        message: str = "No Stripe customer profile found. Create a SetupIntent first.",
    ) -> None:
        super().__init__(message=message)


class PaymentMethodNotOwnedException(ForbiddenException):
    """The Stripe payment method does not belong to the authenticated host (HTTP 403)."""

    def __init__(
        self, message: str = "Payment method does not belong to your account"
    ) -> None:
        super().__init__(message=message)


class PaymentMethodNotFoundException(NotFoundException):
    """No payment method exists for the given id (HTTP 404)."""

    def __init__(self, message: str = "Payment method not found") -> None:
        super().__init__(message=message)


class AutoTopupPaymentMethodRequiredException(BadRequestException):
    """Auto Top-up cannot be enabled before a default payment card is saved (HTTP 400)."""

    def __init__(
        self, message: str = "Please save a payment card before enabling Auto Top-up."
    ) -> None:
        super().__init__(message=message)


class AutoTopupThresholdRequiredException(BadRequestException):
    """Auto Top-up requires a threshold credits value when being enabled (HTTP 400)."""

    def __init__(
        self, message: str = "thresholdCredits is required when enabling Auto Top-up"
    ) -> None:
        super().__init__(message=message)


class AutoTopupPackCodeRequiredException(BadRequestException):
    """Auto Top-up requires a credit pack code when being enabled (HTTP 400)."""

    def __init__(
        self, message: str = "packCode is required when enabling Auto Top-up"
    ) -> None:
        super().__init__(message=message)


class FreePlanCancellationNotAllowedException(BadRequestException):
    """The FREE plan has no subscription to cancel (HTTP 400)."""

    def __init__(self, message: str = "Cannot cancel the FREE plan") -> None:
        super().__init__(message=message)


class SubscriptionAlreadyCancelledException(BadRequestException):
    """The subscription is already scheduled for or has completed cancellation (HTTP 400)."""

    def __init__(self, message: str = "Subscription is already cancelled") -> None:
        super().__init__(message=message)


class DefaultPlanNotConfiguredException(NotFoundException):
    """The FREE plan catalog row is missing, so no default plan can be assigned (HTTP 404)."""

    def __init__(self, message: str = "Default FREE plan is not configured") -> None:
        super().__init__(message=message)


class InsufficientWalletBalanceException(PaymentRequiredException):
    """The wallet's 3-bucket balance cannot cover the requested deduction (HTTP 402)."""

    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message=message, details=details)


class DeletedHostSubscriptionCancelFailedException(ServiceUnavailableException):
    """Stripe could not cancel a deleted host's subscription; 503 makes Stripe redeliver."""

    def __init__(
        self, message: str = "Could not cancel the Stripe subscription of a deleted account"
    ) -> None:
        super().__init__(message=message)
