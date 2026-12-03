"""Add wallets.version so live Redis wallet deltas can detect seeds that already include them.

Revision ID: 0006_wallet_version
Revises: 0005_credit_plans_and_ledger
Create Date: 2026-12-03 09:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0006_wallet_version"
down_revision: str | None = "0005_credit_plans_and_ledger"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "wallets",
        sa.Column("version", sa.BigInteger(), server_default="0", nullable=False),
    )


def downgrade() -> None:
    op.drop_column("wallets", "version")
