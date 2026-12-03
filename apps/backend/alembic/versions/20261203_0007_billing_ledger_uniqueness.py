"""Make a room's billing rows unique: one ROOM_USAGE summary, one row per interval_index.

REST END_ROOM and the WS release() could both insert a room's ROOM_USAGE credit_ledger row,
and concurrent flushes of one room could both take max(interval_index) + 1. Existing
duplicates are repaired first: duplicated ROOM_USAGE rows are rebuilt from usage_ledger and
folded into one, and interval indexes are renumbered.

Revision ID: 0007_billing_ledger_uniqueness
Revises: 0006_wallet_version
Create Date: 2026-12-03 16:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0007_billing_ledger_uniqueness"
down_revision: str | None = "0006_wallet_version"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ROOM_USAGE_WHERE = sa.text("event_type = 'ROOM_USAGE'")


def upgrade() -> None:
    # Old tasks keep flushing while this runs during a rolling deploy; block their writes so no
    # new duplicate lands between the repair and the unique index.
    op.execute("LOCK TABLE usage_ledger, credit_ledger IN SHARE ROW EXCLUSIVE MODE")

    # A room with duplicate ROOM_USAGE rows made every later summary write fail
    # (MultipleResultsFound), so none of its rows holds the full sum: rebuild them from
    # usage_ledger, exactly as write_room_usage_credit_ledger computes it, before folding.
    # bucket_breakdown matches ledger_bucket_breakdown: signed 2dp text, "0.00" for zero.
    op.execute(
        """
        UPDATE credit_ledger AS c
        SET credits_delta = -GREATEST(t.total, 0),
            bucket_breakdown = jsonb_build_object(
                'promo', CASE WHEN GREATEST(COALESCE(t.promo, 0), 0) = 0 THEN '0.00'
                    ELSE (-GREATEST(COALESCE(t.promo, 0), 0))::numeric(12, 2)::text END,
                'plan', CASE WHEN GREATEST(COALESCE(t.plan, 0), 0) = 0 THEN '0.00'
                    ELSE (-GREATEST(COALESCE(t.plan, 0), 0))::numeric(12, 2)::text END,
                'topup', CASE WHEN GREATEST(COALESCE(t.topup, 0), 0) = 0 THEN '0.00'
                    ELSE (-GREATEST(COALESCE(t.topup, 0), 0))::numeric(12, 2)::text END
            )
        FROM (
            SELECT room_id,
                   SUM(credits_deducted) AS total,
                   SUM((deducted_breakdown ->> 'promo')::numeric) AS promo,
                   SUM((deducted_breakdown ->> 'plan')::numeric) AS plan,
                   SUM((deducted_breakdown ->> 'topup')::numeric) AS topup
            FROM usage_ledger
            GROUP BY room_id
        ) AS t
        WHERE c.event_type = 'ROOM_USAGE'
          AND c.reference_id = t.room_id
          AND (c.host_id, c.reference_id) IN (
              SELECT host_id, reference_id FROM credit_ledger
              WHERE event_type = 'ROOM_USAGE' AND reference_id IS NOT NULL
              GROUP BY host_id, reference_id
              HAVING COUNT(*) > 1
          )
        """
    )
    # credit_ledger is an append-only audit trail, so report what the fold removes.
    op.execute(
        """
        DO $$
        DECLARE folded integer;
        BEGIN
            DELETE FROM credit_ledger
            WHERE id IN (
                SELECT id FROM (
                    SELECT id, row_number() OVER (
                        PARTITION BY host_id, reference_id
                        ORDER BY created_at DESC, id
                    ) AS rn
                    FROM credit_ledger
                    WHERE event_type = 'ROOM_USAGE' AND reference_id IS NOT NULL
                ) ranked
                WHERE ranked.rn > 1
            );
            GET DIAGNOSTICS folded = ROW_COUNT;
            RAISE NOTICE '0007: removed % duplicate ROOM_USAGE credit_ledger rows', folded;
        END $$
        """
    )
    # Renumber each room's intervals 1..n in their existing order; duplicates get the next slot.
    op.execute(
        """
        UPDATE usage_ledger AS u
        SET interval_index = ranked.rn
        FROM (
            SELECT id, row_number() OVER (
                PARTITION BY room_id ORDER BY interval_index, start_time, id
            ) AS rn
            FROM usage_ledger
        ) ranked
        WHERE u.id = ranked.id AND u.interval_index <> ranked.rn
        """
    )
    op.create_index(
        "uq_credit_ledger_room_usage",
        "credit_ledger",
        ["host_id", "event_type", "reference_id"],
        unique=True,
        postgresql_where=ROOM_USAGE_WHERE,
    )
    op.create_unique_constraint(
        "uq_usage_ledger_room_interval", "usage_ledger", ["room_id", "interval_index"]
    )


def downgrade() -> None:
    op.drop_constraint("uq_usage_ledger_room_interval", "usage_ledger", type_="unique")
    op.drop_index("uq_credit_ledger_room_usage", table_name="credit_ledger")
