"""Set AI summary default status to NONE, add summary_started_at, and add single-charge index.

Revision ID: 0012_ai_summary
Revises: 0011_transcript_export_formats
Create Date: 2026-12-08 10:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0012_ai_summary"
down_revision: str | None = "0011_transcript_export_formats"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column("room_transcripts", "summary_status", server_default="NONE")
    op.execute(
        "UPDATE room_transcripts SET summary_status = 'NONE' WHERE summary_status = 'PENDING'"
    )
    op.add_column(
        "room_transcripts",
        sa.Column("summary_started_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "uq_credit_ledger_ai_summary",
        "credit_ledger",
        ["host_id", "event_type", "reference_id"],
        unique=True,
        postgresql_where=sa.text("event_type = 'AI_SUMMARY'"),
    )


def downgrade() -> None:
    op.drop_index("uq_credit_ledger_ai_summary", table_name="credit_ledger")
    op.drop_column("room_transcripts", "summary_started_at")
    op.alter_column("room_transcripts", "summary_status", server_default="PENDING")
