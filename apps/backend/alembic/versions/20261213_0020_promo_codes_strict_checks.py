"""Tighten promo_codes checks: percent cap, coupon duration, server default credits.

Revision ID: 0020_promo_codes_strict_checks
Revises: 0019_stripe_discount_promo_codes
Create Date: 2026-12-13 16:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0020_promo_codes_strict_checks"
down_revision: str | None = "0019_stripe_discount_promo_codes"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CONSTRAINT = "ck_promo_codes_type_fields"

# 0019 let a STRIPE_DISCOUNT row through with a NULL discount_type/applies_to (a CHECK passes
# when it evaluates to NULL), a percent over 100, or a duration whose month count does not
# match. Every column is now NULL-guarded so a row Stripe cannot provision is rejected.
STRICT_CHECK = (
    "(promo_type = 'CREDIT_GRANT' AND credit_amount > 0) "
    "OR (promo_type = 'STRIPE_DISCOUNT' "
    "AND discount_type IS NOT NULL AND discount_type IN ('PERCENT', 'AMOUNT_USD') "
    "AND discount_value IS NOT NULL AND discount_value > 0 "
    "AND (discount_type <> 'PERCENT' OR discount_value <= 100) "
    "AND applies_to IS NOT NULL AND applies_to IN ('SUBSCRIPTION', 'TOPUP', 'BOTH') "
    "AND duration IS NOT NULL AND ((duration = 'once' AND duration_in_months IS NULL) "
    "OR (duration = 'repeating' AND applies_to = 'SUBSCRIPTION' "
    "AND duration_in_months IS NOT NULL AND duration_in_months BETWEEN 1 AND 12)))"
)

PREVIOUS_CHECK = (
    "(promo_type = 'CREDIT_GRANT' AND credit_amount > 0) "
    "OR (promo_type = 'STRIPE_DISCOUNT' "
    "AND discount_type IN ('PERCENT', 'AMOUNT_USD') "
    "AND discount_value IS NOT NULL AND discount_value > 0 "
    "AND applies_to IN ('SUBSCRIPTION', 'TOPUP', 'BOTH'))"
)


def upgrade() -> None:
    op.drop_constraint(CONSTRAINT, "promo_codes", type_="check")
    op.create_check_constraint(CONSTRAINT, "promo_codes", STRICT_CHECK)
    op.alter_column(
        "promo_codes",
        "credit_amount",
        existing_type=sa.Numeric(12, 4),
        existing_nullable=False,
        server_default="0.0000",
    )


def downgrade() -> None:
    op.alter_column(
        "promo_codes",
        "credit_amount",
        existing_type=sa.Numeric(12, 4),
        existing_nullable=False,
        server_default=None,
    )
    op.drop_constraint(CONSTRAINT, "promo_codes", type_="check")
    op.create_check_constraint(CONSTRAINT, "promo_codes", PREVIOUS_CHECK)
