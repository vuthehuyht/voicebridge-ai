"""Unit tests for Database Module (app.core.db)."""

from collections.abc import Generator
from unittest import mock

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker

import app.core.db as db_module
from app.core.config import DatabaseConfig


@pytest.fixture(autouse=True)
def _reset_db_singletons() -> Generator[None, None, None]:
    """Each test starts and ends with a clean engine/session-factory singleton."""
    db_module._engine = None
    db_module._session_factory = None
    yield
    db_module._engine = None
    db_module._session_factory = None


def _fake_settings(database_url: str, echo: bool = False) -> mock.Mock:
    settings = mock.Mock()
    settings.database_url = database_url
    settings.db = DatabaseConfig(url=database_url, echo=echo)
    return settings


def test_get_engine_applies_pool_kwargs_for_network_database(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_engine = mock.Mock()
    create_mock = mock.Mock(return_value=fake_engine)
    monkeypatch.setattr(db_module, "create_async_engine", create_mock)
    monkeypatch.setattr(
        db_module,
        "get_settings",
        lambda: _fake_settings("postgresql+asyncpg://u:p@h/db", echo=True),
    )

    engine = db_module.get_engine()

    assert engine is fake_engine
    create_mock.assert_called_once()
    args, kwargs = create_mock.call_args
    assert args[0] == "postgresql+asyncpg://u:p@h/db"
    assert kwargs["echo"] is True
    assert kwargs["future"] is True
    assert kwargs["pool_size"] == 10
    assert kwargs["max_overflow"] == 20
    assert kwargs["pool_timeout"] == 30
    assert kwargs["pool_pre_ping"] is True


def test_get_engine_skips_pool_kwargs_for_sqlite(monkeypatch: pytest.MonkeyPatch) -> None:
    create_mock = mock.Mock(return_value=mock.Mock())
    monkeypatch.setattr(db_module, "create_async_engine", create_mock)
    monkeypatch.setattr(
        db_module, "get_settings", lambda: _fake_settings("sqlite+aiosqlite:///:memory:")
    )

    db_module.get_engine()

    _, kwargs = create_mock.call_args
    assert "pool_size" not in kwargs
    assert "max_overflow" not in kwargs
    assert "pool_timeout" not in kwargs
    assert "pool_pre_ping" not in kwargs


def test_get_engine_returns_cached_singleton(monkeypatch: pytest.MonkeyPatch) -> None:
    create_mock = mock.Mock(side_effect=lambda *a, **k: mock.Mock())
    monkeypatch.setattr(db_module, "create_async_engine", create_mock)
    monkeypatch.setattr(
        db_module, "get_settings", lambda: _fake_settings("postgresql+asyncpg://u:p@h/db")
    )

    first = db_module.get_engine()
    second = db_module.get_engine()

    assert first is second
    create_mock.assert_called_once()


def test_get_session_factory_binds_to_engine(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_engine = mock.Mock()
    monkeypatch.setattr(db_module, "get_engine", lambda: fake_engine)

    factory = db_module.get_session_factory()

    assert isinstance(factory, async_sessionmaker)
    assert factory.kw["bind"] is fake_engine
    assert factory.kw["autoflush"] is False
    assert factory.kw["autocommit"] is False
    assert factory.kw["expire_on_commit"] is False


def test_get_session_factory_returns_cached_singleton(monkeypatch: pytest.MonkeyPatch) -> None:
    get_engine_mock = mock.Mock(return_value=mock.Mock())
    monkeypatch.setattr(db_module, "get_engine", get_engine_mock)

    first = db_module.get_session_factory()
    second = db_module.get_session_factory()

    assert first is second
    get_engine_mock.assert_called_once()


async def test_get_db_commits_and_closes_session_on_success(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_session = mock.AsyncMock()
    fake_session_cm = mock.AsyncMock()
    fake_session_cm.__aenter__.return_value = fake_session
    fake_session_cm.__aexit__.return_value = None
    session_factory = mock.Mock(return_value=fake_session_cm)
    monkeypatch.setattr(db_module, "get_session_factory", lambda: session_factory)

    async for session in db_module.get_db():
        assert session is fake_session

    fake_session.commit.assert_awaited_once()
    fake_session.rollback.assert_not_awaited()
    fake_session.close.assert_awaited_once()


async def test_get_db_rolls_back_and_closes_session_on_exception(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Mirrors how FastAPI drives a dependency generator: it throws the route
    handler's exception back into the generator at the `yield` point, rather
    than merely raising after an `async for` loop body (which would only
    trigger `GeneratorExit` on cleanup, never the `except Exception` branch).
    """
    fake_session = mock.AsyncMock()
    fake_session_cm = mock.AsyncMock()
    fake_session_cm.__aenter__.return_value = fake_session
    fake_session_cm.__aexit__.return_value = None
    session_factory = mock.Mock(return_value=fake_session_cm)
    monkeypatch.setattr(db_module, "get_session_factory", lambda: session_factory)

    gen = db_module.get_db()
    session = await gen.__anext__()
    assert session is fake_session

    with pytest.raises(RuntimeError, match="boom"):
        await gen.athrow(RuntimeError("boom"))

    fake_session.rollback.assert_awaited_once()
    fake_session.commit.assert_not_awaited()
    fake_session.close.assert_awaited_once()


async def test_close_db_connections_disposes_engine_and_resets_singletons() -> None:
    fake_engine = mock.AsyncMock()
    db_module._engine = fake_engine
    db_module._session_factory = mock.Mock()

    await db_module.close_db_connections()

    fake_engine.dispose.assert_awaited_once()
    assert db_module._engine is None
    assert db_module._session_factory is None


async def test_close_db_connections_is_idempotent_when_no_engine() -> None:
    assert db_module._engine is None

    await db_module.close_db_connections()

    assert db_module._engine is None
    assert db_module._session_factory is None
