"""Add durable transcript export outbox columns and uniqueness on room_transcripts.

`room_transcripts` currently has zero rows in live environments (EP08-S2 was not yet shipped),
so dropping `ix_room_transcripts_room_id` and building `uq_room_transcripts_room_id` /
`ix_room_transcripts_export_status` directly does not require CONCURRENTLY.

Revision ID: 0010_room_transcripts_export_outbox
Revises: 0009_usage_ledger_flush_token
Create Date: 2026-12-07 10:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0010_room_transcripts_export_outbox"
down_revision: str | None = "0009_usage_ledger_flush_token"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "room_transcripts",
        sa.Column(
            "export_status",
            sa.String(length=32),
            nullable=False,
            server_default="PENDING",
        ),
    )
    op.add_column(
        "room_transcripts",
        sa.Column(
            "export_attempts",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
    )
    op.add_column(
        "room_transcripts",
        sa.Column("next_retry_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "room_transcripts",
        sa.Column("export_error", sa.String(length=255), nullable=True),
    )
    op.drop_index("ix_room_transcripts_room_id", table_name="room_transcripts")
    op.create_unique_constraint(
        "uq_room_transcripts_room_id", "room_transcripts", ["room_id"]
    )
    op.create_index(
        "ix_room_transcripts_export_status",
        "room_transcripts",
        ["export_status", "next_retry_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_room_transcripts_export_status", table_name="room_transcripts")
    op.drop_constraint("uq_room_transcripts_room_id", "room_transcripts", type_="unique")
    op.create_index("ix_room_transcripts_room_id", "room_transcripts", ["room_id"])
    op.drop_column("room_transcripts", "export_error")
    op.drop_column("room_transcripts", "next_retry_at")
    op.drop_column("room_transcripts", "export_attempts")
    op.drop_column("room_transcripts", "export_status")
