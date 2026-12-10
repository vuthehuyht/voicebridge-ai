"""Create pricing_configs and append-only admin_audit_logs tables (EP09-S3).

Revision ID: 0016_admin_portal
Revises: 0015_usage_ledger_analytics
Create Date: 2026-12-12 10:00:00.000000
"""

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import Decimal

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0016_admin_portal"
down_revision: str | None = "0015_usage_ledger_analytics"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "pricing_configs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column(
            "stt_credits_per_min",
            sa.Numeric(10, 4),
            nullable=False,
            server_default="5.5000",
        ),
        sa.Column(
            "mt_credits_per_1k_chars",
            sa.Numeric(10, 4),
            nullable=False,
            server_default="3.5000",
        ),
        sa.Column(
            "tts_credits_per_1k_chars",
            sa.Numeric(10, 4),
            nullable=False,
            server_default="4.0000",
        ),
        sa.Column(
            "listener_credits_per_100_min",
            sa.Numeric(10, 4),
            nullable=False,
            server_default="0.5000",
        ),
        sa.Column(
            "ai_summary_pro_credits",
            sa.Numeric(10, 2),
            nullable=False,
            server_default="15.00",
        ),
        sa.Column(
            "ai_summary_business_credits",
            sa.Numeric(10, 2),
            nullable=False,
            server_default="25.00",
        ),
        sa.Column(
            "stt_cogs_usd_per_min",
            sa.Numeric(10, 6),
            nullable=False,
            server_default="0.024000",
        ),
        sa.Column(
            "mt_cogs_usd_per_1k_chars",
            sa.Numeric(10, 6),
            nullable=False,
            server_default="0.015000",
        ),
        sa.Column(
            "tts_cogs_usd_per_1k_chars",
            sa.Numeric(10, 6),
            nullable=False,
            server_default="0.016000",
        ),
        sa.Column(
            "fanout_cogs_usd_per_100_min",
            sa.Numeric(10, 6),
            nullable=False,
            server_default="0.002000",
        ),
        sa.Column("usd_to_vnd_rate", sa.Integer(), nullable=False, server_default="25500"),
        sa.Column("effective_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(length=64), nullable=True),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("version"),
    )
    op.create_index(
        "uq_pricing_configs_single_active",
        "pricing_configs",
        ["is_active"],
        unique=True,
        postgresql_where=sa.text("is_active = true"),
    )

    now = datetime.now(UTC)
    pricing_table = sa.table(
        "pricing_configs",
        sa.column("id", postgresql.UUID(as_uuid=True)),
        sa.column("version", sa.Integer()),
        sa.column("is_active", sa.Boolean()),
        sa.column("stt_credits_per_min", sa.Numeric(10, 4)),
        sa.column("mt_credits_per_1k_chars", sa.Numeric(10, 4)),
        sa.column("tts_credits_per_1k_chars", sa.Numeric(10, 4)),
        sa.column("listener_credits_per_100_min", sa.Numeric(10, 4)),
        sa.column("ai_summary_pro_credits", sa.Numeric(10, 2)),
        sa.column("ai_summary_business_credits", sa.Numeric(10, 2)),
        sa.column("stt_cogs_usd_per_min", sa.Numeric(10, 6)),
        sa.column("mt_cogs_usd_per_1k_chars", sa.Numeric(10, 6)),
        sa.column("tts_cogs_usd_per_1k_chars", sa.Numeric(10, 6)),
        sa.column("fanout_cogs_usd_per_100_min", sa.Numeric(10, 6)),
        sa.column("usd_to_vnd_rate", sa.Integer()),
        sa.column("effective_from", sa.DateTime(timezone=True)),
        sa.column("created_by", sa.String(length=64)),
        sa.column("reason", sa.Text()),
        sa.column("created_at", sa.DateTime(timezone=True)),
    )
    op.bulk_insert(
        pricing_table,
        [
            {
                "id": uuid.uuid4(),
                "version": 1,
                "is_active": True,
                "stt_credits_per_min": Decimal("5.5000"),
                "mt_credits_per_1k_chars": Decimal("3.5000"),
                "tts_credits_per_1k_chars": Decimal("4.0000"),
                "listener_credits_per_100_min": Decimal("0.5000"),
                "ai_summary_pro_credits": Decimal("15.00"),
                "ai_summary_business_credits": Decimal("25.00"),
                "stt_cogs_usd_per_min": Decimal("0.024000"),
                "mt_cogs_usd_per_1k_chars": Decimal("0.015000"),
                "tts_cogs_usd_per_1k_chars": Decimal("0.016000"),
                "fanout_cogs_usd_per_100_min": Decimal("0.002000"),
                "usd_to_vnd_rate": 25500,
                "effective_from": now,
                "created_by": None,
                "reason": "Initial default pricing configuration",
                "created_at": now,
            }
        ],
    )

    op.create_table(
        "admin_audit_logs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("admin_id", sa.String(length=64), nullable=False),
        sa.Column("action", sa.String(length=64), nullable=False),
        sa.Column("target_type", sa.String(length=64), nullable=False),
        sa.Column("target_id", sa.String(length=128), nullable=False),
        sa.Column("before_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("after_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("ip_address", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["admin_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_admin_audit_logs_action", "admin_audit_logs", ["action"])
    op.create_index(
        "ix_admin_audit_logs_created_at",
        "admin_audit_logs",
        [sa.desc("created_at")],
    )
    op.create_index(
        "ix_admin_audit_logs_admin_created",
        "admin_audit_logs",
        ["admin_id", sa.desc("created_at")],
    )
    op.create_index(
        "ix_admin_audit_logs_target",
        "admin_audit_logs",
        ["target_type", "target_id"],
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION prevent_admin_audit_log_mutation()
        RETURNS TRIGGER AS $$
        BEGIN
            RAISE EXCEPTION 'admin_audit_logs is append-only and cannot be modified or deleted';
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_prevent_admin_audit_log_mutation
        BEFORE UPDATE OR DELETE ON admin_audit_logs
        FOR EACH ROW
        EXECUTE FUNCTION prevent_admin_audit_log_mutation();
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_prevent_admin_audit_log_truncate
        BEFORE TRUNCATE ON admin_audit_logs
        FOR EACH STATEMENT
        EXECUTE FUNCTION prevent_admin_audit_log_mutation();
        """
    )

    op.add_column(
        "room_transcripts",
        sa.Column("summary_completed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.execute(
        """
        UPDATE room_transcripts
        SET summary_completed_at = updated_at
        WHERE summary_status = 'READY' AND summary_completed_at IS NULL
        """
    )


def downgrade() -> None:
    op.drop_column("room_transcripts", "summary_completed_at")
    op.execute("DROP TRIGGER IF EXISTS trg_prevent_admin_audit_log_truncate ON admin_audit_logs;")
    op.execute("DROP TRIGGER IF EXISTS trg_prevent_admin_audit_log_mutation ON admin_audit_logs;")
    op.execute("DROP FUNCTION IF EXISTS prevent_admin_audit_log_mutation();")
    op.drop_index("ix_admin_audit_logs_target", table_name="admin_audit_logs")
    op.drop_index("ix_admin_audit_logs_admin_created", table_name="admin_audit_logs")
    op.drop_index("ix_admin_audit_logs_created_at", table_name="admin_audit_logs")
    op.drop_index("ix_admin_audit_logs_action", table_name="admin_audit_logs")
    op.drop_table("admin_audit_logs")
    op.drop_index("uq_pricing_configs_single_active", table_name="pricing_configs")
    op.drop_table("pricing_configs")
