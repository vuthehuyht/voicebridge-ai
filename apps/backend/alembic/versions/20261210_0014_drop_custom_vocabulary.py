"""Drop the custom vocabulary feature: its table, rooms.vocabulary_id and plan entitlements.

The custom vocabulary feature (FR-206) was removed before it ever stored data, so the
`custom_vocabularies` table, the `rooms.vocabulary_id` column and the `maxCustomVocabs` /
`maxTermsPerVocab` plan entitlements go away in one step. Every statement is guarded
(`IF EXISTS`, JSONB key removal), so a retried upgrade is safe.

Revision ID: 0014_drop_custom_vocabulary
Revises: 0013_transcript_share_links
Create Date: 2026-12-10 10:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0014_drop_custom_vocabulary"
down_revision: str | None = "0013_transcript_share_links"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Values the plan catalog carried before the feature was removed (spec 01 plan table).
_PREVIOUS_LIMITS: dict[str, tuple[int, int]] = {
    "FREE": (0, 0),
    "PRO": (2, 50),
    "BUSINESS": (10, 256),
    "ENTERPRISE": (999, 256),
}


def upgrade() -> None:
    # Dropping the column also drops its foreign key, so the table can go next.
    op.execute("ALTER TABLE rooms DROP COLUMN IF EXISTS vocabulary_id")
    op.execute("DROP TABLE IF EXISTS custom_vocabularies")
    op.execute(
        "UPDATE plans SET entitlements = entitlements - 'maxCustomVocabs' - 'maxTermsPerVocab'"
    )


def downgrade() -> None:
    op.create_table(
        "custom_vocabularies",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("host_id", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("language_code", sa.String(length=16), nullable=False),
        sa.Column("terms", sa.JSON(), nullable=False),
        sa.Column("aws_vocab_name", sa.String(length=128), nullable=True),
        sa.Column("sync_status", sa.String(length=32), nullable=False, server_default="PENDING"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["host_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_custom_vocabularies_host_id", "custom_vocabularies", ["host_id"], unique=False
    )
    op.add_column(
        "rooms",
        sa.Column(
            "vocabulary_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("custom_vocabularies.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    restore = sa.text(
        "UPDATE plans SET entitlements = entitlements || jsonb_build_object("
        "'maxCustomVocabs', CAST(:max_vocabs AS integer), "
        "'maxTermsPerVocab', CAST(:max_terms AS integer)) WHERE code = :code"
    )
    for code, (max_vocabs, max_terms) in _PREVIOUS_LIMITS.items():
        op.execute(restore.bindparams(code=code, max_vocabs=max_vocabs, max_terms=max_terms))
