"""Response schemas for System Admin Payment Reconciliation & Refunds (ADM-04 / FR-607)."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class AdminTransactionVatInfo(BaseModel):
    """VAT invoicing metadata snapshot from user_profiles."""

    model_config = ConfigDict(populate_by_name=True)

    company_name: str | None = Field(default=None, alias="companyName")
    tax_code: str | None = Field(default=None, alias="taxCode")
    address: str | None = Field(default=None, alias="address")


class AdminTransactionItem(BaseModel):
    """Platform-wide payment transaction item for Admin reconciliation table."""

    model_config = ConfigDict(populate_by_name=True)

    id: str
    transaction_id: str = Field(alias="transactionId")
    host_id: str = Field(alias="hostId")
    host_email: str = Field(alias="hostEmail")
    host_full_name: str | None = Field(default=None, alias="hostFullName")
    type: str
    provider: str
    status: str
    amount_usd: float = Field(alias="amountUsd")
    credits_granted: float = Field(alias="creditsGranted")
    bonus_credits: float = Field(alias="bonusCredits")
    bucket: str | None = None
    bank_ref_code: str | None = Field(default=None, alias="bankRefCode")
    refund_id: str | None = Field(default=None, alias="refundId")
    credits_clawed_back: float | None = Field(default=None, alias="creditsClawedBack")
    # VietQR money that arrived but was not (or not fully) credited and needs an admin:
    # LATE_TRANSFER, AMOUNT_MISMATCH, OVERPAID, DUPLICATE_TRANSFER, HOST_DELETED,
    # STRIPE_CANCEL_PENDING.
    review_flags: list[str] = Field(default_factory=list, alias="reviewFlags")
    created_at: datetime = Field(alias="createdAt")
    completed_at: datetime | None = Field(default=None, alias="completedAt")
    vat_info: AdminTransactionVatInfo | None = Field(default=None, alias="vatInfo")


class AdminTransactionListResponse(BaseModel):
    """Paginated payment transaction list for System Admin."""

    model_config = ConfigDict(populate_by_name=True)

    items: list[AdminTransactionItem]
    total: int
    page: int
    page_size: int = Field(alias="pageSize")
    total_pages: int = Field(alias="totalPages")


class AdminTransactionActionResponse(BaseModel):
    """Result of a manual VietQR reconciliation or Stripe/VietQR refund."""

    model_config = ConfigDict(populate_by_name=True)

    transaction: AdminTransactionItem
    credits_delta: float = Field(alias="creditsDelta")
    wallet_total_credits: float = Field(alias="walletTotalCredits")
