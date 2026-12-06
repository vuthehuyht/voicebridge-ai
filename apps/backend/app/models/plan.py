"""Subscription Plans, Host Subscriptions, Credit Packs, and Credit Ledger ORM Models.

Maps to PostgreSQL tables 'plans', 'subscriptions', 'credit_packs', and 'credit_ledger'.
"""

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    desc,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.user import User

# Use native JSONB on PostgreSQL 16 while preserving SQLite compatibility for offline tests.
JSONB_TYPE = JSON().with_variant(JSONB(), "postgresql")


class Plan(Base, TimestampMixin):
    """Fixed monthly subscription plan with DB-driven feature entitlements."""

    __tablename__ = "plans"

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    code: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    price_usd: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    monthly_credits: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), default=Decimal("0.00"), nullable=False
    )
    topup_bonus_pct: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    entitlements: Mapped[dict[str, Any]] = mapped_column(
        JSONB_TYPE, default=dict, nullable=False
    )
    stripe_price_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class Subscription(Base, TimestampMixin):
    """Active or past-due subscription linking a Host to a fixed Plan."""

    __tablename__ = "subscriptions"

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    host_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("users.id", ondelete="CASCADE"),
        unique=True,
        index=True,
        nullable=False,
    )
    plan_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("plans.id"),
        index=True,
        nullable=False,
    )
    status: Mapped[str] = mapped_column(
        String(32), default="ACTIVE", index=True, nullable=False
    )
    payment_provider: Mapped[str] = mapped_column(
        String(32), default="SYSTEM", nullable=False
    )
    external_subscription_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    current_period_start: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    current_period_end: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), index=True, nullable=True
    )
    # Timestamp when Stripe renewal failed; drives the 3-day Grace Period before FREE downgrade.
    past_due_since: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    cancel_at_period_end: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    scheduled_plan_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("plans.id"),
        nullable=True,
    )

    # Relationships
    host: Mapped["User"] = relationship("User", back_populates="subscription", lazy="raise")
    plan: Mapped["Plan"] = relationship(
        "Plan", foreign_keys=[plan_id], lazy="selectin"
    )
    scheduled_plan: Mapped["Plan | None"] = relationship(
        "Plan", foreign_keys=[scheduled_plan_id], lazy="selectin"
    )


class CreditPack(Base, TimestampMixin):
    """Fixed one-time top-up credit pack (PACK_S, PACK_M, PACK_L — never expires)."""

    __tablename__ = "credit_packs"

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    code: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    price_usd: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    base_credits: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    stripe_price_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class CreditLedger(Base):
    """Immutable audit ledger of all Host credit grants, deductions, and expirations."""

    __tablename__ = "credit_ledger"
    __table_args__ = (
        Index("ix_credit_ledger_host_created", "host_id", desc("created_at")),
        # REST END_ROOM and the WS release() both upsert a room's ROOM_USAGE summary; only
        # that event type is one-per-reference (other events may repeat a reference_id).
        Index(
            "uq_credit_ledger_room_usage",
            "host_id",
            "event_type",
            "reference_id",
            unique=True,
            postgresql_where=text("event_type = 'ROOM_USAGE'"),
            sqlite_where=text("event_type = 'ROOM_USAGE'"),
        ),
        # On-demand AI summary charges at most once per room for a given host.
        Index(
            "uq_credit_ledger_ai_summary",
            "host_id",
            "event_type",
            "reference_id",
            unique=True,
            postgresql_where=text("event_type = 'AI_SUMMARY'"),
            sqlite_where=text("event_type = 'AI_SUMMARY'"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    host_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    event_type: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    reference_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    credits_delta: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    bucket_breakdown: Mapped[dict[str, Any]] = mapped_column(
        JSONB_TYPE, default=dict, nullable=False
    )
    balance_after: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
    )

    # Relationships
    host: Mapped["User"] = relationship("User", back_populates="credit_ledgers", lazy="raise")
