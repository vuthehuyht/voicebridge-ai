"""PDF Receipt and Business VAT Invoice Generator (TASK-WAL-07).

Renders clean, deterministic PDF receipts using fpdf2 without native C/OS
library dependencies so it works identically on Windows, macOS, and Linux Docker.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from fpdf import FPDF


def _ascii_safe(value: str | None) -> str:
    """Transliterate Unicode text (e.g., Vietnamese diacritics) for built-in PDF Helvetica."""
    if not value:
        return "-"
    # Handle Vietnamese 'đ'/'Đ' explicitly because NFKD does not decompose them.
    replaced = value.replace("đ", "d").replace("Đ", "D")
    normalized = unicodedata.normalize("NFKD", replaced)
    return normalized.encode("ascii", "ignore").decode("ascii").strip() or "-"


@dataclass(frozen=True, slots=True)
class ReceiptContext:
    """Structured data rendered onto a payment receipt or VAT invoice PDF."""

    transaction_id: str
    transaction_type: str
    provider: str
    status: str
    created_at: datetime
    completed_at: datetime | None
    amount_usd: Decimal
    credits_granted: Decimal
    bonus_credits: Decimal
    bucket: str | None
    item_description: str
    customer_name: str
    customer_email: str
    include_vat_info: bool = False
    company_name: str | None = None
    tax_code: str | None = None
    company_address: str | None = None


class ReceiptService:
    """Generates downloadable PDF receipts / VAT invoices for host payment transactions."""

    def render_pdf(self, ctx: ReceiptContext) -> bytes:
        """Render the receipt context into raw PDF bytes."""
        pdf = FPDF(orientation="P", unit="mm", format="A4")
        pdf.set_auto_page_break(auto=True, margin=15)
        pdf.add_page()

        title = "VAT INVOICE / PAYMENT RECEIPT" if ctx.include_vat_info else "PAYMENT RECEIPT"
        pdf.set_font("Helvetica", style="B", size=18)
        pdf.cell(0, 10, "VoiceBridge Realtime Translation", new_x="LMARGIN", new_y="NEXT")

        pdf.set_font("Helvetica", style="B", size=12)
        pdf.set_text_color(79, 70, 229)
        pdf.cell(0, 8, title, new_x="LMARGIN", new_y="NEXT")
        pdf.set_text_color(30, 41, 59)
        pdf.ln(3)

        # Transaction metadata section
        pdf.set_font("Helvetica", style="B", size=10)
        pdf.cell(0, 6, "Transaction Details", new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", size=10)

        issued_at = (ctx.completed_at or ctx.created_at).strftime("%Y-%m-%d %H:%M UTC")
        rows = [
            ("Transaction ID", ctx.transaction_id),
            ("Issued At", issued_at),
            ("Type", ctx.transaction_type),
            ("Provider", ctx.provider),
            ("Status", ctx.status),
            ("Credit Bucket", ctx.bucket or "TOPUP"),
        ]
        for label, val in rows:
            pdf.cell(48, 6, f"{label}:", border=0)
            pdf.cell(0, 6, _ascii_safe(val), new_x="LMARGIN", new_y="NEXT")

        pdf.ln(4)

        # Customer / VAT Billing info section
        pdf.set_font("Helvetica", style="B", size=10)
        pdf.cell(0, 6, "Billed To", new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", size=10)
        pdf.cell(48, 6, "Account Holder:", border=0)
        pdf.cell(0, 6, _ascii_safe(ctx.customer_name), new_x="LMARGIN", new_y="NEXT")
        pdf.cell(48, 6, "Email:", border=0)
        pdf.cell(0, 6, _ascii_safe(ctx.customer_email), new_x="LMARGIN", new_y="NEXT")

        if ctx.include_vat_info:
            pdf.cell(48, 6, "Company Name:", border=0)
            pdf.cell(0, 6, _ascii_safe(ctx.company_name), new_x="LMARGIN", new_y="NEXT")
            pdf.cell(48, 6, "Tax Code (MST):", border=0)
            pdf.cell(0, 6, _ascii_safe(ctx.tax_code), new_x="LMARGIN", new_y="NEXT")
            pdf.cell(48, 6, "Company Address:", border=0)
            pdf.multi_cell(0, 6, _ascii_safe(ctx.company_address))

        pdf.ln(5)

        # Line items summary table
        pdf.set_fill_color(241, 245, 249)
        pdf.set_font("Helvetica", style="B", size=10)
        pdf.cell(90, 8, "Description", border=1, fill=True)
        pdf.cell(35, 8, "Base Credits", border=1, align="R", fill=True)
        pdf.cell(30, 8, "Bonus Cr", border=1, align="R", fill=True)
        pdf.cell(
            35, 8, "Amount (USD)", border=1, align="R", fill=True, new_x="LMARGIN", new_y="NEXT"
        )

        base_credits = max(ctx.credits_granted - ctx.bonus_credits, Decimal("0.00"))
        pdf.set_font("Helvetica", size=10)
        pdf.cell(90, 8, _ascii_safe(ctx.item_description)[:48], border=1)
        pdf.cell(35, 8, f"{base_credits:.2f} Cr", border=1, align="R")
        pdf.cell(30, 8, f"{ctx.bonus_credits:.2f} Cr", border=1, align="R")
        pdf.cell(
            35,
            8,
            f"${ctx.amount_usd:.2f}",
            border=1,
            align="R",
            new_x="LMARGIN",
            new_y="NEXT",
        )

        pdf.ln(4)
        pdf.set_font("Helvetica", style="B", size=11)
        pdf.cell(155, 8, "Total Credits Credited:", align="R")
        pdf.cell(35, 8, f"{ctx.credits_granted:.2f} Cr", align="R", new_x="LMARGIN", new_y="NEXT")
        pdf.cell(155, 8, "Total Paid:", align="R")
        pdf.cell(35, 8, f"${ctx.amount_usd:.2f} USD", align="R", new_x="LMARGIN", new_y="NEXT")

        pdf.ln(8)
        pdf.set_font("Helvetica", style="I", size=8)
        pdf.set_text_color(100, 116, 139)
        pdf.multi_cell(
            0,
            5,
            "This receipt was automatically generated by VoiceBridge Realtime Translation. "
            "1 USD = 100 Credits. Top-up credits never expire.",
        )

        output = pdf.output()
        return bytes(output)
