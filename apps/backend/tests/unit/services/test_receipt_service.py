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
        item_description="Gói credit Starter (PACK_S)",
        item_note="Credit nạp thêm không hết hạn",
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
        item_description="Gói Business (BUSINESS)",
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


def test_receipt_embeds_unicode_brand_font_for_vietnamese_text() -> None:
    """Vietnamese names must render with diacritics, which needs the embedded TTF font."""
    ctx = ReceiptContext(
        transaction_id="topup_chk_font",
        transaction_type="TOP_UP",
        provider="STRIPE",
        status="SUCCEEDED",
        created_at=datetime(2026, 11, 20, 10, 0, tzinfo=UTC),
        completed_at=None,
        amount_usd=Decimal("10.00"),
        credits_granted=Decimal("1000.00"),
        bonus_credits=Decimal("0.00"),
        bucket=None,
        item_description="Gói credit Starter (PACK_S)",
        customer_name="Vũ Thế Huy",
        customer_email="huy@example.com",
    )
    pdf_bytes = ReceiptService().render_pdf(ctx)
    assert b"BeVietnamPro" in pdf_bytes


def test_receipt_handles_long_vat_values_and_unknown_codes() -> None:
    ctx = ReceiptContext(
        transaction_id="sub_chk_long",
        transaction_type="SOMETHING_NEW",
        provider="VIETQR",
        status="REFUNDED",
        created_at=datetime(2026, 11, 20, 10, 0, tzinfo=UTC),
        completed_at=datetime(2026, 11, 20, 10, 1, tzinfo=UTC),
        amount_usd=Decimal("59.00"),
        credits_granted=Decimal("6000.00"),
        bonus_credits=Decimal("0.00"),
        bucket="PLAN",
        item_description="Gói Business (BUSINESS) " * 4,
        customer_name="Trần Minh Đức",
        customer_email="duc@company.vn",
        include_vat_info=True,
        company_name="Công ty TNHH " + "Giải pháp Ngôn ngữ Việt " * 3,
        tax_code=None,
        company_address="Tầng 12, Tòa nhà ABC, 123 Lê Lợi, Phường Bến Thành, Quận 1 " * 2,
    )
    pdf_bytes = ReceiptService().render_pdf(ctx)
    assert pdf_bytes.startswith(b"%PDF-")
