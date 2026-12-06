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

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0009_usage_ledger_flush_token"
down_revision: str | None = "0008_wallet_promo_grants"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CONSTRAINT = "uq_usage_ledger_flush_token"


def upgrade() -> None:
    # Every step must survive a re-run. The autocommit block below commits all earlier
    # migrations of the same `alembic upgrade` together with these two columns, and the index
    # is committed as soon as it is built. When a later migration then fails, the rollback keeps
    # all of that while alembic_version still reads 0008, so the retry starts here again
    # (this happened on the first dev deploy of 0010).
    # Adding a nullable column without a default only touches the catalog.
    op.execute("ALTER TABLE usage_ledger ADD COLUMN IF NOT EXISTS flush_token VARCHAR(64)")
    op.execute("ALTER TABLE usage_ledger ADD COLUMN IF NOT EXISTS journal_seqs JSONB")
    with op.get_context().autocommit_block():
        # A CONCURRENTLY build that was interrupted leaves an INVALID index behind, which
        # IF NOT EXISTS would keep and ADD CONSTRAINT ... USING INDEX would then reject.
        op.execute(
            "DO $$ BEGIN "
            "IF EXISTS (SELECT 1 FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid "
            "WHERE c.relname = 'uq_usage_ledger_flush_token' AND NOT i.indisvalid) THEN "
            "DROP INDEX uq_usage_ledger_flush_token; "
            "END IF; END $$"
        )
        op.execute(
            f"CREATE UNIQUE INDEX CONCURRENTLY IF NOT EXISTS {CONSTRAINT} "
            "ON usage_ledger (flush_token)"
        )
    op.execute(
        "DO $$ BEGIN "
        "IF NOT EXISTS (SELECT 1 FROM pg_constraint "
        "WHERE conname = 'uq_usage_ledger_flush_token') THEN "
        "ALTER TABLE usage_ledger ADD CONSTRAINT uq_usage_ledger_flush_token "
        "UNIQUE USING INDEX uq_usage_ledger_flush_token; "
        "END IF; END $$"
    )


def downgrade() -> None:
    op.drop_constraint(CONSTRAINT, "usage_ledger", type_="unique")
    op.drop_column("usage_ledger", "journal_seqs")
    op.drop_column("usage_ledger", "flush_token")
