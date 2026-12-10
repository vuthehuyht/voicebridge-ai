"""Room, RoomTranscript, and UsageLedger SQLAlchemy 2.0 ORM Models.

Maps to PostgreSQL tables 'rooms', 'room_transcripts', and 'usage_ledger'.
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
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.user import User

JSONB_TYPE = JSON().with_variant(JSONB(), "postgresql")


class Room(Base, TimestampMixin):
    """Realtime speech translation meeting room."""

    __tablename__ = "rooms"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, index=True)
    host_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    room_code: Mapped[str | None] = mapped_column(
        String(16), unique=True, index=True, nullable=True
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    mode: Mapped[str] = mapped_column(String(16), default="BROADCAST", nullable=False)
    source_language: Mapped[str] = mapped_column(String(16), default="vi-VN", nullable=False)
    target_languages: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    max_listeners: Mapped[int] = mapped_column(Integer, default=2, nullable=False)
    allow_listener_download: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    scheduled_start_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    branding_config: Mapped[dict[str, Any]] = mapped_column(
        JSONB_TYPE, default=dict, nullable=False
    )
    tts_voice_config: Mapped[dict[str, Any]] = mapped_column(
        JSONB_TYPE, default=dict, nullable=False
    )
    profanity_filter_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    speaker_ids: Mapped[list[str]] = mapped_column(JSONB_TYPE, default=list, nullable=False)
    total_credits_used: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), default=Decimal("0.00"), nullable=False
    )
    total_duration_sec: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="IDLE", index=True, nullable=False)
    host_token_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    listener_passcode: Mapped[str | None] = mapped_column(String(64), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Relationships
    host: Mapped["User"] = relationship("User", back_populates="rooms", lazy="selectin")
    transcripts: Mapped[list["RoomTranscript"]] = relationship(
        "RoomTranscript",
        back_populates="room",
        lazy="selectin",
        cascade="all, delete-orphan",
    )
    usage_ledgers: Mapped[list["UsageLedger"]] = relationship(
        "UsageLedger",
        back_populates="room",
        lazy="selectin",
        cascade="all, delete-orphan",
    )
    share_links: Mapped[list["TranscriptShareLink"]] = relationship(
        "TranscriptShareLink",
        back_populates="room",
        lazy="select",
        cascade="all, delete-orphan",
    )


class RoomTranscript(Base, TimestampMixin):
    """Permanent S3 export packages and AI meeting summary metadata."""

    __tablename__ = "room_transcripts"
    __table_args__ = (
        UniqueConstraint("room_id", name="uq_room_transcripts_room_id"),
        Index("ix_room_transcripts_export_status", "export_status", "next_retry_at"),
        Index("ix_room_transcripts_expires_at", "expires_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    room_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("rooms.id", ondelete="CASCADE"),
        nullable=False,
    )
    s3_key_master: Mapped[str | None] = mapped_column(String(512), nullable=True)
    s3_key_txt: Mapped[str | None] = mapped_column(String(512), nullable=True)
    s3_key_srt: Mapped[str | None] = mapped_column(String(512), nullable=True)
    s3_key_vtt: Mapped[str | None] = mapped_column(String(512), nullable=True)
    s3_key_csv: Mapped[str | None] = mapped_column(String(512), nullable=True)
    export_status: Mapped[str] = mapped_column(String(32), default="PENDING", nullable=False)
    export_attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    next_retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    export_error: Mapped[str | None] = mapped_column(String(255), nullable=True)
    export_formats: Mapped[list[str] | None] = mapped_column(JSONB_TYPE, nullable=True)
    summary_status: Mapped[str] = mapped_column(String(32), default="NONE", nullable=False)
    summary_started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    summary_completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    summary_s3_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    summary_cost_usd: Mapped[Decimal] = mapped_column(
        Numeric(8, 4),
        default=Decimal("0.0000"),
        nullable=False,
    )
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Relationships
    room: Mapped["Room"] = relationship("Room", back_populates="transcripts", lazy="selectin")


class UsageLedger(Base):
    """Per-second micro-billing cost and credit breakdown audit ledger."""

    __tablename__ = "usage_ledger"
    __table_args__ = (
        UniqueConstraint("room_id", "interval_index", name="uq_usage_ledger_room_interval"),
        UniqueConstraint("flush_token", name="uq_usage_ledger_flush_token"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    room_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("rooms.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    interval_index: Mapped[int] = mapped_column(Integer, nullable=False)
    # Token of the Redis usage-journal claim this row flushed: unique, so a claim retried
    # after a crash or written by two tasks at once is billed once (NULL for older rows).
    flush_token: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # Highest journal batch seq the claim held per billing session id: a session whose
    # journal Redis lost reads it to skip batches already billed before it rewrites the rest.
    journal_seqs: Mapped[dict[str, int] | None] = mapped_column(JSONB_TYPE, nullable=True)
    start_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    end_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    duration_seconds: Mapped[Decimal] = mapped_column(
        Numeric(8, 2), default=Decimal("0.00"), nullable=False
    )
    listener_seconds: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    peak_listeners: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0", nullable=False
    )
    language_listener_seconds: Mapped[dict[str, int]] = mapped_column(
        JSONB_TYPE, default=dict, server_default=text("'{}'"), nullable=False
    )
    audio_seconds: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False)
    stt_cost: Mapped[Decimal] = mapped_column(
        Numeric(10, 6), default=Decimal("0.000000"), nullable=False
    )
    mt_character_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    mt_cost: Mapped[Decimal] = mapped_column(
        Numeric(10, 6), default=Decimal("0.000000"), nullable=False
    )
    tts_character_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    tts_cost: Mapped[Decimal] = mapped_column(
        Numeric(10, 6), default=Decimal("0.000000"), nullable=False
    )
    fanout_event_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    fanout_cost: Mapped[Decimal] = mapped_column(
        Numeric(10, 6), default=Decimal("0.000000"), nullable=False
    )
    total_cost: Mapped[Decimal] = mapped_column(Numeric(10, 6), nullable=False)
    credits_deducted: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), default=Decimal("0.00"), nullable=False
    )
    deducted_breakdown: Mapped[dict[str, Any]] = mapped_column(
        JSONB_TYPE, default=dict, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
    )

    # Relationships
    room: Mapped["Room"] = relationship("Room", back_populates="usage_ledgers", lazy="selectin")


class TranscriptShareLink(Base):
    """View-only post-session transcript share link created by the Host (FR-409)."""

    __tablename__ = "transcript_share_links"

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    room_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("rooms.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    created_by: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    token_hint: Mapped[str] = mapped_column(String(8), nullable=False)
    include_summary: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    allow_download: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_accessed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    access_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
    )

    # Relationships
    room: Mapped["Room"] = relationship("Room", back_populates="share_links", lazy="select")
