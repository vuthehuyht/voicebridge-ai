"""Unit tests for domain-specific billing/wallet exceptions (app.core.exceptions.billing)."""

from app.core.exceptions.billing import (
    AlreadySubscribedToPlanException,
    AutoTopupPackCodeRequiredException,
    AutoTopupPaymentMethodRequiredException,
    AutoTopupThresholdRequiredException,
    CreditPackNotFoundException,
    DefaultPlanNotConfiguredException,
    DeletedHostSubscriptionCancelFailedException,
    DuplicateTransactionException,
    FreePlanCancellationNotAllowedException,
    FreePlanCheckoutNotAllowedException,
    InsufficientWalletBalanceException,
    InvalidOrExpiredPromoCodeException,
    InvalidRedirectUrlException,
    InvalidTopupAmountException,
    InvalidWebhookPayloadException,
    MalformedWebhookEventException,
    NegativeUsageCostException,
    PaymentMethodNotFoundException,
    PaymentMethodNotOwnedException,
    PaymentTransactionNotFoundException,
    PlanDowngradeNotAvailableException,
    PlanDowngradeRequiresScheduleException,
    PlanNotFoundException,
    PlanStripePriceNotConfiguredException,
    PromoCodeAlreadyRedeemedException,
    PromoCodeRedemptionLimitReachedException,
    ReceiptNotAvailableException,
    RedirectUrlOriginNotAllowedException,
    StripeCustomerProfileMissingException,
    SubscriptionAlreadyCancelledException,
    UpgradeRequiredException,
    WalletNotFoundException,
    WebhookSigningSecretNotConfiguredException,
)


def test_wallet_not_found_matches_prior_not_found_exception() -> None:
    exc = WalletNotFoundException()
    assert exc.status_code == 404
    assert exc.error_code == "WALLET_NOT_FOUND"
    assert exc.message == "Host wallet not found"


def test_wallet_not_found_message_override() -> None:
    exc = WalletNotFoundException("Wallet for host 'abc' not found")
    assert exc.status_code == 404
    assert exc.error_code == "WALLET_NOT_FOUND"
    assert exc.message == "Wallet for host 'abc' not found"


def test_duplicate_transaction_requires_explicit_message() -> None:
    exc = DuplicateTransactionException("Transaction 'tx_1' has already been processed")
    assert exc.status_code == 409
    assert exc.error_code == "DUPLICATE_TRANSACTION"
    assert exc.message == "Transaction 'tx_1' has already been processed"


def test_invalid_topup_amount_matches_prior_validation_exception() -> None:
    exc = InvalidTopupAmountException()
    assert exc.status_code == 422
    assert exc.error_code == "INVALID_TOPUP_AMOUNT"
    assert exc.message == "Top-up amount must be strictly greater than 0"


def test_negative_usage_cost_matches_prior_validation_exception() -> None:
    exc = NegativeUsageCostException()
    assert exc.status_code == 422
    assert exc.error_code == "NEGATIVE_USAGE_COST"
    assert exc.message == "Usage cost cannot be negative"


def test_invalid_or_expired_promo_code_matches_prior_not_found_exception() -> None:
    exc = InvalidOrExpiredPromoCodeException()
    assert exc.status_code == 404
    assert exc.error_code == "INVALID_OR_EXPIRED_PROMO_CODE"
    assert exc.message == "Promo code is invalid or expired"


def test_promo_code_redemption_limit_reached_matches_prior_validation_exception() -> None:
    exc = PromoCodeRedemptionLimitReachedException()
    assert exc.status_code == 422
    assert exc.error_code == "PROMO_CODE_REDEMPTION_LIMIT_REACHED"
    assert exc.message == "Promo code has reached its maximum redemptions limit"


def test_promo_code_already_redeemed_matches_prior_conflict_exception() -> None:
    exc = PromoCodeAlreadyRedeemedException()
    assert exc.status_code == 409
    assert exc.error_code == "PROMO_CODE_ALREADY_REDEEMED"
    assert exc.message == "Promo code has already been redeemed"


def test_payment_transaction_not_found_matches_prior_not_found_exception() -> None:
    exc = PaymentTransactionNotFoundException()
    assert exc.status_code == 404
    assert exc.error_code == "PAYMENT_TRANSACTION_NOT_FOUND"
    assert exc.message == "Payment transaction not found"


def test_receipt_not_available_matches_prior_bad_request_exception() -> None:
    exc = ReceiptNotAvailableException()
    assert exc.status_code == 400
    assert exc.error_code == "RECEIPT_NOT_AVAILABLE"
    assert exc.message == "Receipt is only available for succeeded transactions"


def test_invalid_redirect_url_matches_prior_bad_request_exception() -> None:
    exc = InvalidRedirectUrlException()
    assert exc.status_code == 400
    assert exc.error_code == "INVALID_REDIRECT_URL"
    assert exc.message == "Invalid redirect URL"


