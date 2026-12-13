"""Response Schemas for 3-Bucket Wallet, Payment History, Usage Ledger, Stripe & Auto Top-up."""

from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class WalletDetailResponse(BaseModel):
    """Full 3-bucket credit wallet state returned by GET /api/v1/wallets/me."""

    promo_credits: Decimal = Field(..., alias="promoCredits")
    promo_expires_at: datetime | None = Field(default=None, alias="promoExpiresAt")
    plan_credits: Decimal = Field(..., alias="planCredits")
    plan_credits_expires_at: datetime | None = Field(default=None, alias="planCreditsExpiresAt")
    topup_credits: Decimal = Field(..., alias="topupCredits")
    total_credits: Decimal = Field(..., alias="totalCredits")
    auto_degrade_tts: bool = Field(..., alias="autoDegradeTts")
    auto_topup_enabled: bool = Field(..., alias="autoTopupEnabled")
    auto_topup_threshold_credits: Decimal | None = Field(
        default=None, alias="autoTopupThresholdCredits"
    )
    auto_topup_pack_code: str | None = Field(default=None, alias="autoTopupPackCode")
    default_payment_method_id: str | None = Field(default=None, alias="defaultPaymentMethodId")

    model_config = ConfigDict(populate_by_name=True)


class PromoRedeemResponse(BaseModel):
    """Result of redeeming a promotional credit code."""

    code: str
    credits_granted: Decimal = Field(..., alias="creditsGranted")
    promo_expires_at: datetime | None = Field(default=None, alias="promoExpiresAt")
    wallet: WalletDetailResponse

    model_config = ConfigDict(populate_by_name=True)


class TopupTransactionItem(BaseModel):
    """Single row in the host's Top-up & Subscription payment history."""

    id: str
    transaction_id: str = Field(..., alias="transactionId")
    type: str
    provider: str
    status: str
    amount_usd: Decimal = Field(..., alias="amountUsd")
    credits_granted: Decimal = Field(..., alias="creditsGranted")
    bonus_credits: Decimal = Field(..., alias="bonusCredits")
    bucket: str | None = None
    plan_code: str | None = Field(default=None, alias="planCode")
    pack_code: str | None = Field(default=None, alias="packCode")
    receipt_url: str | None = Field(default=None, alias="receiptUrl")
    created_at: datetime = Field(..., alias="createdAt")
    completed_at: datetime | None = Field(default=None, alias="completedAt")

    model_config = ConfigDict(populate_by_name=True)


class TopupHistoryResponse(BaseModel):
    """Paginated payment transaction history (GET /api/v1/wallets/me/topup-history)."""

    items: list[TopupTransactionItem]
    total: int
    page: int
    limit: int


class UsageHistoryItem(BaseModel):
    """Single immutable row from credit_ledger (GET /api/v1/wallets/me/usage-history)."""

    id: str
    event_type: str = Field(..., alias="eventType")
    reference_id: str | None = Field(default=None, alias="referenceId")
    description: str
    credits_delta: Decimal = Field(..., alias="creditsDelta")
    bucket_breakdown: dict[str, Any] = Field(default_factory=dict, alias="bucketBreakdown")
    balance_after: Decimal = Field(..., alias="balanceAfter")
    created_at: datetime = Field(..., alias="createdAt")

    model_config = ConfigDict(populate_by_name=True)


class UsageHistoryResponse(BaseModel):
    """Paginated credit ledger history."""

    items: list[UsageHistoryItem]
    total: int
    page: int
    limit: int


class SessionIntervalItem(BaseModel):
    """Per-interval usage breakdown row for a single translation session."""

    interval_index: int = Field(..., alias="intervalIndex")
    start_time: datetime = Field(..., alias="startTime")
    end_time: datetime = Field(..., alias="endTime")
    duration_seconds: Decimal = Field(..., alias="durationSeconds")
    audio_seconds: Decimal = Field(..., alias="audioSeconds")
    listener_seconds: int = Field(..., alias="listenerSeconds")
    mt_character_count: int = Field(..., alias="mtCharacterCount")
    tts_character_count: int = Field(..., alias="ttsCharacterCount")
    credits_deducted: Decimal = Field(..., alias="creditsDeducted")
    deducted_breakdown: dict[str, Any] = Field(default_factory=dict, alias="deductedBreakdown")

    model_config = ConfigDict(populate_by_name=True)


class SessionBreakdownResponse(BaseModel):
    """Aggregated and per-interval credit breakdown for one room session."""

    room_id: str = Field(..., alias="roomId")
    room_title: str = Field(..., alias="roomTitle")
    total_audio_seconds: Decimal = Field(..., alias="totalAudioSeconds")
    total_listener_seconds: int = Field(..., alias="totalListenerSeconds")
    total_translated_chars: int = Field(..., alias="totalTranslatedChars")
    total_tts_chars: int = Field(..., alias="totalTtsChars")
    stt_credits: Decimal = Field(..., alias="sttCredits")
    mt_credits: Decimal = Field(..., alias="mtCredits")
    tts_credits: Decimal = Field(..., alias="ttsCredits")
    listener_credits: Decimal = Field(..., alias="listenerCredits")
    total_credits: Decimal = Field(..., alias="totalCredits")
    bucket_breakdown: dict[str, str] = Field(default_factory=dict, alias="bucketBreakdown")
    intervals: list[SessionIntervalItem]

    model_config = ConfigDict(populate_by_name=True)


