"""PDF Receipt and Business VAT Invoice Generator (TASK-WAL-07).

Renders deterministic, brand-consistent PDF receipts with fpdf2 (pure Python, no native
libraries). The bundled Be Vietnam Pro TTF fonts (SIL OFL 1.1, app/assets/fonts) give full
Unicode/Vietnamese diacritics support for customer names, company names, and addresses,
which the built-in PDF core fonts cannot render.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from fpdf import FPDF

from app.utils.billing_display import (
    BRAND_NAME,
    BRAND_TAGLINE,
    BUCKET_LABELS,
    PROVIDER_LABELS,
    STATUS_LABELS,
    TRANSACTION_TYPE_LABELS,
    format_credits,
    format_datetime_vn,
    format_usd,
    label,
)

FONT_DIR = Path(__file__).resolve().parent.parent / "assets" / "fonts"
FONT_FAMILY = "BeVietnamPro"
FONT_FAMILY_SEMIBOLD = "BeVietnamProSemiBold"

# Palette mirrors the web (Tailwind slate + indigo-600 primary, emerald success).
RGB = tuple[int, int, int]
INDIGO_600: RGB = (79, 70, 229)
INDIGO_50: RGB = (238, 242, 255)
INDIGO_100: RGB = (224, 231, 255)
SLATE_900: RGB = (15, 23, 42)
SLATE_600: RGB = (71, 85, 105)
SLATE_500: RGB = (100, 116, 139)
SLATE_200: RGB = (226, 232, 240)
SLATE_50: RGB = (248, 250, 252)
EMERALD_50: RGB = (236, 253, 245)
EMERALD_700: RGB = (4, 120, 87)
WHITE: RGB = (255, 255, 255)

PAGE_MARGIN = 18.0
CONTENT_WIDTH = 210.0 - 2 * PAGE_MARGIN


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
    item_note: str | None = None


def _text(value: str | None) -> str:
    """Normalize optional values; real Unicode is kept because the fonts support it."""
    cleaned = (value or "").strip()
    return cleaned or "-"


class _ReceiptPdf(FPDF):
    """FPDF with brand fonts registered and small drawing helpers."""

    def __init__(self) -> None:
        super().__init__(orientation="P", unit="mm", format="A4")
        self.add_font(FONT_FAMILY, "", FONT_DIR / "BeVietnamPro-Regular.ttf")
        self.add_font(FONT_FAMILY, "B", FONT_DIR / "BeVietnamPro-Bold.ttf")
        self.add_font(FONT_FAMILY_SEMIBOLD, "", FONT_DIR / "BeVietnamPro-SemiBold.ttf")
        self.set_margins(PAGE_MARGIN, PAGE_MARGIN, PAGE_MARGIN)
        self.set_auto_page_break(auto=True, margin=24)

    def font(self, size: float, *, weight: str = "regular", color: RGB = SLATE_900) -> None:
        if weight == "bold":
            self.set_font(FONT_FAMILY, "B", size)
        elif weight == "semibold":
            self.set_font(FONT_FAMILY_SEMIBOLD, "", size)
        else:
            self.set_font(FONT_FAMILY, "", size)
        self.set_text_color(*color)

    def rounded_box(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        *,
        fill: RGB | None = None,
        border: RGB | None = None,
        radius: float = 3.0,
    ) -> None:
        style = ("F" if fill else "") + ("D" if border else "")
        if not style:
            return
        if fill:
            self.set_fill_color(*fill)
        if border:
            self.set_draw_color(*border)
            self.set_line_width(0.3)
        self.rect(x, y, w, h, style=style, round_corners=True, corner_radius=radius)

    def footer(self) -> None:
        self.set_y(-18)
        self.set_draw_color(*SLATE_200)
        self.set_line_width(0.3)
        self.line(PAGE_MARGIN, self.get_y(), PAGE_MARGIN + CONTENT_WIDTH, self.get_y())
        self.ln(2.5)
        self.font(7.5, color=SLATE_500)
        self.cell(
            CONTENT_WIDTH / 2,
            4,
            f"Receipt generated automatically by {BRAND_NAME}.",
        )
        self.cell(
            CONTENT_WIDTH / 2,
            4,
            "1 USD = 100 Credits · Top-up credits never expire",
            align="R",
        )


class ReceiptService:
    """Generates downloadable PDF receipts / VAT invoices for host payment transactions."""

    def render_pdf(self, ctx: ReceiptContext) -> bytes:
        """Render the receipt context into raw PDF bytes."""
        pdf = _ReceiptPdf()
        pdf.set_title(f"Receipt {ctx.transaction_id}")
        pdf.set_author(BRAND_NAME)
        pdf.set_creator(BRAND_NAME)
        pdf.add_page()

        self._draw_header(pdf, ctx)
        y = self._draw_summary_card(pdf, ctx, top=40)
        y = self._draw_detail_cards(pdf, ctx, top=y + 7)
        y = self._draw_line_items(pdf, ctx, top=y + 8)
        self._draw_totals(pdf, ctx, top=y + 4)

        return bytes(pdf.output())

    # -- sections ---------------------------------------------------------------------

    @staticmethod
    def _draw_logo(pdf: _ReceiptPdf, x: float, y: float, size: float = 12.0) -> None:
        """Indigo tile with a waveform glyph, matching the web header logo."""
        pdf.rounded_box(x, y, size, size, fill=INDIGO_600, radius=3.0)
        pdf.set_fill_color(*WHITE)
        bar_width = 1.1
        heights = (2.6, 5.4, 7.6, 4.6, 2.6)
        gap = 0.9
        total = len(heights) * bar_width + (len(heights) - 1) * gap
        start_x = x + (size - total) / 2
        center_y = y + size / 2
        for index, height in enumerate(heights):
            bar_x = start_x + index * (bar_width + gap)
            pdf.rect(
                bar_x,
                center_y - height / 2,
                bar_width,
                height,
                style="F",
                round_corners=True,
                corner_radius=bar_width / 2,
            )

    def _draw_header(self, pdf: _ReceiptPdf, ctx: ReceiptContext) -> None:
        top = PAGE_MARGIN
        self._draw_logo(pdf, PAGE_MARGIN, top)

        pdf.set_xy(PAGE_MARGIN + 15, top + 0.6)
        pdf.font(13, weight="bold")
        pdf.cell(70, 6.5, BRAND_NAME)
        pdf.set_xy(PAGE_MARGIN + 15, top + 7)
        pdf.font(8, color=SLATE_500)
        pdf.cell(70, 4.5, BRAND_TAGLINE)

        right_x = PAGE_MARGIN + CONTENT_WIDTH - 90
        pdf.set_xy(right_x, top)
        pdf.font(14, weight="bold")
        pdf.cell(90, 7, "PAYMENT RECEIPT", align="R")
        pdf.set_xy(right_x, top + 7)
        pdf.font(8, color=SLATE_500)
        subtitle = (
            "Payment receipt · VAT invoice details included"
            if ctx.include_vat_info
            else "Payment receipt"
        )
        pdf.cell(90, 4.5, subtitle, align="R")

        pdf.set_draw_color(*SLATE_200)
        pdf.set_line_width(0.3)
        line_y = top + 16
        pdf.line(PAGE_MARGIN, line_y, PAGE_MARGIN + CONTENT_WIDTH, line_y)
        # Short brand accent on the left of the divider.
        pdf.set_draw_color(*INDIGO_600)
        pdf.set_line_width(0.8)
        pdf.line(PAGE_MARGIN, line_y, PAGE_MARGIN + 24, line_y)

    def _draw_summary_card(self, pdf: _ReceiptPdf, ctx: ReceiptContext, *, top: float) -> float:
        height = 27.0
        pdf.rounded_box(
            PAGE_MARGIN, top, CONTENT_WIDTH, height, fill=INDIGO_50, border=INDIGO_100, radius=4
        )
        inner_x = PAGE_MARGIN + 7

        pdf.set_xy(inner_x, top + 5)
        pdf.font(8.5, color=SLATE_600)
        pdf.cell(80, 4.5, "Total paid")
        pdf.set_xy(inner_x, top + 10.5)
        pdf.font(22, weight="bold")
        pdf.cell(80, 11, format_usd(ctx.amount_usd))

        # Status pill (top-right)
        status_text = label(STATUS_LABELS, ctx.status)
        pdf.font(8, weight="semibold", color=EMERALD_700)
        pill_w = pdf.get_string_width(status_text) + 10
        pill_x = PAGE_MARGIN + CONTENT_WIDTH - 7 - pill_w
        succeeded = ctx.status.upper() == "SUCCEEDED"
        pdf.rounded_box(
            pill_x,
            top + 5,
            pill_w,
            6.5,
            fill=EMERALD_50 if succeeded else SLATE_50,
            radius=3.25,
        )
        dot_color = EMERALD_700 if succeeded else SLATE_500
        pdf.set_fill_color(*dot_color)
        pdf.ellipse(pill_x + 3, top + 7.55, 1.4, 1.4, style="F")
        pdf.set_xy(pill_x + 5, top + 5)
        pdf.font(8, weight="semibold", color=dot_color)
        pdf.cell(pill_w - 6, 6.5, status_text)

        # Credits granted (bottom-right)
        right_w = 70.0
        right_x = PAGE_MARGIN + CONTENT_WIDTH - 7 - right_w
        pdf.set_xy(right_x, top + 13.5)
        pdf.font(8.5, color=SLATE_600)
        pdf.cell(right_w, 4.5, "Credits added to wallet", align="R")
        pdf.set_xy(right_x, top + 18)
        pdf.font(12, weight="bold", color=INDIGO_600)
        pdf.cell(right_w, 6, f"+{format_credits(ctx.credits_granted)}", align="R")
        return top + height

    def _draw_detail_cards(self, pdf: _ReceiptPdf, ctx: ReceiptContext, *, top: float) -> float:
        gap = 6.0
        card_w = (CONTENT_WIDTH - gap) / 2
        issued_at = format_datetime_vn(ctx.completed_at or ctx.created_at)

        transaction_rows: list[tuple[str, str | None]] = [
            ("Receipt number", ctx.transaction_id),
            ("Payment date", issued_at),
            ("Transaction type", label(TRANSACTION_TYPE_LABELS, ctx.transaction_type)),
            ("Payment method", label(PROVIDER_LABELS, ctx.provider)),
            ("Credit bucket", label(BUCKET_LABELS, ctx.bucket or "TOPUP")),
        ]
        customer_rows: list[tuple[str, str | None]] = [
            ("Full name", ctx.customer_name),
            ("Email", ctx.customer_email),
        ]
        if ctx.include_vat_info:
            customer_rows += [
                ("Company name", ctx.company_name),
                ("Tax ID", ctx.tax_code),
                ("Address", ctx.company_address),
            ]

        left_bottom = self._draw_card(
            pdf, PAGE_MARGIN, top, card_w, "TRANSACTION DETAILS", transaction_rows
        )
        right_title = "VAT INVOICE DETAILS" if ctx.include_vat_info else "CUSTOMER"
        right_bottom = self._draw_card(
            pdf, PAGE_MARGIN + card_w + gap, top, card_w, right_title, customer_rows
        )
        bottom = max(left_bottom, right_bottom)
        # Borders drawn last (stroke only) so both cards share the taller height.
        pdf.rounded_box(PAGE_MARGIN, top, card_w, bottom - top, border=SLATE_200, radius=3)
        pdf.rounded_box(
            PAGE_MARGIN + card_w + gap, top, card_w, bottom - top, border=SLATE_200, radius=3
        )
        return bottom

    @staticmethod
    def _draw_card(
        pdf: _ReceiptPdf,
        x: float,
        top: float,
        width: float,
        title: str,
        rows: Sequence[tuple[str, str | None]],
    ) -> float:
        padding = 5.0
        inner_w = width - 2 * padding
        pdf.set_xy(x + padding, top + padding)
        pdf.font(7.5, weight="semibold", color=SLATE_500)
        pdf.cell(inner_w, 4, title)
        y = top + padding + 6.5
        for row_label, value in rows:
            pdf.set_xy(x + padding, y)
            pdf.font(7.5, color=SLATE_500)
            pdf.cell(inner_w, 3.8, row_label)
            pdf.set_xy(x + padding, y + 4)
            pdf.font(9.5, weight="semibold")
            pdf.multi_cell(inner_w, 4.8, _text(value), align="L")
            y = pdf.get_y() + 2.2
        return y + padding - 2.2

    def _draw_line_items(self, pdf: _ReceiptPdf, ctx: ReceiptContext, *, top: float) -> float:
        cols = (84.0, 32.0, 26.0, CONTENT_WIDTH - 84.0 - 32.0 - 26.0)
        headers = ("Description", "Base credits", "Bonus", "Amount")

        pdf.rounded_box(PAGE_MARGIN, top, CONTENT_WIDTH, 8, fill=SLATE_50, radius=2)
        pdf.set_xy(PAGE_MARGIN, top)
        pdf.font(7.5, weight="semibold", color=SLATE_500)
        for index, (width, header) in enumerate(zip(cols, headers, strict=True)):
            align = "L" if index == 0 else "R"
            text = f"  {header.upper()}" if index == 0 else f"{header.upper()}  "
            pdf.cell(width, 8, text, align=align)

        base_credits = max(ctx.credits_granted - ctx.bonus_credits, Decimal("0"))
        bonus = format_credits(ctx.bonus_credits) if ctx.bonus_credits > 0 else "—"
        row_top = top + 11

        pdf.set_xy(PAGE_MARGIN + 2.5, row_top)
        pdf.font(10, weight="semibold")
        pdf.multi_cell(cols[0] - 5, 5, _text(ctx.item_description), align="L")
        if ctx.item_note:
            pdf.set_x(PAGE_MARGIN + 2.5)
            pdf.font(8, color=SLATE_500)
            pdf.multi_cell(cols[0] - 5, 4.2, ctx.item_note, align="L")
        description_bottom = pdf.get_y()

        pdf.font(10)
        x = PAGE_MARGIN + cols[0]
        for width, value in zip(
            cols[1:], (format_credits(base_credits), bonus, format_usd(ctx.amount_usd)), strict=True
        ):
            pdf.set_xy(x, row_top)
            pdf.cell(width - 2.5, 5, value, align="R")
            x += width

        bottom = max(description_bottom, row_top + 5) + 3
        pdf.set_draw_color(*SLATE_200)
        pdf.set_line_width(0.3)
        pdf.line(PAGE_MARGIN, bottom, PAGE_MARGIN + CONTENT_WIDTH, bottom)
        return bottom

    def _draw_totals(self, pdf: _ReceiptPdf, ctx: ReceiptContext, *, top: float) -> None:
        base_credits = max(ctx.credits_granted - ctx.bonus_credits, Decimal("0"))
        box_w = 84.0
        x = PAGE_MARGIN + CONTENT_WIDTH - box_w
        rows = [
            ("Base credits", format_credits(base_credits)),
            ("Bonus credits", format_credits(ctx.bonus_credits)),
            ("Total credits added", format_credits(ctx.credits_granted)),
        ]
        y = top
        for row_label, value in rows:
            pdf.set_xy(x, y)
            pdf.font(9, color=SLATE_600)
            pdf.cell(box_w / 2, 6, row_label)
            pdf.font(9, weight="semibold")
            pdf.cell(box_w / 2 - 2.5, 6, value, align="R")
            y += 6

        y += 2
        pdf.rounded_box(x, y, box_w, 11, fill=INDIGO_600, radius=2.5)
        pdf.set_xy(x + 3, y)
        pdf.font(9.5, weight="semibold", color=WHITE)
        pdf.cell(box_w / 2 - 3, 11, "Total paid")
        pdf.font(12, weight="bold", color=WHITE)
        pdf.cell(box_w / 2 - 2.5, 11, f"{format_usd(ctx.amount_usd)} USD", align="R")