def test_redirect_url_origin_not_allowed_matches_prior_bad_request_exception() -> None:
    exc = RedirectUrlOriginNotAllowedException()
    assert exc.status_code == 400
    assert exc.error_code == "REDIRECT_URL_ORIGIN_NOT_ALLOWED"
    assert exc.message == "Redirect URL origin is not allowed"


def test_free_plan_checkout_not_allowed_matches_prior_bad_request_exception() -> None:
    exc = FreePlanCheckoutNotAllowedException()
    assert exc.status_code == 400
    assert exc.error_code == "FREE_PLAN_CHECKOUT_NOT_ALLOWED"
    assert exc.message == "Cannot create a paid checkout session for the FREE plan"


def test_plan_not_found_requires_explicit_message() -> None:
    exc = PlanNotFoundException("Plan 'PRO' not found")
    assert exc.status_code == 404
    assert exc.error_code == "PLAN_NOT_FOUND"
    assert exc.message == "Plan 'PRO' not found"


def test_already_subscribed_to_plan_requires_explicit_message() -> None:
    exc = AlreadySubscribedToPlanException("You are already subscribed to the PRO plan")
    assert exc.status_code == 400
    assert exc.error_code == "ALREADY_SUBSCRIBED_TO_PLAN"
    assert exc.message == "You are already subscribed to the PRO plan"


def test_credit_pack_not_found_requires_explicit_message() -> None:
    exc = CreditPackNotFoundException("Credit pack 'PACK_100' not found")
    assert exc.status_code == 404
    assert exc.error_code == "CREDIT_PACK_NOT_FOUND"
    assert exc.message == "Credit pack 'PACK_100' not found"


def test_webhook_signing_secret_not_configured_matches_prior_bad_request_exception() -> None:
    exc = WebhookSigningSecretNotConfiguredException()
    assert exc.status_code == 400
    assert exc.error_code == "WEBHOOK_SIGNING_SECRET_NOT_CONFIGURED"
    assert exc.message == "Stripe webhook signing secret is not configured"


def test_invalid_webhook_payload_matches_prior_bad_request_exception() -> None:
    exc = InvalidWebhookPayloadException()
    assert exc.status_code == 400
    assert exc.error_code == "INVALID_WEBHOOK_PAYLOAD"
    assert exc.message == "Invalid Stripe webhook JSON payload"


def test_malformed_webhook_event_matches_prior_bad_request_exception() -> None:
    exc = MalformedWebhookEventException()
    assert exc.status_code == 400
    assert exc.error_code == "MALFORMED_WEBHOOK_EVENT"
    assert exc.message == "Malformed Stripe webhook event structure"


def test_stripe_customer_profile_missing_matches_prior_bad_request_exception() -> None:
    exc = StripeCustomerProfileMissingException()
    assert exc.status_code == 400
    assert exc.error_code == "STRIPE_CUSTOMER_PROFILE_MISSING"
    assert exc.message == "No Stripe customer profile found. Create a SetupIntent first."


def test_stripe_customer_profile_missing_message_override() -> None:
    exc = StripeCustomerProfileMissingException(
        "No Stripe customer profile found. Please save a card first."
    )
    assert exc.status_code == 400
    assert exc.error_code == "STRIPE_CUSTOMER_PROFILE_MISSING"
    assert exc.message == "No Stripe customer profile found. Please save a card first."


def test_payment_method_not_owned_matches_prior_forbidden_exception() -> None:
    exc = PaymentMethodNotOwnedException()
    assert exc.status_code == 403
    assert exc.error_code == "PAYMENT_METHOD_NOT_OWNED"
    assert exc.message == "Payment method does not belong to your account"


def test_payment_method_not_found_matches_prior_not_found_exception() -> None:
    exc = PaymentMethodNotFoundException()
    assert exc.status_code == 404
    assert exc.error_code == "PAYMENT_METHOD_NOT_FOUND"
    assert exc.message == "Payment method not found"


def test_auto_topup_payment_method_required_matches_prior_bad_request_exception() -> None:
    exc = AutoTopupPaymentMethodRequiredException()
    assert exc.status_code == 400
    assert exc.error_code == "AUTO_TOPUP_PAYMENT_METHOD_REQUIRED"
    assert exc.message == "Please save a payment card before enabling Auto Top-up."


def test_auto_topup_threshold_required_matches_prior_bad_request_exception() -> None:
    exc = AutoTopupThresholdRequiredException()
    assert exc.status_code == 400
    assert exc.error_code == "AUTO_TOPUP_THRESHOLD_REQUIRED"
    assert exc.message == "thresholdCredits is required when enabling Auto Top-up"


def test_auto_topup_pack_code_required_matches_prior_bad_request_exception() -> None:
    exc = AutoTopupPackCodeRequiredException()
    assert exc.status_code == 400
    assert exc.error_code == "AUTO_TOPUP_PACK_CODE_REQUIRED"
    assert exc.message == "packCode is required when enabling Auto Top-up"


def test_free_plan_cancellation_not_allowed_matches_prior_bad_request_exception() -> None:
    exc = FreePlanCancellationNotAllowedException()
    assert exc.status_code == 400
    assert exc.error_code == "FREE_PLAN_CANCELLATION_NOT_ALLOWED"
    assert exc.message == "Cannot cancel the FREE plan"


