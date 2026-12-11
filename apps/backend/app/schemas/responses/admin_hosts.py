"""Response schemas for System Admin Host 360°, Wallet & Anti-Abuse (ADM-02 / FR-605)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class AdminHostListItem(BaseModel):
    """Summary row in the paginated Admin Hosts directory."""

    model_config = ConfigDict(populate_by_name=True)

    id: str
    email: str
    full_name: str = Field(serialization_alias="fullName")
    role: str
    status: str
    plan_code: str | None = Field(serialization_alias="planCode")
    total_credits: float = Field(serialization_alias="totalCredits")
    created_at: datetime = Field(serialization_alias="createdAt")


class AdminHostListResponse(BaseModel):
    """Paginated list of hosts for `/admin/hosts`."""

    model_config = ConfigDict(populate_by_name=True)

    items: list[AdminHostListItem]
    total: int
    page: int
    page_size: int = Field(serialization_alias="pageSize")


class AdminHostProfileSummary(BaseModel):
    """Host profile and VAT billing metadata."""

    model_config = ConfigDict(populate_by_name=True)

    full_name: str = Field(serialization_alias="fullName")
    phone_number: str | None = Field(serialization_alias="phoneNumber")
    timezone: str
    company_name: str | None = Field(serialization_alias="companyName")
    tax_code: str | None = Field(serialization_alias="taxCode")
    company_address: str | None = Field(serialization_alias="companyAddress")
    stripe_customer_id: str | None = Field(serialization_alias="stripeCustomerId")


class AdminHostSubscriptionSummary(BaseModel):
    """Current subscription status and period for Host 360° view."""

    model_config = ConfigDict(populate_by_name=True)

    plan_code: str = Field(serialization_alias="planCode")
    plan_name: str = Field(serialization_alias="planName")
    status: str
    payment_provider: str = Field(serialization_alias="paymentProvider")
    current_period_start: datetime | None = Field(serialization_alias="currentPeriodStart")
    current_period_end: datetime | None = Field(serialization_alias="currentPeriodEnd")
    cancel_at_period_end: bool = Field(serialization_alias="cancelAtPeriodEnd")


class AdminHostWalletSummary(BaseModel):
    """3-bucket credit balances and expiry metadata."""

    model_config = ConfigDict(populate_by_name=True)

    promo_credits: float = Field(serialization_alias="promoCredits")
    promo_expires_at: datetime | None = Field(serialization_alias="promoExpiresAt")
    plan_credits: float = Field(serialization_alias="planCredits")
    plan_credits_expires_at: datetime | None = Field(serialization_alias="planCreditsExpiresAt")
    topup_credits: float = Field(serialization_alias="topupCredits")
    total_credits: float = Field(serialization_alias="totalCredits")
    auto_degrade_tts: bool = Field(serialization_alias="autoDegradeTts")
    auto_topup_enabled: bool = Field(serialization_alias="autoTopupEnabled")


class AdminPromoGrantItem(BaseModel):
    """Individual promo tranche in Host 360° view."""

    model_config = ConfigDict(populate_by_name=True)

    id: str
    initial_credits: float = Field(serialization_alias="initialCredits")
    remaining_credits: float = Field(serialization_alias="remainingCredits")
    expires_at: datetime = Field(serialization_alias="expiresAt")
    source_reference: str | None = Field(serialization_alias="sourceReference")
    created_at: datetime = Field(serialization_alias="createdAt")


class AdminHostTransactionItem(BaseModel):
    """Recent payment transaction row in Host 360° view."""

    model_config = ConfigDict(populate_by_name=True)

    id: str
    transaction_id: str = Field(serialization_alias="transactionId")
    type: str
    provider: str
    amount: float
    credits_granted: float = Field(serialization_alias="creditsGranted")
    bonus_credits: float = Field(serialization_alias="bonusCredits")
    status: str
    created_at: datetime = Field(serialization_alias="createdAt")


class AdminHostShareLinkItem(BaseModel):
    """Transcript share link attached to a host room."""

    model_config = ConfigDict(populate_by_name=True)

    id: str
    token_hint: str = Field(serialization_alias="tokenHint")
    expires_at: datetime = Field(serialization_alias="expiresAt")
    revoked_at: datetime | None = Field(serialization_alias="revokedAt")
    access_count: int = Field(serialization_alias="accessCount")


class AdminHostRoomItem(BaseModel):
    """Recent room row in Host 360° view with export status and share links."""

    model_config = ConfigDict(populate_by_name=True)

    id: str
    room_code: str | None = Field(serialization_alias="roomCode")
    title: str
    mode: str
    status: str
    total_credits_used: float = Field(serialization_alias="totalCreditsUsed")
    total_duration_sec: int = Field(serialization_alias="totalDurationSec")
    export_status: str | None = Field(serialization_alias="exportStatus")
    export_error: str | None = Field(serialization_alias="exportError")
    created_at: datetime = Field(serialization_alias="createdAt")
    share_links: list[AdminHostShareLinkItem] = Field(serialization_alias="shareLinks")


class AdminHostDetailResponse(BaseModel):
    """Complete Host 360° detail payload."""

    model_config = ConfigDict(populate_by_name=True)

    id: str
    email: str
    role: str
    status: str
    created_at: datetime = Field(serialization_alias="createdAt")
    profile: AdminHostProfileSummary | None
    subscription: AdminHostSubscriptionSummary | None
    wallet: AdminHostWalletSummary | None
    promo_grants: list[AdminPromoGrantItem] = Field(serialization_alias="promoGrants")
    recent_transactions: list[AdminHostTransactionItem] = Field(
        serialization_alias="recentTransactions"
    )
    recent_rooms: list[AdminHostRoomItem] = Field(serialization_alias="recentRooms")


class AdminHostStatusResponse(BaseModel):
    """Result of suspending or activating a host account."""

    model_config = ConfigDict(populate_by_name=True)

    host_id: str = Field(serialization_alias="hostId")
    status: str
    ended_room_ids: list[str] = Field(serialization_alias="endedRoomIds")


class AdminHostSubscriptionResponse(BaseModel):
    """Result of assigning a manual B2B subscription."""

    model_config = ConfigDict(populate_by_name=True)

    host_id: str = Field(serialization_alias="hostId")
    plan_code: str = Field(serialization_alias="planCode")
    status: str
    payment_provider: str = Field(serialization_alias="paymentProvider")
    current_period_start: datetime = Field(serialization_alias="currentPeriodStart")
    current_period_end: datetime = Field(serialization_alias="currentPeriodEnd")
    credits_granted: float = Field(serialization_alias="creditsGranted")


class AdminWalletAdjustResponse(BaseModel):
    """Result of a manual 3-bucket wallet adjustment."""

    model_config = ConfigDict(populate_by_name=True)

    host_id: str = Field(serialization_alias="hostId")
    bucket: Literal["PROMO", "PLAN", "TOPUP"]
    credits_delta: float = Field(serialization_alias="creditsDelta")
    promo_credits: float = Field(serialization_alias="promoCredits")
    plan_credits: float = Field(serialization_alias="planCredits")
    topup_credits: float = Field(serialization_alias="topupCredits")
    total_credits: float = Field(serialization_alias="totalCredits")
    ledger_id: str = Field(serialization_alias="ledgerId")


class AdminRetryExportResponse(BaseModel):
    """Result of re-queuing a failed transcript export."""

    model_config = ConfigDict(populate_by_name=True)

    room_id: str = Field(serialization_alias="roomId")
    export_status: str = Field(serialization_alias="exportStatus")


class AdminRevokeShareLinkResponse(BaseModel):
    """Result of revoking a transcript share link."""

    model_config = ConfigDict(populate_by_name=True)

    link_id: str = Field(serialization_alias="linkId")
    room_id: str = Field(serialization_alias="roomId")
    revoked_at: datetime = Field(serialization_alias="revokedAt")


class AdminAntiAbuseDomainsResponse(BaseModel):
    """Built-in and Redis-managed custom disposable email domain lists."""

    model_config = ConfigDict(populate_by_name=True)

    builtin_domains: list[str] = Field(serialization_alias="builtinDomains")
    custom_domains: list[str] = Field(serialization_alias="customDomains")


class AdminRateLimitIpItem(BaseModel):
    """Active FREE registration IP rate-limit entry in Redis."""

    model_config = ConfigDict(populate_by_name=True)

    ip: str
    attempts: int
    max_attempts: int = Field(serialization_alias="maxAttempts")
    ttl_seconds: int = Field(serialization_alias="ttlSeconds")


class AdminRateLimitListResponse(BaseModel):
    """List of currently tracked IP rate-limit buckets."""

    model_config = ConfigDict(populate_by_name=True)

    items: list[AdminRateLimitIpItem]


class AdminDeletedCooldownItem(BaseModel):
    """Deleted account re-registration cooldown record."""

    model_config = ConfigDict(populate_by_name=True)

    id: str
    email_hash: str = Field(serialization_alias="emailHash")
    deleted_at: datetime = Field(serialization_alias="deletedAt")
    re_register_allowed_at: datetime = Field(serialization_alias="reRegisterAllowedAt")
    deletion_count: int = Field(serialization_alias="deletionCount")
    is_active: bool = Field(serialization_alias="isActive")


class AdminDeletedCooldownListResponse(BaseModel):
    """Paginated list of deleted account cooldown records."""

    model_config = ConfigDict(populate_by_name=True)

    items: list[AdminDeletedCooldownItem]
    total: int
    page: int
    page_size: int = Field(serialization_alias="pageSize")
