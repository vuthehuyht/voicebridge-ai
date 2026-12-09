"""Add peak_listeners and language_listener_seconds to usage_ledger for session analytics.

Revision ID: 0015_usage_ledger_analytics
Revises: 0014_drop_custom_vocabulary
Create Date: 2026-12-11 10:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0015_usage_ledger_analytics"
down_revision: str | None = "0014_drop_custom_vocabulary"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "usage_ledger",
        sa.Column("peak_listeners", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "usage_ledger",
        sa.Column(
            "language_listener_seconds",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )


def downgrade() -> None:
    op.drop_column("usage_ledger", "language_listener_seconds")
    op.drop_column("usage_ledger", "peak_listeners")
