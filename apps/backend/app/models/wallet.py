"""Wallet, Payment Transactions, and Promo Codes SQLAlchemy 2.0 ORM Models.

Maps to PostgreSQL tables 'wallets', 'wallet_promo_grants', 'payment_transactions', 'promo_codes',
and 'promo_redemptions'.
"""

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    event,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Mapped, Mapper, mapped_column, object_session, relationship

from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.plan import CreditPack, Plan
    from app.models.user import User


class Wallet(Base, TimestampMixin):
    """Host 3-bucket credit wallet (Promo -> Plan -> Top-up) with auto-degrade & auto top-up."""

    __tablename__ = "wallets"
    __table_args__ = (
        CheckConstraint(
            "promo_credits >= 0 AND plan_credits >= 0 AND topup_credits >= 0",
            name="ck_wallets_non_negative_buckets",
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
        unique=True,
        index=True,
        nullable=False,
    )
    # Bucket 1: Promotional / Welcome credits (deducted first, expires at promo_expires_at).
    promo_credits: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        default=Decimal("0.00"),
        nullable=False,
    )
    promo_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    # Bucket 2: Monthly plan credits (deducted second, resets at end of billing cycle).
    plan_credits: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        default=Decimal("0.00"),
        nullable=False,
    )
    plan_credits_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    # Bucket 3: Purchased top-up credits (deducted last, never expires).
    topup_credits: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        default=Decimal("0.00"),
        nullable=False,
    )
    auto_degrade_tts: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    auto_topup_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    auto_topup_pack_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("credit_packs.id", ondelete="SET NULL"),
        nullable=True,
    )
    auto_topup_threshold_credits: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 2), nullable=True
    )
    default_payment_method_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    # Bumped in SQL (`version + 1`) by every UPDATE, see `_bump_wallet_version`. The live Redis
    # wallet remembers the version it was seeded from, so a post-commit Redis delta can tell
    # whether that seed already contains its change.
    version: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0", nullable=False)

    # eager_defaults reads the SQL-computed version back during flush, so callers can use it
    # after commit without an implicit (async-unsafe) lazy load.
    __mapper_args__ = {"eager_defaults": True}

    # Relationships
    host: Mapped["User"] = relationship("User", back_populates="wallet", lazy="selectin")
    auto_topup_pack: Mapped["CreditPack | None"] = relationship(
        "CreditPack", foreign_keys=[auto_topup_pack_id], lazy="selectin"
    )

    @property
    def total_credits(self) -> Decimal:
        """Compute total spendable credits across all 3 buckets without drift."""
        promo = self.promo_credits if self.promo_credits is not None else Decimal("0.00")
        plan = self.plan_credits if self.plan_credits is not None else Decimal("0.00")
        topup = self.topup_credits if self.topup_credits is not None else Decimal("0.00")
        return Decimal(promo) + Decimal(plan) + Decimal(topup)

    @property
    def balance(self) -> Decimal:
        """Backward-compatible alias for total_credits."""
        return self.total_credits


@event.listens_for(Wallet, "before_update")
def _bump_wallet_version(_mapper: Mapper[Wallet], _connection: Connection, target: Wallet) -> None:
    # Computed by the database under the UPDATE's row lock, so concurrent writers (even ones
    # that never took FOR UPDATE) can never write the same or a lower version.
    session = object_session(target)
    if session is not None and session.is_modified(target, include_collections=False):
        target.version = Wallet.version + 1


