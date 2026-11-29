"""Unit tests for Base Declarative Model and Timestamp Mixin (app.models.base)."""

from sqlalchemy import String
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class _TimestampedWidget(Base, TimestampMixin):
    """Test-only model exercising TimestampMixin in isolation."""

    __tablename__ = "test_models_base_timestamped_widgets"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    label: Mapped[str] = mapped_column(String(64), nullable=False)


def test_base_is_a_declarative_base_with_shared_metadata() -> None:
    assert issubclass(Base, object)
    assert hasattr(Base, "metadata")
    assert Base.metadata is _TimestampedWidget.metadata


async def test_timestamp_mixin_sets_created_at_and_updated_at_on_insert(
    db_session: AsyncSession,
) -> None:
    widget = _TimestampedWidget(id="widget-1", label="initial")
    db_session.add(widget)
    await db_session.flush()
    await db_session.refresh(widget)

    assert widget.created_at is not None
    assert widget.updated_at is not None


async def test_timestamp_mixin_bumps_updated_at_on_update(db_session: AsyncSession) -> None:
    widget = _TimestampedWidget(id="widget-2", label="initial")
    db_session.add(widget)
    await db_session.flush()
    await db_session.refresh(widget)
    original_created_at = widget.created_at
    original_updated_at = widget.updated_at

    widget.label = "changed"
    await db_session.flush()
    await db_session.refresh(widget)

    assert widget.created_at == original_created_at
    assert widget.updated_at > original_updated_at
