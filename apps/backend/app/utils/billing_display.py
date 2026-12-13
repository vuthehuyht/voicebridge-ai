"""Shared presentation helpers for billing documents (PDF receipts) and payment emails.

Kept in one place so the receipt PDF, the email templates and the web app render the
same labels and number formats (vi-VN credits, en-US USD, Vietnam local time).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal

from app.utils.credits import TWO_DP
from app.utils.time import ensure_utc

# Vietnam has no DST, so a fixed offset avoids depending on OS tzdata in slim images.
VIETNAM_TZ = timezone(timedelta(hours=7), name="GMT+7")

BRAND_NAME = "VoiceBridge AI"
BRAND_TAGLINE = "Real-time AI speech translation"

# Mirrors the web theme (--primary: hsl(243.4 75.4% 58.6%) = Tailwind indigo-600).
BRAND_PRIMARY_HEX = "#4F46E5"
BRAND_PRIMARY_DARK_HEX = "#4338CA"

TRANSACTION_TYPE_LABELS: dict[str, str] = {
    "TOP_UP": "Credit top-up",
    "AUTO_TOP_UP": "Auto top-up",
    "SUBSCRIPTION": "Plan subscription / upgrade",
    "PROMO_CREDIT": "Promotional credit",
}

PROVIDER_LABELS: dict[str, str] = {
    "STRIPE": "Card (Stripe)",
    "VIETQR": "VietQR bank transfer",
    "SYSTEM": "System",
    "INTERNAL": "System",
}

BUCKET_LABELS: dict[str, str] = {
    "TOPUP": "Top-up credits (never expire)",
    "PLAN": "Plan credits (billing cycle)",
    "PROMO": "Promotional credits",
}

STATUS_LABELS: dict[str, str] = {
    "SUCCEEDED": "Paid",
    "PENDING": "Pending",
    "EXPIRED": "Expired",
    "FAILED": "Failed",
    "REFUNDED": "Refunded",
    "CANCELLED": "Cancelled",
}


def label(mapping: dict[str, str], code: str | None, fallback: str = "-") -> str:
    """Translate an internal enum code to its display label, keeping unknown codes readable."""
    if not code:
        return fallback
    return mapping.get(code.upper(), code)


def format_credits(amount: Decimal | int | float | str) -> str:
    """Format Credits like the web's formatCredits(): vi-VN grouping, up to 2 decimals.

    1800 -> "1.800 Cr", 1050.5 -> "1.050,5 Cr".
    """
    value = Decimal(str(amount)).quantize(TWO_DP, rounding=ROUND_HALF_UP)
    integer_part, _, fraction = f"{abs(value):,.2f}".partition(".")
    integer_part = integer_part.replace(",", ".")
    fraction = fraction.rstrip("0")
    sign = "-" if value < 0 else ""
    number = f"{integer_part},{fraction}" if fraction else integer_part
    return f"{sign}{number} Cr"


def format_usd(amount: Decimal | int | float | str) -> str:
    """Format USD like the web's formatCurrency(..., "USD"): "$1,234.50"."""
    value = Decimal(str(amount)).quantize(TWO_DP, rounding=ROUND_HALF_UP)
    sign = "-" if value < 0 else ""
    return f"{sign}${abs(value):,.2f}"


def format_datetime_vn(moment: datetime) -> str:
    """Render a timestamp in Vietnam local time: "29/11/2026 13:13 (GMT+7)"."""
    local = ensure_utc(moment).astimezone(VIETNAM_TZ)
    return f"{local:%d/%m/%Y %H:%M} (GMT+7)"


def format_date_vn(moment: datetime) -> str:
    """Render a calendar date in Vietnam local time: "29/11/2026"."""
    return f"{ensure_utc(moment).astimezone(VIETNAM_TZ):%d/%m/%Y}"
