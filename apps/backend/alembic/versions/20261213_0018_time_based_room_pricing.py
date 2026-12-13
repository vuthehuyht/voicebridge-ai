"""Add base_credits_per_min and extra_lang_credits_per_min to pricing_configs.

Revision ID: 0018_time_based_room_pricing
Revises: 0017_promo_grant_expired_credits
Create Date: 2026-12-13 10:22:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0018_time_based_room_pricing"
down_revision: str | None = "0017_promo_grant_expired_credits"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "pricing_configs",
        sa.Column(
            "base_credits_per_min",
            sa.Numeric(10, 4),
            nullable=False,
            server_default="5.0000",
        ),
    )
    op.add_column(
        "pricing_configs",
        sa.Column(
            "extra_lang_credits_per_min",
            sa.Numeric(10, 4),
            nullable=False,
            server_default="2.0000",
        ),
    )
    op.create_check_constraint(
        "ck_pricing_configs_positive_base_credits_per_min",
        "pricing_configs",
        "base_credits_per_min > 0",
    )
    op.create_check_constraint(
        "ck_pricing_configs_non_negative_extra_lang_credits_per_min",
        "pricing_configs",
        "extra_lang_credits_per_min >= 0",
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_pricing_configs_non_negative_extra_lang_credits_per_min",
        "pricing_configs",
        type_="check",
    )
    op.drop_constraint(
        "ck_pricing_configs_positive_base_credits_per_min",
        "pricing_configs",
        type_="check",
    )
    op.drop_column("pricing_configs", "extra_lang_credits_per_min")
    op.drop_column("pricing_configs", "base_credits_per_min")
