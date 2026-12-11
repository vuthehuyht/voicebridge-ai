"""Add expired_credits column to wallet_promo_grants (ADM-05 / FR-608).

Revision ID: 0017_promo_grant_expired_credits
Revises: 0016_admin_portal
Create Date: 2026-12-12 12:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0017_promo_grant_expired_credits"
down_revision: str | None = "0016_admin_portal"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "wallet_promo_grants",
        sa.Column(
            "expired_credits",
            sa.Numeric(12, 2),
            nullable=False,
            server_default="0.00",
        ),
    )
    op.create_check_constraint(
        "ck_wallet_promo_grants_non_negative_expired",
        "wallet_promo_grants",
        "expired_credits >= 0",
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_wallet_promo_grants_non_negative_expired",
        "wallet_promo_grants",
        type_="check",
    )
    op.drop_column("wallet_promo_grants", "expired_credits")
