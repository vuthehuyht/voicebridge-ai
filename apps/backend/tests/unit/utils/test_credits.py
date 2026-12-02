"""Unit tests for credit arithmetic helpers (app.utils.credits)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from app.utils.credits import ledger_bucket_breakdown, usd_to_cents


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


@pytest.mark.parametrize(
    ("amount", "expected"),
    [(Decimal("9.99"), 999), (Decimal("0"), 0), (Decimal("1499.00"), 149900)],
)
def test_usd_to_cents(amount: Decimal, expected: int) -> None:
    assert usd_to_cents(amount) == expected
