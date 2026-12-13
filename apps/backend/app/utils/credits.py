"""Credit arithmetic constants and credit_ledger formatting helpers (1 USD = 100 Cr)."""

from __future__ import annotations

from decimal import Decimal

ZERO_CREDITS = Decimal("0.00")
TWO_DP = Decimal("0.01")
FOUR_DP = Decimal("0.0001")
HUNDRED = Decimal("100")


def _format_delta(amount: Decimal) -> str:
    # Decimal("-0.00") would otherwise render as "-0.00" in the audit trail.
    return "0.00" if amount == ZERO_CREDITS else f"{amount:.2f}"


def ledger_bucket_breakdown(
    *,
    promo: Decimal = ZERO_CREDITS,
    plan: Decimal = ZERO_CREDITS,
    topup: Decimal = ZERO_CREDITS,
) -> dict[str, str]:
    """Build the signed per-bucket delta map stored in ``credit_ledger.bucket_breakdown``."""
    return {
        "promo": _format_delta(promo),
        "plan": _format_delta(plan),
        "topup": _format_delta(topup),
    }


def usd_to_cents(amount_usd: Decimal) -> int:
    """Convert a USD Decimal amount to integer cents for Stripe."""
    return int((amount_usd * HUNDRED).quantize(Decimal("1")))
