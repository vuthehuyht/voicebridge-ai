"""Unit tests for PDF Receipt & Business VAT Invoice generation (TASK-WAL-07)."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

from app.services.receipt_service import ReceiptContext, ReceiptService


def test_render_standard_receipt_pdf() -> None:
    svc = ReceiptService()
    ctx = ReceiptContext(
        transaction_id="topup_chk_123456",
        transaction_type="TOP_UP",
        provider="STRIPE",
        status="SUCCEEDED",
        created_at=datetime(2026, 11, 20, 10, 0, tzinfo=UTC),
        completed_at=datetime(2026, 11, 20, 10, 1, tzinfo=UTC),
        amount_usd=Decimal("10.00"),
        credits_granted=Decimal("1050.00"),
        bonus_credits=Decimal("50.00"),
        bucket="TOPUP",
        item_description="Credit Pack: Starter Pack (PACK_S)",
        customer_name="Nguyễn Văn Đạt",
        customer_email="dat@example.com",
        include_vat_info=False,
    )
    pdf_bytes = svc.render_pdf(ctx)
    assert pdf_bytes.startswith(b"%PDF-")
    assert len(pdf_bytes) > 500


def test_render_business_vat_invoice_pdf() -> None:
    svc = ReceiptService()
    ctx = ReceiptContext(
        transaction_id="sub_chk_999999",
        transaction_type="SUBSCRIPTION",
        provider="STRIPE",
        status="SUCCEEDED",
        created_at=datetime(2026, 11, 20, 10, 0, tzinfo=UTC),
        completed_at=datetime(2026, 11, 20, 10, 1, tzinfo=UTC),
        amount_usd=Decimal("59.00"),
        credits_granted=Decimal("6000.00"),
        bonus_credits=Decimal("0.00"),
        bucket="PLAN",
        item_description="Subscription Plan: Business (BUSINESS)",
        customer_name="Trần Minh Đức",
        customer_email="duc@company.vn",
        include_vat_info=True,
        company_name="Công ty TNHH Giải pháp Ngôn ngữ Việt",
        tax_code="0312345678",
        company_address="123 Lê Lợi, Quận 1, TP. Hồ Chí Minh",
    )
    pdf_bytes = svc.render_pdf(ctx)
    assert pdf_bytes.startswith(b"%PDF-")
    assert len(pdf_bytes) > 600
