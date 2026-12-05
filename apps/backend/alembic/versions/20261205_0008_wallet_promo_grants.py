"""Track per-grant promotional credit expirations independently (FEFO).

Revision ID: 0008_wallet_promo_grants
Revises: 0007_billing_ledger_uniqueness
Create Date: 2026-12-05 15:35:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0008_wallet_promo_grants"
down_revision: str | None = "0007_billing_ledger_uniqueness"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "wallet_promo_grants",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "host_id",
            sa.String(length=64),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("initial_credits", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("remaining_credits", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source_reference", sa.String(length=128), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint("remaining_credits >= 0", name="ck_wallet_promo_grants_non_negative"),
    )
    op.create_index("ix_wallet_promo_grants_host_id", "wallet_promo_grants", ["host_id"])
    op.create_index("ix_wallet_promo_grants_expires_at", "wallet_promo_grants", ["expires_at"])
    op.create_index(
        "ix_wallet_promo_grants_host_expires",
        "wallet_promo_grants",
        ["host_id", "expires_at"],
    )

    # Backfill active promo balances so existing promos retain their original expiration date.
    op.execute(
        """
        INSERT INTO wallet_promo_grants (
            id, host_id, initial_credits, remaining_credits,
            expires_at, source_reference, created_at
        )
        SELECT
            gen_random_uuid(),
            host_id,
            promo_credits,
            promo_credits,
            promo_expires_at,
            'legacy_migration',
            NOW()
        FROM wallets
        WHERE promo_credits > 0 AND promo_expires_at IS NOT NULL
        """
    )


def downgrade() -> None:
    op.drop_index("ix_wallet_promo_grants_host_expires", table_name="wallet_promo_grants")
    op.drop_index("ix_wallet_promo_grants_expires_at", table_name="wallet_promo_grants")
    op.drop_index("ix_wallet_promo_grants_host_id", table_name="wallet_promo_grants")
    op.drop_table("wallet_promo_grants")
