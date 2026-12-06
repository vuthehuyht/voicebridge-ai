"""Snapshot plan exportFormats onto room_transcripts and index expires_at.

Revision ID: 0011_room_transcripts_export_formats
Revises: 0010_room_transcripts_export_outbox
Create Date: 2026-12-07 11:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0011_room_transcripts_export_formats"
down_revision: str | None = "0010_room_transcripts_export_outbox"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "room_transcripts",
        sa.Column(
            "export_formats",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
    )
    op.create_index(
        "ix_room_transcripts_expires_at",
        "room_transcripts",
        ["expires_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_room_transcripts_expires_at", table_name="room_transcripts")
    op.drop_column("room_transcripts", "export_formats")
