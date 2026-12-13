"""Admin Portal ORM Models: PricingConfig and AdminAuditLog.

Maps to PostgreSQL tables 'pricing_configs' and 'admin_audit_logs'.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    desc,
    event,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Mapped, Mapper, mapped_column

from app.models.base import Base

JSONB_TYPE = JSON().with_variant(JSONB(), "postgresql")


class PricingConfig(Base):
    """Versioned dynamic credit pricing, COGS reference rates, and VND exchange rate."""

    __tablename__ = "pricing_configs"
    __table_args__ = (
        Index(
            "uq_pricing_configs_single_active",
            "is_active",
            unique=True,
            postgresql_where=text("is_active = true"),
            sqlite_where=text("is_active = 1"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    version: Mapped[int] = mapped_column(Integer, unique=True, nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
    )
    base_credits_per_min: Mapped[Decimal] = mapped_column(
        Numeric(10, 4), default=Decimal("5.0000"), nullable=False
    )
    extra_lang_credits_per_min: Mapped[Decimal] = mapped_column(
        Numeric(10, 4), default=Decimal("2.0000"), nullable=False
    )
    stt_credits_per_min: Mapped[Decimal] = mapped_column(
        Numeric(10, 4), default=Decimal("5.5000"), nullable=False
    )
    mt_credits_per_1k_chars: Mapped[Decimal] = mapped_column(
        Numeric(10, 4), default=Decimal("3.5000"), nullable=False
    )
    tts_credits_per_1k_chars: Mapped[Decimal] = mapped_column(
        Numeric(10, 4), default=Decimal("4.0000"), nullable=False
    )
    listener_credits_per_100_min: Mapped[Decimal] = mapped_column(
        Numeric(10, 4), default=Decimal("0.5000"), nullable=False
    )
    ai_summary_pro_credits: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), default=Decimal("15.00"), nullable=False
    )
    ai_summary_business_credits: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), default=Decimal("25.00"), nullable=False
    )
    stt_cogs_usd_per_min: Mapped[Decimal] = mapped_column(
        Numeric(10, 6), default=Decimal("0.024000"), nullable=False
    )
    mt_cogs_usd_per_1k_chars: Mapped[Decimal] = mapped_column(
        Numeric(10, 6), default=Decimal("0.015000"), nullable=False
    )
    tts_cogs_usd_per_1k_chars: Mapped[Decimal] = mapped_column(
        Numeric(10, 6), default=Decimal("0.016000"), nullable=False
    )
    fanout_cogs_usd_per_100_min: Mapped[Decimal] = mapped_column(
        Numeric(10, 6), default=Decimal("0.002000"), nullable=False
    )
    usd_to_vnd_rate: Mapped[int] = mapped_column(Integer, default=25500, nullable=False)
    effective_from: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
    )
    created_by: Mapped[str | None] = mapped_column(
        String(64),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
    )


class AdminAuditLog(Base):
    """Immutable append-only audit trail for every administrative write action."""

    __tablename__ = "admin_audit_logs"
    __table_args__ = (
        Index("ix_admin_audit_logs_created_at", desc("created_at")),
        Index("ix_admin_audit_logs_admin_created", "admin_id", desc("created_at")),
        Index("ix_admin_audit_logs_target", "target_type", "target_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    admin_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    action: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    target_type: Mapped[str] = mapped_column(String(64), nullable=False)
    target_id: Mapped[str] = mapped_column(String(128), nullable=False)
    before_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB_TYPE, nullable=True)
    after_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB_TYPE, nullable=True)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
    )


def _reject_audit_log_mutation(
    _mapper: Mapper[AdminAuditLog], _connection: Connection, _target: AdminAuditLog
) -> None:
    raise RuntimeError("admin_audit_logs is append-only and cannot be modified or deleted")


event.listen(AdminAuditLog, "before_update", _reject_audit_log_mutation)
event.listen(AdminAuditLog, "before_delete", _reject_audit_log_mutation)
