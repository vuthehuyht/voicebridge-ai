"""Session-relative subtitle timing (spec 04 §3.2 `startTimeMs` / `endTimeMs`).

Frame `timestamp_ms` comes from the Host machine clock while `rooms.started_at` comes from
the server clock, so subtracting them directly would shift every timestamp by the Host's
clock drift (and can go negative). `SessionClock` estimates that drift per ingest session
and converts Host capture times into milliseconds since the session started.
"""

from __future__ import annotations

from datetime import UTC, datetime

FRAME_DURATION_MS = 100
# Enough to cover the longest utterance Transcribe keeps open (~60s) with headroom; older
# entries are pruned on every Final so memory stays bounded for multi-hour rooms.
MAX_TRACKED_FRAMES = 1200


class SessionClock:
    """Map Host frame timestamps onto the room's session timeline (server clock)."""

    def __init__(self, session_started_at: datetime | None) -> None:
        if session_started_at is not None and session_started_at.tzinfo is None:
            # Naive values are UTC (TIMESTAMPTZ read through a driver that drops tzinfo);
            # .timestamp() would otherwise interpret them in the server's local timezone.
            session_started_at = session_started_at.replace(tzinfo=UTC)
        self._started_at_ms = (
            int(session_started_at.timestamp() * 1000) if session_started_at is not None else None
        )
        # server_clock - host_clock; the minimum over frames filters out network delay,
        # which only ever makes a frame look later than it was captured.
        self._skew_ms: int | None = None
        self._frame_ts: dict[int, int] = {}

    @property
    def skew_ms(self) -> int | None:
        return self._skew_ms

    def observe_frame(self, *, seq_id: int, host_ts_ms: int, server_received_ms: int) -> None:
        """Record a live frame's Host capture time and refine the clock-skew estimate."""
        sample = server_received_ms - host_ts_ms
        if self._skew_ms is None or sample < self._skew_ms:
            self._skew_ms = sample
        self._frame_ts[seq_id] = host_ts_ms
        if len(self._frame_ts) > MAX_TRACKED_FRAMES:
            for stale in sorted(self._frame_ts)[: len(self._frame_ts) - MAX_TRACKED_FRAMES]:
                del self._frame_ts[stale]

    def forget_through(self, seq_id: int) -> None:
        """Drop timestamps of frames already covered by a Final segment."""
        for stale in [seq for seq in self._frame_ts if seq <= seq_id]:
            del self._frame_ts[stale]

    def offset_ms(self, host_ts_ms: int) -> int | None:
        """Milliseconds since session start for a Host capture time, clamped at 0."""
        if self._started_at_ms is None or self._skew_ms is None:
            return None
        return max(0, host_ts_ms + self._skew_ms - self._started_at_ms)

    def segment_timing(
        self, *, seq_start: int, seq_end: int, fallback_ts_ms: int
    ) -> tuple[int | None, int | None]:
        """Return `(startTimeMs, endTimeMs)` for a segment spanning `[seq_start, seq_end]`."""
        start_ts = self._frame_ts.get(seq_start, fallback_ts_ms)
        end_ts = self._frame_ts.get(seq_end, fallback_ts_ms) + FRAME_DURATION_MS
        start_ms = self.offset_ms(start_ts)
        end_ms = self.offset_ms(end_ts)
        if start_ms is not None and end_ms is not None and end_ms < start_ms:
            end_ms = start_ms
        return start_ms, end_ms