class PaymentTransaction(Base):
    """Financial ledger transactions (Subscription, Top-up, Auto Top-up, Promo Credit, Refund)."""

    __tablename__ = "payment_transactions"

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
    transaction_id: Mapped[str] = mapped_column(
        String(128),
        unique=True,
        index=True,
        nullable=False,
    )
    type: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    # Signed Credit delta applied to the wallet (positive = credit, negative = deduction).
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False)
    credits_granted: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), default=Decimal("0.00"), nullable=False
    )
    bonus_credits: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), default=Decimal("0.00"), nullable=False
    )
    bucket: Mapped[str | None] = mapped_column(String(16), nullable=True)
    plan_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("plans.id", ondelete="SET NULL"),
        nullable=True,
    )
    credit_pack_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("credit_packs.id", ondelete="SET NULL"),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(String(32), default="PENDING", index=True, nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Relationships
    host: Mapped["User"] = relationship(
        "User", back_populates="payment_transactions", lazy="selectin"
    )
    plan: Mapped["Plan | None"] = relationship("Plan", foreign_keys=[plan_id], lazy="raise")
    credit_pack: Mapped["CreditPack | None"] = relationship(
        "CreditPack", foreign_keys=[credit_pack_id], lazy="raise"
    )


class PromoCode(Base):
    """Promotional codes: internal CREDIT_GRANT vouchers or Stripe Checkout STRIPE_DISCOUNT."""

    __tablename__ = "promo_codes"
    __table_args__ = (
        CheckConstraint(
            "(promo_type = 'CREDIT_GRANT' AND credit_amount > 0) "
            "OR (promo_type = 'STRIPE_DISCOUNT' "
            "AND discount_type IS NOT NULL AND discount_type IN ('PERCENT', 'AMOUNT_USD') "
            "AND discount_value IS NOT NULL AND discount_value > 0 "
            "AND (discount_type <> 'PERCENT' OR discount_value <= 100) "
            "AND applies_to IS NOT NULL AND applies_to IN ('SUBSCRIPTION', 'TOPUP', 'BOTH') "
            "AND duration IS NOT NULL AND ((duration = 'once' AND duration_in_months IS NULL) "
            "OR (duration = 'repeating' AND applies_to = 'SUBSCRIPTION' "
            "AND duration_in_months IS NOT NULL AND duration_in_months BETWEEN 1 AND 12)))",
            name="ck_promo_codes_type_fields",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    code: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    promo_type: Mapped[str] = mapped_column(
        String(24),
        default="CREDIT_GRANT",
        server_default="CREDIT_GRANT",
        nullable=False,
    )
    credit_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 4), default=Decimal("0.0000"), server_default="0.0000", nullable=False
    )
    discount_type: Mapped[str | None] = mapped_column(String(16), nullable=True)
    discount_value: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    applies_to: Mapped[str | None] = mapped_column(String(16), nullable=True)
    min_amount_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    duration: Mapped[str | None] = mapped_column(String(16), nullable=True)
    duration_in_months: Mapped[int | None] = mapped_column(Integer, nullable=True)
    stripe_coupon_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    stripe_promotion_code_id: Mapped[str | None] = mapped_column(
        String(128), unique=True, index=True, nullable=True
    )
    max_redemptions: Mapped[int] = mapped_column(Integer, nullable=False)
    redemptions_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
    )

    # Relationships
    redemptions: Mapped[list["PromoRedemption"]] = relationship(
        "PromoRedemption",
        back_populates="promo_code",
        lazy="selectin",
        cascade="all, delete-orphan",
    )


class PromoRedemption(Base):
    """History of promo code redemptions per user to prevent duplicate usage."""

    __tablename__ = "promo_redemptions"
    __table_args__ = (UniqueConstraint("promo_code_id", "user_id", name="uq_promo_code_user"),)

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    promo_code_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("promo_codes.id", ondelete="CASCADE"),
        nullable=False,
    )
    user_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    credit_amount: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False)
    redeemed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
    )

    # Relationships
    promo_code: Mapped["PromoCode"] = relationship(
        "PromoCode", back_populates="redemptions", lazy="selectin"
    )
    user: Mapped["User"] = relationship("User", back_populates="promo_redemptions", lazy="selectin")


class WalletPromoGrant(Base):
    """Per-grant promotional credit tranche tracking independent expiration (FEFO)."""

    __tablename__ = "wallet_promo_grants"
    __table_args__ = (
        CheckConstraint("remaining_credits >= 0", name="ck_wallet_promo_grants_non_negative"),
        CheckConstraint(
            "expired_credits >= 0",
            name="ck_wallet_promo_grants_non_negative_expired",
        ),
        Index("ix_wallet_promo_grants_host_expires", "host_id", "expires_at"),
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
    initial_credits: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    remaining_credits: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    expired_credits: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        default=Decimal("0.00"),
        server_default="0.00",
        nullable=False,
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), index=True, nullable=False
    )
    source_reference: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
    )
