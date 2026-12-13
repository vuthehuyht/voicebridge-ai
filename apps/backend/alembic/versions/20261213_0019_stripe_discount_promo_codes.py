"""Add STRIPE_DISCOUNT fields to promo_codes.

Revision ID: 0019_stripe_discount_promo_codes
Revises: 0018_time_based_room_pricing
Create Date: 2026-12-13 11:25:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0019_stripe_discount_promo_codes"
down_revision: str | None = "0018_time_based_room_pricing"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "promo_codes",
        sa.Column(
            "promo_type",
            sa.String(24),
            nullable=False,
            server_default="CREDIT_GRANT",
        ),
    )
    op.add_column("promo_codes", sa.Column("discount_type", sa.String(16), nullable=True))
    op.add_column("promo_codes", sa.Column("discount_value", sa.Numeric(12, 2), nullable=True))
    op.add_column("promo_codes", sa.Column("applies_to", sa.String(16), nullable=True))
    op.add_column("promo_codes", sa.Column("min_amount_usd", sa.Numeric(12, 2), nullable=True))
    op.add_column("promo_codes", sa.Column("duration", sa.String(16), nullable=True))
    op.add_column("promo_codes", sa.Column("duration_in_months", sa.Integer(), nullable=True))
    op.add_column("promo_codes", sa.Column("stripe_coupon_id", sa.String(128), nullable=True))
    op.add_column(
        "promo_codes", sa.Column("stripe_promotion_code_id", sa.String(128), nullable=True)
    )
    op.create_index(
        "ix_promo_codes_stripe_promotion_code_id",
        "promo_codes",
        ["stripe_promotion_code_id"],
        unique=True,
    )
    op.create_check_constraint(
        "ck_promo_codes_type_fields",
        "promo_codes",
        "(promo_type = 'CREDIT_GRANT' AND credit_amount > 0) "
        "OR (promo_type = 'STRIPE_DISCOUNT' "
        "AND discount_type IN ('PERCENT', 'AMOUNT_USD') "
        "AND discount_value IS NOT NULL AND discount_value > 0 "
        "AND applies_to IN ('SUBSCRIPTION', 'TOPUP', 'BOTH'))",
    )


def downgrade() -> None:
    # Without promo_type a STRIPE_DISCOUNT row would read as an active CREDIT_GRANT code with
    # credit_amount 0; keep the rows for their redemption history but make them unusable.
    op.execute("UPDATE promo_codes SET is_active = FALSE WHERE promo_type = 'STRIPE_DISCOUNT'")
    op.drop_constraint("ck_promo_codes_type_fields", "promo_codes", type_="check")
    op.drop_index("ix_promo_codes_stripe_promotion_code_id", table_name="promo_codes")
    op.drop_column("promo_codes", "stripe_promotion_code_id")
    op.drop_column("promo_codes", "stripe_coupon_id")
    op.drop_column("promo_codes", "duration_in_months")
    op.drop_column("promo_codes", "duration")
    op.drop_column("promo_codes", "min_amount_usd")
    op.drop_column("promo_codes", "applies_to")
    op.drop_column("promo_codes", "discount_value")
    op.drop_column("promo_codes", "discount_type")
    op.drop_column("promo_codes", "promo_type")
