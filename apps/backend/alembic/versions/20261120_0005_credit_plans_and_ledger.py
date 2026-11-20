"""Add 4 plans, subscriptions, credit packs, credit ledger, and 3-bucket wallets.

Revision ID: 0005_credit_plans_and_ledger
Revises: 0004_wallet_balance_in_credits
Create Date: 2026-11-20 23:55:00.000000
"""

import json
import uuid
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.schemas.entitlements import DEFAULT_CREDIT_PACKS_SEED, DEFAULT_PLANS_SEED

# revision identifiers, used by Alembic.
revision: str = "0005_credit_plans_and_ledger"
down_revision: str | None = "0004_wallet_balance_in_credits"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. Create plans table
    op.create_table(
        "plans",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column("price_usd", sa.Numeric(10, 2), nullable=False),
        sa.Column("monthly_credits", sa.Numeric(12, 2), nullable=False, server_default="0.00"),
        sa.Column("topup_bonus_pct", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "entitlements",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("stripe_price_id", sa.String(length=128), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("code", name="uq_plans_code"),
    )

    # 2. Create credit_packs table
    op.create_table(
        "credit_packs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column("price_usd", sa.Numeric(10, 2), nullable=False),
        sa.Column("base_credits", sa.Numeric(12, 2), nullable=False),
        sa.Column("stripe_price_id", sa.String(length=128), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("code", name="uq_credit_packs_code"),
    )

    # 3. Create subscriptions table
    op.create_table(
        "subscriptions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "host_id",
            sa.String(length=64),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "plan_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("plans.id"),
            nullable=False,
        ),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="ACTIVE"),
        sa.Column(
            "payment_provider", sa.String(length=32), nullable=False, server_default="SYSTEM"
        ),
        sa.Column("external_subscription_id", sa.String(length=128), nullable=True),
        sa.Column("current_period_start", sa.DateTime(timezone=True), nullable=True),
        sa.Column("current_period_end", sa.DateTime(timezone=True), nullable=True),
        sa.Column("past_due_since", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "cancel_at_period_end",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column(
            "scheduled_plan_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("plans.id"),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("host_id", name="uq_subscriptions_host_id"),
    )
    op.create_index("ix_subscriptions_plan_id", "subscriptions", ["plan_id"])
    op.create_index("ix_subscriptions_status", "subscriptions", ["status"])
    op.create_index("ix_subscriptions_current_period_end", "subscriptions", ["current_period_end"])

    # 4. Create credit_ledger table
    op.create_table(
        "credit_ledger",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "host_id",
            sa.String(length=64),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("event_type", sa.String(length=32), nullable=False),
        sa.Column("reference_id", sa.String(length=128), nullable=True),
        sa.Column("description", sa.String(length=255), nullable=False),
        sa.Column("credits_delta", sa.Numeric(12, 2), nullable=False),
        sa.Column(
            "bucket_breakdown",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("balance_after", sa.Numeric(12, 2), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index("ix_credit_ledger_host_id", "credit_ledger", ["host_id"])
    op.create_index("ix_credit_ledger_event_type", "credit_ledger", ["event_type"])
    op.create_index(
        "ix_credit_ledger_host_created",
        "credit_ledger",
        ["host_id", sa.text("created_at DESC")],
    )

    # 5. Upgrade wallets to 3 buckets and drop physical balance column
    op.add_column(
        "wallets",
        sa.Column("promo_credits", sa.Numeric(12, 2), nullable=False, server_default="0.00"),
    )
    op.add_column(
        "wallets",
        sa.Column("promo_expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "wallets",
        sa.Column("plan_credits", sa.Numeric(12, 2), nullable=False, server_default="0.00"),
    )
    op.add_column(
        "wallets",
        sa.Column("plan_credits_expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "wallets",
        sa.Column("topup_credits", sa.Numeric(12, 2), nullable=False, server_default="0.00"),
    )
    op.add_column(
        "wallets",
        sa.Column(
            "auto_topup_pack_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("credit_packs.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "wallets",
        sa.Column("auto_topup_threshold_credits", sa.Numeric(12, 2), nullable=True),
    )
    # Preserve existing wallet balances as non-expiring topup_credits.
    op.execute(
        "UPDATE wallets SET topup_credits = GREATEST(ROUND(balance, 2), 0.00), "
        "auto_topup_threshold_credits = ROUND(auto_topup_threshold, 2)"
    )
    op.drop_column("wallets", "balance")
    op.drop_column("wallets", "auto_topup_threshold")
    op.drop_column("wallets", "auto_topup_amount")
    op.create_check_constraint(
        "ck_wallets_non_negative_buckets",
        "wallets",
        "promo_credits >= 0 AND plan_credits >= 0 AND topup_credits >= 0",
    )

    # 6. Upgrade payment_transactions
    op.add_column(
        "payment_transactions",
        sa.Column("credits_granted", sa.Numeric(12, 2), nullable=False, server_default="0.00"),
    )
    op.add_column(
        "payment_transactions",
        sa.Column("bonus_credits", sa.Numeric(12, 2), nullable=False, server_default="0.00"),
    )
    op.add_column("payment_transactions", sa.Column("bucket", sa.String(length=16), nullable=True))
    op.add_column(
        "payment_transactions",
        sa.Column(
            "plan_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("plans.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "payment_transactions",
        sa.Column(
            "credit_pack_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("credit_packs.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )

    # 7. Upgrade usage_ledger
    op.add_column(
        "usage_ledger",
        sa.Column("duration_seconds", sa.Numeric(8, 2), nullable=False, server_default="0.00"),
    )
    op.add_column(
        "usage_ledger",
        sa.Column("listener_seconds", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "usage_ledger",
        sa.Column("credits_deducted", sa.Numeric(12, 2), nullable=False, server_default="0.00"),
    )
    op.add_column(
        "usage_ledger",
        sa.Column(
            "deducted_breakdown",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )

    # 8. Upgrade room_transcripts
    op.add_column(
        "room_transcripts",
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
    )

    # 9. Upgrade rooms
    op.add_column("rooms", sa.Column("room_code", sa.String(length=16), nullable=True))
    op.create_index("ix_rooms_room_code", "rooms", ["room_code"], unique=True)
    op.add_column(
        "rooms",
        sa.Column("mode", sa.String(length=16), nullable=False, server_default="BROADCAST"),
    )
    op.add_column(
        "rooms",
        sa.Column("max_listeners", sa.Integer(), nullable=False, server_default="2"),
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
    op.add_column(
        "rooms",
        sa.Column(
            "allow_listener_download",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )
    op.add_column(
        "rooms",
        sa.Column("scheduled_start_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "rooms",
        sa.Column(
            "branding_config",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )
    op.add_column(
        "rooms",
        sa.Column(
            "tts_voice_config",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )
    op.add_column(
        "rooms",
        sa.Column(
            "profanity_filter_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )
    op.add_column(
        "rooms",
        sa.Column(
            "speaker_ids",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )
    op.add_column(
        "rooms",
        sa.Column("total_credits_used", sa.Numeric(12, 2), nullable=False, server_default="0.00"),
    )
    op.add_column(
        "rooms",
        sa.Column("total_duration_sec", sa.Integer(), nullable=False, server_default="0"),
    )

    # 10. Idempotent seed for 4 fixed plans and 3 fixed credit packs
    conn = op.get_bind()
    for plan in DEFAULT_PLANS_SEED:
        conn.execute(
            sa.text(
                """
                INSERT INTO plans (
                    id, code, name, price_usd, monthly_credits, topup_bonus_pct,
                    entitlements, is_active, sort_order
                )
                VALUES (
                    :id, :code, :name, :price_usd, :monthly_credits, :topup_bonus_pct,
                    CAST(:entitlements AS jsonb), true, :sort_order
                )
                ON CONFLICT (code) DO NOTHING
                """
            ),
            {
                "id": str(uuid.uuid4()),
                "code": plan["code"],
                "name": plan["name"],
                "price_usd": str(plan["price_usd"]),
                "monthly_credits": str(plan["monthly_credits"]),
                "topup_bonus_pct": plan["topup_bonus_pct"],
                "entitlements": json.dumps(plan["entitlements"]),
                "sort_order": plan["sort_order"],
            },
        )

    for pack in DEFAULT_CREDIT_PACKS_SEED:
        conn.execute(
            sa.text(
                """
                INSERT INTO credit_packs (
                    id, code, name, price_usd, base_credits, is_active, sort_order
                )
                VALUES (
                    :id, :code, :name, :price_usd, :base_credits, true, :sort_order
                )
                ON CONFLICT (code) DO NOTHING
                """
            ),
            {
                "id": str(uuid.uuid4()),
                "code": pack["code"],
                "name": pack["name"],
                "price_usd": str(pack["price_usd"]),
                "base_credits": str(pack["base_credits"]),
                "sort_order": pack["sort_order"],
            },
        )

    # 11. Backfill FREE subscriptions for existing ACTIVE users without one
    free_plan_id = conn.execute(
        sa.text("SELECT id FROM plans WHERE code = 'FREE'")
    ).scalar_one_or_none()
    if free_plan_id is not None:
        missing_users = conn.execute(
            sa.text(
                """
                SELECT u.id FROM users u
                LEFT JOIN subscriptions s ON s.host_id = u.id
                WHERE u.status = 'ACTIVE' AND s.id IS NULL
                """
            )
        ).scalars().all()
        for host_id in missing_users:
            conn.execute(
                sa.text(
                    """
                    INSERT INTO subscriptions (
                        id, host_id, plan_id, status, payment_provider, cancel_at_period_end
                    )
                    VALUES (:id, :host_id, :plan_id, 'ACTIVE', 'SYSTEM', false)
                    ON CONFLICT (host_id) DO NOTHING
                    """
                ),
                {
                    "id": str(uuid.uuid4()),
                    "host_id": host_id,
                    "plan_id": str(free_plan_id),
                },
            )


def downgrade() -> None:
    # Reverse rooms additions
    op.drop_column("rooms", "total_duration_sec")
    op.drop_column("rooms", "total_credits_used")
    op.drop_column("rooms", "speaker_ids")
    op.drop_column("rooms", "profanity_filter_enabled")
    op.drop_column("rooms", "tts_voice_config")
    op.drop_column("rooms", "branding_config")
    op.drop_column("rooms", "scheduled_start_at")
    op.drop_column("rooms", "allow_listener_download")
    op.drop_column("rooms", "vocabulary_id")
    op.drop_column("rooms", "max_listeners")
    op.drop_column("rooms", "mode")
    op.drop_index("ix_rooms_room_code", table_name="rooms")
    op.drop_column("rooms", "room_code")

    # Reverse room_transcripts
    op.drop_column("room_transcripts", "expires_at")

    # Reverse usage_ledger
    op.drop_column("usage_ledger", "deducted_breakdown")
    op.drop_column("usage_ledger", "credits_deducted")
    op.drop_column("usage_ledger", "listener_seconds")
    op.drop_column("usage_ledger", "duration_seconds")

    # Reverse payment_transactions
    op.drop_column("payment_transactions", "credit_pack_id")
    op.drop_column("payment_transactions", "plan_id")
    op.drop_column("payment_transactions", "bucket")
    op.drop_column("payment_transactions", "bonus_credits")
    op.drop_column("payment_transactions", "credits_granted")

    # Restore wallets single-balance schema
    op.drop_constraint("ck_wallets_non_negative_buckets", "wallets", type_="check")
    op.add_column(
        "wallets",
        sa.Column("balance", sa.Numeric(12, 4), nullable=False, server_default="0.0000"),
    )
    op.add_column("wallets", sa.Column("auto_topup_threshold", sa.Numeric(12, 4), nullable=True))
    op.add_column("wallets", sa.Column("auto_topup_amount", sa.Numeric(12, 4), nullable=True))
    op.execute(
        "UPDATE wallets SET balance = promo_credits + plan_credits + topup_credits, "
        "auto_topup_threshold = auto_topup_threshold_credits"
    )
    op.drop_column("wallets", "auto_topup_threshold_credits")
    op.drop_column("wallets", "auto_topup_pack_id")
    op.drop_column("wallets", "topup_credits")
    op.drop_column("wallets", "plan_credits_expires_at")
    op.drop_column("wallets", "plan_credits")
    op.drop_column("wallets", "promo_expires_at")
    op.drop_column("wallets", "promo_credits")

    # Drop new tables
    op.drop_table("credit_ledger")
    op.drop_table("subscriptions")
    op.drop_table("credit_packs")
    op.drop_table("plans")
