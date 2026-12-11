"""Request schemas for System Admin Payment Reconciliation & Refunds (ADM-04 / FR-607)."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class AdminReconcileTransactionRequest(BaseModel):
    """Manual VietQR bank statement reconciliation payload."""

    model_config = ConfigDict(populate_by_name=True, str_strip_whitespace=True)

    bank_ref_code: str = Field(alias="bankRefCode", min_length=2, max_length=128)
    reason: str = Field(min_length=3, max_length=1000)


class AdminRefundTransactionRequest(BaseModel):
    """Admin refund payload for Stripe or VietQR succeeded transactions."""

    model_config = ConfigDict(populate_by_name=True, str_strip_whitespace=True)

    deduct_credits: bool = Field(alias="deductCredits", default=True)
    reason: str = Field(min_length=3, max_length=1000)
