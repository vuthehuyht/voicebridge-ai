"""Drain state coordinator for SIGTERM handover and graceful shutdown (EP09-S1)."""

import asyncio
import logging
import signal
import threading
from typing import Any, Protocol

logger = logging.getLogger(__name__)

WS_CLOSE_SERVICE_RESTART = 1012


class HandoverCapable(Protocol):
    """Protocol for active ingest sessions that support proactive drain handover."""

    def request_handover(self, reason: str = "TASK_DRAINING") -> None:
        """Trigger connection handover preparation for this session."""


class DrainCoordinator:
    """Tracks active ingest sessions and coordinates SIGTERM draining."""

    def __init__(self) -> None:
        self._is_draining = False
        self._drain_reason: str | None = None
        self._ingest_sessions: set[HandoverCapable] = set()
        self._previous_sigterm_handler: Any = None
        self._signal_installed = False
        self._loop: asyncio.AbstractEventLoop | None = None
        self._max_drain_seconds = 20.0
        self._pending_exit_args: tuple[int, Any] | None = None
        self._exit_delegated = False
        self._drain_deadline_handle: asyncio.TimerHandle | None = None

    @property
    def is_draining(self) -> bool:
        """True once the process has entered the draining state."""
        return self._is_draining

    @property
    def drain_reason(self) -> str | None:
        """Reason recorded when draining started."""
        return self._drain_reason

    @property
    def active_ingest_count(self) -> int:
        """Number of currently registered ingest sessions."""
        return len(self._ingest_sessions)

    def register_ingest_session(self, session: HandoverCapable) -> None:
        """Register an ingest session, requesting handover at once if already draining."""
        self._ingest_sessions.add(session)
        if self._is_draining:
            session.request_handover(self._drain_reason or "TASK_DRAINING")

    def unregister_ingest_session(self, session: HandoverCapable) -> None:
        """Unregister an ingest session and let Uvicorn exit once the last one finishes."""
        self._ingest_sessions.discard(session)
        if self._is_draining and not self._ingest_sessions and self._pending_exit_args is not None:
            self._delegate_previous_handler()

    def begin_drain(self, reason: str = "TASK_DRAINING") -> None:
        """Enter draining state (idempotent), notify ingest sessions, and close subscribers."""
        if self._is_draining:
            return
        self._is_draining = True
        self._drain_reason = reason
        logger.info(
            "DrainCoordinator entering DRAINING state (reason=%s, active_ingest=%d)",
            reason,
            len(self._ingest_sessions),
        )
        for session in list(self._ingest_sessions):
            try:
                session.request_handover(reason)
            except Exception:
                logger.exception("Failed to request handover on active ingest session")

        # Lazy import avoids circular dependency between core.lifecycle and ws.subtitle_hub.
        from app.ws.subtitle_hub import get_subtitle_hub

        closed = get_subtitle_hub().close_all(WS_CLOSE_SERVICE_RESTART, "Server shutting down")
        if closed:
            logger.info("Signaled %d subtitle subscribers to reconnect on drain", closed)

    def _delegate_previous_handler(self) -> None:
        """Forward the deferred exit signal to Uvicorn's handler at most once."""
        if self._drain_deadline_handle is not None:
            self._drain_deadline_handle.cancel()
            self._drain_deadline_handle = None
        if self._exit_delegated:
            return
        self._exit_delegated = True
        args = self._pending_exit_args
        self._pending_exit_args = None
        previous = self._previous_sigterm_handler
        if args is not None and callable(previous):
            previous(args[0], args[1])

    def _on_sigterm_on_loop(self) -> None:
        """Start draining; defer Uvicorn shutdown until ingest sessions finish or deadline hits."""
        self.begin_drain("TASK_DRAINING")
        if not self._ingest_sessions:
            self._delegate_previous_handler()
            return
        if (
            self._loop is not None
            and not self._loop.is_closed()
            and self._drain_deadline_handle is None
        ):
            self._drain_deadline_handle = self._loop.call_later(
                self._max_drain_seconds,
                self._delegate_previous_handler,
            )

    def install_signal_handlers(
        self,
        loop: asyncio.AbstractEventLoop | None = None,
        *,
        max_drain_seconds: float = 20.0,
    ) -> None:
        """Wrap Uvicorn's SIGTERM handler so Server.shutdown waits for ingest handover."""
        if (
            self._signal_installed
            or not hasattr(signal, "SIGTERM")
            or threading.current_thread() is not threading.main_thread()
        ):
            return
        previous = signal.getsignal(signal.SIGTERM)
        self._previous_sigterm_handler = previous
        self._loop = loop
        self._max_drain_seconds = max(0.05, max_drain_seconds)

        def _handle_sigterm(signum: int, frame: Any) -> None:
            # Second SIGTERM (or duplicate before loop runs) ends deferral so Uvicorn sets
            # should_exit immediately.
            if self._is_draining or self._pending_exit_args is not None:
                self._pending_exit_args = (signum, frame)
                self._delegate_previous_handler()
                return

            self._pending_exit_args = (signum, frame)
            if loop is not None and not loop.is_closed():
                try:
                    loop.call_soon_threadsafe(self._on_sigterm_on_loop)
                    return
                except RuntimeError:
                    pass
            self._on_sigterm_on_loop()

        signal.signal(signal.SIGTERM, _handle_sigterm)
        self._signal_installed = True

    def restore_signal_handlers(self) -> None:
        """Restore the previous SIGTERM handler on shutdown."""
        if self._drain_deadline_handle is not None:
            self._drain_deadline_handle.cancel()
            self._drain_deadline_handle = None
        self._pending_exit_args = None
        self._exit_delegated = False
        self._loop = None
        if not self._signal_installed or not hasattr(signal, "SIGTERM"):
            return
        if self._previous_sigterm_handler is not None:
            signal.signal(signal.SIGTERM, self._previous_sigterm_handler)
        self._previous_sigterm_handler = None
        self._signal_installed = False


_drain_coordinator: DrainCoordinator | None = None


def get_drain_coordinator() -> DrainCoordinator:
    """Return the process-wide singleton DrainCoordinator."""
    global _drain_coordinator
    if _drain_coordinator is None:
        _drain_coordinator = DrainCoordinator()
    return _drain_coordinator


def reset_drain_coordinator() -> None:
    """Reset the singleton DrainCoordinator for isolated tests."""
    global _drain_coordinator
    if _drain_coordinator is not None:
        _drain_coordinator.restore_signal_handlers()
    _drain_coordinator = DrainCoordinator()
