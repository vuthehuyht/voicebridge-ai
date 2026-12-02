"""Top-up bonus rules shared by pack listing, Stripe checkout and Auto Top-up (FR-503)."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from app.models.plan import Subscription
from app.utils.credits import HUNDRED, TWO_DP

# PAST_DUE hosts keep their plan benefits during the Stripe grace period.
BONUS_ELIGIBLE_SUBSCRIPTION_STATUSES = ("ACTIVE", "PAST_DUE")


def active_topup_bonus_pct(subscription: Subscription | None) -> int:
    """Return the plan's top-up bonus percentage, or 0 without a billable subscription."""
    if (
        subscription is None
        or subscription.plan is None
        or subscription.status not in BONUS_ELIGIBLE_SUBSCRIPTION_STATUSES
    ):
        return 0
    return int(subscription.plan.topup_bonus_pct)


def compute_topup_bonus(base_credits: Decimal, bonus_pct: int) -> tuple[Decimal, Decimal]:
    """Return ``(bonus_credits, total_credits)`` rounded half-up to 2 decimals."""
    bonus = ((base_credits * Decimal(bonus_pct)) / HUNDRED).quantize(
        TWO_DP, rounding=ROUND_HALF_UP
    )
    total = (base_credits + bonus).quantize(TWO_DP, rounding=ROUND_HALF_UP)
    return bonus, total
