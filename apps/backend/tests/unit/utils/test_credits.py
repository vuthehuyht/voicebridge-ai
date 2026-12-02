"""Unit tests for credit arithmetic helpers (app.utils.credits)."""

from __future__ import annotations

from decimal import Decimal

from app.utils.credits import ledger_bucket_breakdown


def test_ledger_bucket_breakdown_defaults_untouched_buckets_to_zero() -> None:
    assert ledger_bucket_breakdown(topup=Decimal("150.5")) == {
        "promo": "0.00",
        "plan": "0.00",
        "topup": "150.50",
    }


def test_ledger_bucket_breakdown_renders_signed_deltas() -> None:
    assert ledger_bucket_breakdown(promo=Decimal("-20"), plan=Decimal("-1.234")) == {
        "promo": "-20.00",
        "plan": "-1.23",
        "topup": "0.00",
    }


def test_ledger_bucket_breakdown_never_renders_negative_zero() -> None:
    assert ledger_bucket_breakdown(plan=Decimal("-0.00"))["plan"] == "0.00"