def test_subscription_already_cancelled_matches_prior_bad_request_exception() -> None:
    exc = SubscriptionAlreadyCancelledException()
    assert exc.status_code == 400
    assert exc.error_code == "SUBSCRIPTION_ALREADY_CANCELLED"
    assert exc.message == "Subscription is already cancelled"


def test_default_plan_not_configured_matches_prior_not_found_exception() -> None:
    exc = DefaultPlanNotConfiguredException()
    assert exc.status_code == 404
    assert exc.error_code == "DEFAULT_PLAN_NOT_CONFIGURED"
    assert exc.message == "Default FREE plan is not configured"


def test_insufficient_wallet_balance_matches_prior_payment_required_exception() -> None:
    exc = InsufficientWalletBalanceException(
        "Insufficient credits: current balance is 1.00 Cr, required 5.00 Cr"
    )
    assert exc.status_code == 402
    assert exc.error_code == "INSUFFICIENT_WALLET_BALANCE"
    assert exc.message == "Insufficient credits: current balance is 1.00 Cr, required 5.00 Cr"


def test_deleted_host_subscription_cancel_failed_exception() -> None:
    exc = DeletedHostSubscriptionCancelFailedException()
    assert exc.status_code == 503
    assert exc.error_code == "DELETED_HOST_SUBSCRIPTION_CANCEL_FAILED"


def test_upgrade_required_exception() -> None:
    exc = UpgradeRequiredException(feature="tts", required_plan="PRO", current_plan="FREE")
    assert exc.status_code == 403
    assert exc.error_code == "UPGRADE_REQUIRED"
    assert exc.details == {"feature": "tts", "requiredPlan": "PRO", "currentPlan": "FREE"}


def test_scheduled_downgrade_exceptions() -> None:
    schedule = PlanDowngradeRequiresScheduleException()
    assert (schedule.status_code, schedule.error_code) == (400, "PLAN_DOWNGRADE_REQUIRES_SCHEDULE")
    assert "/api/v1/subscriptions/downgrade" in schedule.message

    unavailable = PlanDowngradeNotAvailableException("planCode must be a lower paid plan")
    assert (unavailable.status_code, unavailable.message) == (
        400,
        "planCode must be a lower paid plan",
    )
    assert unavailable.error_code == "PLAN_DOWNGRADE_NOT_AVAILABLE"

    price = PlanStripePriceNotConfiguredException("PRO")
    assert (price.status_code, price.error_code) == (503, "PLAN_STRIPE_PRICE_NOT_CONFIGURED")
    assert "PRO" in price.message


def test_stripe_promo_domain_exceptions() -> None:
    from app.core.exceptions.billing import (
        PromoCodeBelowStripeMinimumException,
        PromoCodeCheckoutPendingException,
        PromoCodeMinAmountNotMetException,
        PromoCodeNotApplicableException,
        PromoCodeStripeSyncException,
        PromoCodeTypeMismatchException,
        PromoPreviewRateLimitedException,
    )

    cases = [
        (PromoCodeTypeMismatchException(), 422, "PROMO_CODE_TYPE_MISMATCH"),
        (PromoCodeNotApplicableException(), 422, "PROMO_CODE_NOT_APPLICABLE"),
        (PromoCodeMinAmountNotMetException(), 422, "PROMO_CODE_MIN_AMOUNT_NOT_MET"),
        (PromoCodeBelowStripeMinimumException(), 422, "PROMO_CODE_BELOW_STRIPE_MINIMUM"),
        (PromoCodeCheckoutPendingException(), 409, "PROMO_CODE_CHECKOUT_PENDING"),
        (PromoCodeStripeSyncException(), 503, "PROMO_CODE_STRIPE_SYNC_FAILED"),
        (PromoPreviewRateLimitedException(), 429, "PROMO_PREVIEW_RATE_LIMITED"),
    ]
    for exc, status_code, error_code in cases:
        assert (exc.status_code, exc.error_code) == (status_code, error_code)


def test_promo_preview_rate_limited_exception_carries_retry_after() -> None:
    from app.core.exceptions import PromoPreviewRateLimitedException

    assert PromoPreviewRateLimitedException(retry_after=12).details == {"retryAfter": 12}


def test_webhook_auth_and_signature_exceptions() -> None:
    from app.core.exceptions import (
        InvalidVietQRWebhookAuthException,
        StripeWebhookSignatureException,
    )

    vietqr_exc = InvalidVietQRWebhookAuthException()
    assert (vietqr_exc.status_code, vietqr_exc.error_code) == (
        401,
        "INVALID_VIETQR_WEBHOOK_AUTH",
    )

    stripe_exc = StripeWebhookSignatureException("Missing Stripe-Signature header")
    assert (stripe_exc.status_code, stripe_exc.error_code, stripe_exc.message) == (
        400,
        "STRIPE_WEBHOOK_SIGNATURE_INVALID",
        "Missing Stripe-Signature header",
    )
