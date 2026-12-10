"""Unit tests for DrainCoordinator and SIGTERM handover lifecycle hooks (EP09-S1)."""

import asyncio
import signal
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app.core.lifecycle import (
    WS_CLOSE_SERVICE_RESTART,
    DrainCoordinator,
    get_drain_coordinator,
    reset_drain_coordinator,
)
from app.ws.subtitle_hub import get_subtitle_hub, reset_subtitle_hub


class _FakeIngestSession:
    def __init__(self) -> None:
        self.reasons: list[str] = []

    def request_handover(self, reason: str = "TASK_DRAINING") -> None:
        self.reasons.append(reason)


def test_drain_coordinator_begin_drain_is_idempotent_and_signals_ingest_and_hub() -> None:
    reset_subtitle_hub()
    hub = get_subtitle_hub()
    sub = hub.subscribe("rm_drain", "en-US")
    coordinator = DrainCoordinator()
    session_a = _FakeIngestSession()
    session_b = _FakeIngestSession()
    coordinator.register_ingest_session(session_a)
    coordinator.register_ingest_session(session_b)
    assert coordinator.active_ingest_count == 2

    coordinator.begin_drain("TASK_DRAINING")
    coordinator.begin_drain("SECOND_CALL_IGNORED")

    assert coordinator.is_draining is True
    assert coordinator.drain_reason == "TASK_DRAINING"
    assert session_a.reasons == ["TASK_DRAINING"]
    assert session_b.reasons == ["TASK_DRAINING"]
    assert sub.close_requested.is_set()
    assert sub.close_code == WS_CLOSE_SERVICE_RESTART

    # Registering after drain started immediately triggers handover.
    late_session = _FakeIngestSession()
    coordinator.register_ingest_session(late_session)
    assert late_session.reasons == ["TASK_DRAINING"]

    coordinator.unregister_ingest_session(session_a)
    assert coordinator.active_ingest_count == 2
    reset_subtitle_hub()


@pytest.mark.asyncio
async def test_drain_coordinator_install_and_restore_signal_handlers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reset_drain_coordinator()
    reset_subtitle_hub()
    previous_handler = MagicMock()
    registered: dict[int, object] = {}

    def fake_getsignal(sig: int) -> object:
        return previous_handler

    def fake_signal(sig: int, handler: object) -> object:
        registered[sig] = handler
        return previous_handler

    monkeypatch.setattr(signal, "getsignal", fake_getsignal)
    monkeypatch.setattr(signal, "signal", fake_signal)

    coordinator = get_drain_coordinator()
    try:
        loop = asyncio.get_running_loop()
        coordinator.install_signal_handlers(loop)
        installed = registered.get(signal.SIGTERM)
        assert callable(installed)

        installed(signal.SIGTERM, SimpleNamespace())
        await asyncio.sleep(0)
        assert coordinator.is_draining is True
        previous_handler.assert_called_once()

        coordinator.restore_signal_handlers()
        assert registered[signal.SIGTERM] is previous_handler
    finally:
        reset_drain_coordinator()
        reset_subtitle_hub()


@pytest.mark.asyncio
async def test_drain_coordinator_defers_exit_until_last_ingest_or_deadline_or_second_sigterm(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reset_drain_coordinator()
    reset_subtitle_hub()
    previous_handler = MagicMock()
    registered: dict[int, object] = {}

    monkeypatch.setattr(signal, "getsignal", lambda _sig: previous_handler)
    monkeypatch.setattr(
        signal,
        "signal",
        lambda sig, handler: registered.__setitem__(sig, handler) or previous_handler,
    )

    coordinator = get_drain_coordinator()
    try:
        loop = asyncio.get_running_loop()
        session = _FakeIngestSession()
        coordinator.register_ingest_session(session)
        coordinator.install_signal_handlers(loop, max_drain_seconds=0.1)
        installed = registered[signal.SIGTERM]
        assert callable(installed)

        # 1st SIGTERM with active ingest: drains immediately, but defers previous_handler.
        installed(signal.SIGTERM, SimpleNamespace())
        await asyncio.sleep(0)
        assert coordinator.is_draining is True
        assert session.reasons == ["TASK_DRAINING"]
        previous_handler.assert_not_called()

        # Unregistering the last session triggers previous_handler right away.
        coordinator.unregister_ingest_session(session)
        previous_handler.assert_called_once()
    finally:
        reset_drain_coordinator()
        reset_subtitle_hub()

    # Deadline fallback when session never unregisters; 2nd SIGTERM forces immediate exit.
    previous_handler_2 = MagicMock()
    registered_2: dict[int, object] = {}
    monkeypatch.setattr(signal, "getsignal", lambda _sig: previous_handler_2)
    monkeypatch.setattr(
        signal,
        "signal",
        lambda sig, handler: registered_2.__setitem__(sig, handler) or previous_handler_2,
    )
    coordinator2 = get_drain_coordinator()
    try:
        loop = asyncio.get_running_loop()
        coordinator2.register_ingest_session(_FakeIngestSession())
        coordinator2.install_signal_handlers(loop, max_drain_seconds=0.05)
        installed_2 = registered_2[signal.SIGTERM]
        assert callable(installed_2)

        installed_2(signal.SIGTERM, SimpleNamespace())
        await asyncio.sleep(0.08)
        previous_handler_2.assert_called_once()

        # 2nd SIGTERM while draining still delegates immediately.
        reset_drain_coordinator()
        previous_handler_3 = MagicMock()
        monkeypatch.setattr(signal, "getsignal", lambda _sig: previous_handler_3)
        monkeypatch.setattr(
            signal,
            "signal",
            lambda sig, handler: registered_2.__setitem__(sig, handler) or previous_handler_3,
        )
        coordinator3 = get_drain_coordinator()
        coordinator3.register_ingest_session(_FakeIngestSession())
        coordinator3.install_signal_handlers(loop, max_drain_seconds=5.0)
        installed_3 = registered_2[signal.SIGTERM]
        assert callable(installed_3)
        installed_3(signal.SIGTERM, SimpleNamespace())
        await asyncio.sleep(0)
        previous_handler_3.assert_not_called()
        installed_3(signal.SIGTERM, SimpleNamespace())
        previous_handler_3.assert_called_once()
    finally:
        reset_drain_coordinator()
        reset_subtitle_hub()
