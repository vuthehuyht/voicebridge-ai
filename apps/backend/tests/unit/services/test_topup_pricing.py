"""Unit tests for top-up bonus pricing rules (app.services.topup_pricing)."""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace
from typing import Any

import pytest

from app.services.topup_pricing import active_topup_bonus_pct, compute_topup_bonus


def _subscription(status: str, bonus_pct: int | None) -> Any:
    plan = SimpleNamespace(topup_bonus_pct=bonus_pct) if bonus_pct is not None else None
    return SimpleNamespace(status=status, plan=plan)


@pytest.mark.parametrize("status", ["ACTIVE", "PAST_DUE"])
def test_active_topup_bonus_pct_uses_plan_bonus_while_subscription_is_billable(
    status: str,
) -> None:
    assert active_topup_bonus_pct(_subscription(status, 15)) == 15


@pytest.mark.parametrize(
    "subscription",
    [None, _subscription("CANCELLED", 15), _subscription("ACTIVE", None)],
)
def test_active_topup_bonus_pct_is_zero_without_billable_plan(subscription: Any) -> None:
    assert active_topup_bonus_pct(subscription) == 0


def test_compute_topup_bonus_rounds_half_up_to_two_decimals() -> None:
    bonus, total = compute_topup_bonus(Decimal("333.33"), 15)

    assert bonus == Decimal("50.00")
    assert total == Decimal("383.33")


def test_compute_topup_bonus_without_bonus_returns_base() -> None:
    assert compute_topup_bonus(Decimal("1000.00"), 0) == (Decimal("0.00"), Decimal("1000.00"))
