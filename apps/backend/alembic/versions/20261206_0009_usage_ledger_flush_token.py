"""Add usage_ledger.flush_token and journal_seqs so journaled usage is billed exactly once.

Each billing flush claims the room's Redis usage journal under a random token and writes it
on the usage_ledger row. A flush retried after a crash, or run by two tasks at once, then hits
the unique constraint instead of deducting the same usage twice. Existing rows keep NULL.

The unique index is built CONCURRENTLY: old tasks keep flushing into usage_ledger during the
rolling deploy, and a plain build would block their writes for the whole build.

`journal_seqs` records, per billing session, the highest journal batch seq the row flushed.
A session whose journal Redis lost reads it to tell batches already billed from lost ones.

Revision ID: 0009_usage_ledger_flush_token
Revises: 0008_wallet_promo_grants
Create Date: 2026-12-06 10:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0009_usage_ledger_flush_token"
down_revision: str | None = "0008_wallet_promo_grants"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CONSTRAINT = "uq_usage_ledger_flush_token"


def upgrade() -> None:
    # Adding a nullable column without a default only touches the catalog.
    op.add_column("usage_ledger", sa.Column("flush_token", sa.String(length=64), nullable=True))
    op.add_column(
        "usage_ledger",
        sa.Column("journal_seqs", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    with op.get_context().autocommit_block():
        op.execute(
            f"CREATE UNIQUE INDEX CONCURRENTLY IF NOT EXISTS {CONSTRAINT} "
            "ON usage_ledger (flush_token)"
        )
    op.execute(
        f"ALTER TABLE usage_ledger ADD CONSTRAINT {CONSTRAINT} UNIQUE USING INDEX {CONSTRAINT}"
    )


def downgrade() -> None:
    op.drop_constraint(CONSTRAINT, "usage_ledger", type_="unique")
    op.drop_column("usage_ledger", "journal_seqs")
    op.drop_column("usage_ledger", "flush_token")
