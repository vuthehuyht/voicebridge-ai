"""User, UserProfile, and DeletedAccountRecord SQLAlchemy 2.0 ORM Models.

Maps to PostgreSQL tables 'users', 'user_profiles', and 'deleted_account_records'.
"""

import uuid
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.plan import CreditLedger, Subscription
    from app.models.room import Room
    from app.models.vocabulary import CustomVocabulary
    from app.models.wallet import PaymentTransaction, PromoRedemption, Wallet


class User(Base, TimestampMixin):
    """Core user record matching Cognito sub identifier."""

    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, index=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    role: Mapped[str] = mapped_column(String(32), default="HOST", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="ACTIVE", nullable=False)

    # Relationships use lazy="raise" so async queries explicitly opt in via
    # selectinload() instead of firing 6 extra SELECTs on every User lookup.
    # passive_deletes=True keeps session.delete(user) from loading these collections (which
    # would raise under lazy="raise"); child rows are removed by the DB's ON DELETE CASCADE.
    profile: Mapped["UserProfile"] = relationship(
        "UserProfile",
        back_populates="user",
        uselist=False,
        lazy="raise",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    wallet: Mapped["Wallet"] = relationship(
        "Wallet",
        back_populates="host",
        uselist=False,
        lazy="raise",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    rooms: Mapped[list["Room"]] = relationship(
        "Room",
        back_populates="host",
        lazy="raise",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    vocabularies: Mapped[list["CustomVocabulary"]] = relationship(
        "CustomVocabulary",
        back_populates="host",
        lazy="raise",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    payment_transactions: Mapped[list["PaymentTransaction"]] = relationship(
        "PaymentTransaction",
        back_populates="host",
        lazy="raise",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    promo_redemptions: Mapped[list["PromoRedemption"]] = relationship(
        "PromoRedemption",
        back_populates="user",
        lazy="raise",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    subscription: Mapped["Subscription | None"] = relationship(
        "Subscription",
        back_populates="host",
        uselist=False,
        lazy="raise",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    credit_ledgers: Mapped[list["CreditLedger"]] = relationship(
        "CreditLedger",
        back_populates="host",
        lazy="raise",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class UserProfile(Base, TimestampMixin):
    """Extended user metadata, default language preferences, and billing information."""

    __tablename__ = "user_profiles"

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    user_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("users.id", ondelete="CASCADE"),
        unique=True,
        index=True,
        nullable=False,
    )
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    phone_number: Mapped[str | None] = mapped_column(String(32), nullable=True)
    bio: Mapped[str | None] = mapped_column(Text, nullable=True)
    avatar_url: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    timezone: Mapped[str] = mapped_column(String(64), default="Asia/Ho_Chi_Minh", nullable=False)
    default_source_lang: Mapped[str] = mapped_column(String(16), default="vi-VN", nullable=False)
    default_target_langs: Mapped[list[str]] = mapped_column(
        JSON,
        default=lambda: ["en-US"],
        nullable=False,
    )
    company_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    tax_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    company_address: Mapped[str | None] = mapped_column(String(512), nullable=True)
    stripe_customer_id: Mapped[str | None] = mapped_column(String(128), index=True, nullable=True)
    preferences: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)

    # Relationships
    user: Mapped["User"] = relationship("User", back_populates="profile", lazy="raise")


class DeletedAccountRecord(Base):
    """Privacy-preserving record of deleted accounts for re-registration cooldown and bonus gating.

    Stores only the server-peppered HMAC-SHA256 digest of the normalized lowercase email (never
    plaintext PII or a link back to anonymized user rows) so the system can enforce the 7-day
    re-registration cooldown and withhold new-account welcome benefits under GDPR/PDPA.
    """

    __tablename__ = "deleted_account_records"

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    email_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    deleted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
    )
    re_register_allowed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    deletion_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