class CheckoutSessionResponse(BaseModel):
    """Stripe or VietQR Checkout Session payload for subscriptions and credit packs."""

    session_id: str | None = Field(default=None, alias="sessionId")
    checkout_url: str | None = Field(default=None, alias="checkoutUrl")
    transaction_id: str = Field(..., alias="transactionId")
    provider: str
    amount_usd: Decimal = Field(..., alias="amountUsd")
    credits_granted: Decimal = Field(..., alias="creditsGranted")
    bonus_credits: Decimal = Field(..., alias="bonusCredits")
    tx_code: str | None = Field(default=None, alias="txCode")
    qr_code_data_url: str | None = Field(default=None, alias="qrCodeDataUrl")
    qr_payload: str | None = Field(default=None, alias="qrPayload")
    amount_vnd: int | None = Field(default=None, alias="amountVnd")
    exchange_rate: int | None = Field(default=None, alias="exchangeRate")
    bank_name: str | None = Field(default=None, alias="bankName")
    bank_bin: str | None = Field(default=None, alias="bankBin")
    account_number: str | None = Field(default=None, alias="accountNumber")
    account_name: str | None = Field(default=None, alias="accountName")
    expires_at: datetime | None = Field(default=None, alias="expiresAt")

    model_config = ConfigDict(populate_by_name=True)


class WalletTransactionStatusResponse(BaseModel):
    """Polling status payload for a host's payment transaction (VietQR modal)."""

    transaction_id: str = Field(..., alias="transactionId")
    provider: str
    type: str
    status: str
    amount_usd: Decimal = Field(..., alias="amountUsd")
    amount_vnd: int | None = Field(default=None, alias="amountVnd")
    credits_granted: Decimal = Field(..., alias="creditsGranted")
    bonus_credits: Decimal = Field(..., alias="bonusCredits")
    expires_at: datetime | None = Field(default=None, alias="expiresAt")
    completed_at: datetime | None = Field(default=None, alias="completedAt")

    model_config = ConfigDict(populate_by_name=True)


class CancelCheckoutResponse(BaseModel):
    """Status of a host's Stripe checkout after the cancel landing tried to release it."""

    transaction_id: str = Field(..., alias="transactionId")
    status: str

    model_config = ConfigDict(populate_by_name=True)


class SetupIntentResponse(BaseModel):
    """Stripe SetupIntent client secret for saving a card off-session."""

    setup_intent_id: str = Field(..., alias="setupIntentId")
    client_secret: str = Field(..., alias="clientSecret")
    customer_id: str = Field(..., alias="customerId")

    model_config = ConfigDict(populate_by_name=True)


class PaymentMethodItem(BaseModel):
    """Non-sensitive representation of a host's saved payment card."""

    id: str
    brand: str
    last4: str
    exp_month: int = Field(..., alias="expMonth")
    exp_year: int = Field(..., alias="expYear")
    is_default: bool = Field(..., alias="isDefault")

    model_config = ConfigDict(populate_by_name=True)


class PaymentMethodListResponse(BaseModel):
    """Saved payment methods for a BUSINESS+ host."""

    items: list[PaymentMethodItem]
    default_payment_method_id: str | None = Field(default=None, alias="defaultPaymentMethodId")

    model_config = ConfigDict(populate_by_name=True)


class StripeWebhookResponse(BaseModel):
    """Acknowledgement returned to Stripe webhook delivery."""

    received: bool = True
    event_type: str = Field(..., alias="eventType")
    processed: bool

    model_config = ConfigDict(populate_by_name=True)


class VietQRWebhookResponse(BaseModel):
    """Acknowledgement returned to SePay / VietQR webhook delivery."""

    received: bool = True
    status: str
    tx_code: str | None = Field(default=None, alias="txCode")

    model_config = ConfigDict(populate_by_name=True)


class PromoPreviewItem(BaseModel):
    """Discounted price of one plan or credit pack, or why the code does not apply to it."""

    item_code: str = Field(..., alias="itemCode")
    original_amount_usd: Decimal = Field(..., alias="originalAmountUsd")
    discount_amount_usd: Decimal = Field(..., alias="discountAmountUsd")
    final_amount_usd: Decimal = Field(..., alias="finalAmountUsd")
    eligible: bool
    reason_code: str | None = Field(default=None, alias="reasonCode")

    model_config = ConfigDict(populate_by_name=True)


class PromoPreviewResponse(BaseModel):
    """Promo terms plus a per-item price breakdown, so each card shows its own final price."""

    code: str
    item_type: str = Field(..., alias="itemType")
    discount_type: str = Field(..., alias="discountType")
    discount_value: Decimal = Field(..., alias="discountValue")
    duration: str | None = None
    duration_in_months: int | None = Field(default=None, alias="durationInMonths")
    items: list[PromoPreviewItem]

    model_config = ConfigDict(populate_by_name=True)
