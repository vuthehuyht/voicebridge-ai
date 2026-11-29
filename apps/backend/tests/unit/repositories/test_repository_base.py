"""Unit tests for Generic Async Base Repository (app.repositories.base)."""

from sqlalchemy import String
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base
from app.repositories.base import BaseRepository


class _WidgetForBaseRepoTests(Base):
    """Test-only model exercising BaseRepository's generic CRUD operations."""

    __tablename__ = "test_repositories_base_widgets"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False)


async def test_get_by_id_returns_entity_when_found(db_session: AsyncSession) -> None:
    repo = BaseRepository(session=db_session, model_cls=_WidgetForBaseRepoTests)
    await repo.create(_WidgetForBaseRepoTests(id="w-1", name="Widget One"))

    found = await repo.get_by_id("w-1")

    assert found is not None
    assert found.id == "w-1"
    assert found.name == "Widget One"


async def test_get_by_id_returns_none_when_not_found(db_session: AsyncSession) -> None:
    repo = BaseRepository(session=db_session, model_cls=_WidgetForBaseRepoTests)

    found = await repo.get_by_id("missing")

    assert found is None


async def test_list_returns_paginated_entities(db_session: AsyncSession) -> None:
    repo = BaseRepository(session=db_session, model_cls=_WidgetForBaseRepoTests)
    for i in range(5):
        await repo.create(_WidgetForBaseRepoTests(id=f"w-{i}", name=f"Widget {i}"))

    first_page = await repo.list(skip=0, limit=2)
    second_page = await repo.list(skip=2, limit=2)

    assert len(first_page) == 2
    assert len(second_page) == 2
    assert {w.id for w in first_page}.isdisjoint({w.id for w in second_page})


async def test_create_adds_and_refreshes_entity(db_session: AsyncSession) -> None:
    repo = BaseRepository(session=db_session, model_cls=_WidgetForBaseRepoTests)

    created = await repo.create(_WidgetForBaseRepoTests(id="w-new", name="Brand New"))

    assert created.id == "w-new"
    found = await repo.get_by_id("w-new")
    assert found is not None
    assert found.name == "Brand New"


async def test_update_merges_and_flushes_entity(db_session: AsyncSession) -> None:
    repo = BaseRepository(session=db_session, model_cls=_WidgetForBaseRepoTests)
    await repo.create(_WidgetForBaseRepoTests(id="w-upd", name="Original"))

    updated = await repo.update(_WidgetForBaseRepoTests(id="w-upd", name="Updated"))

    assert updated.name == "Updated"
    found = await repo.get_by_id("w-upd")
    assert found is not None
    assert found.name == "Updated"


async def test_delete_by_id_returns_true_when_deleted(db_session: AsyncSession) -> None:
    repo = BaseRepository(session=db_session, model_cls=_WidgetForBaseRepoTests)
    await repo.create(_WidgetForBaseRepoTests(id="w-del", name="To Delete"))

    deleted = await repo.delete_by_id("w-del")

    assert deleted is True
    assert await repo.get_by_id("w-del") is None


async def test_delete_by_id_returns_false_when_not_found(db_session: AsyncSession) -> None:
    repo = BaseRepository(session=db_session, model_cls=_WidgetForBaseRepoTests)

    deleted = await repo.delete_by_id("missing")

    assert deleted is False


async def test_count_returns_total_records(db_session: AsyncSession) -> None:
    repo = BaseRepository(session=db_session, model_cls=_WidgetForBaseRepoTests)
    assert await repo.count() == 0

    for i in range(3):
        await repo.create(_WidgetForBaseRepoTests(id=f"w-count-{i}", name="x"))

    assert await repo.count() == 3
