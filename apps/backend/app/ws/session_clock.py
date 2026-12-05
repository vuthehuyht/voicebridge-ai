"""Session-relative subtitle timing (spec 04 §3.2 `startTimeMs` / `endTimeMs`).

Frame `timestamp_ms` comes from the Host machine clock while `rooms.started_at` comes from
the server clock, so subtracting them directly would shift every timestamp by the Host's
clock drift (and can go negative). `SessionClock` estimates that drift per ingest session
and converts Host capture times into milliseconds since the session started.
"""

from __future__ import annotations

from collections import deque
from datetime import datetime

from app.utils.time import ensure_utc

FRAME_DURATION_MS = 100
# Enough to cover the longest utterance Transcribe keeps open (~60s) with headroom; older
# entries are pruned on every Final so memory stays bounded for multi-hour rooms.
MAX_TRACKED_FRAMES = 1200
# Sliding window for skew samples so a single transient outlier self-heals instead of
# poisoning the session permanently.
SKEW_WINDOW_SIZE = 60
# Reject absurd future timestamps (e.g. forged >24h ahead of server clock) even on frame 1.
MAX_FUTURE_SKEW_MS = 86_400_000
# Reject sudden >60s forward/backward jumps in host_ts_ms relative to the established skew.
MAX_SKEW_JUMP_MS = 60_000
# Re-anchor skew after this many consecutive skew jumps (delayed initial frame or NTP step).
JUMP_REANCHOR_THRESHOLD = 3


class SessionClock:
    """Map Host frame timestamps onto the room's session timeline (server clock)."""

    def __init__(self, session_started_at: datetime | None) -> None:
        self._started_at_ms = (
            int(ensure_utc(session_started_at).timestamp() * 1000)
            if session_started_at is not None
            else None
        )
        # server_clock - host_clock; the minimum over recent valid frames filters out network
        # delay, which only ever makes a frame look later than it was captured.
        self._skew_samples: deque[int] = deque(maxlen=SKEW_WINDOW_SIZE)
        self._pending_jump_samples: list[int] = []
        self._frame_ts: dict[int, int] = {}

    @property
    def skew_ms(self) -> int | None:
        return min(self._skew_samples) if self._skew_samples else None

    def observe_frame(
        self, *, seq_id: int, host_ts_ms: int, server_received_ms: int | None
    ) -> None:
        """Record a frame's Host capture time and refine the clock-skew estimate.

        `server_received_ms=None` (a replayed frame whose arrival time is unknown) records
        the capture time only: guessing "now" would inflate the skew by the frame's age.
        """
        rejected_outlier = False
        if server_received_ms is not None:
            sample = server_received_ms - host_ts_ms
            current_skew = self.skew_ms
            if sample < -MAX_FUTURE_SKEW_MS:
                rejected_outlier = True
            elif current_skew is not None and abs(sample - current_skew) > MAX_SKEW_JUMP_MS:
                self._pending_jump_samples.append(sample)
                if len(self._pending_jump_samples) >= JUMP_REANCHOR_THRESHOLD:
                    self._skew_samples.clear()
                    self._skew_samples.extend(self._pending_jump_samples)
                    self._pending_jump_samples.clear()
                else:
                    rejected_outlier = True
            else:
                self._pending_jump_samples.clear()
                self._skew_samples.append(sample)

        if not rejected_outlier:
            self._frame_ts[seq_id] = host_ts_ms
        elif server_received_ms is not None and self.skew_ms is not None:
            # Anchor rejected outlier frames to the server receive time so timing stays monotonic.
            self._frame_ts[seq_id] = server_received_ms - self.skew_ms

        if len(self._frame_ts) > MAX_TRACKED_FRAMES:
            for stale in sorted(self._frame_ts)[: len(self._frame_ts) - MAX_TRACKED_FRAMES]:
                del self._frame_ts[stale]

    def forget_through(self, seq_id: int) -> None:
        """Drop timestamps of frames already covered by a Final segment."""
        for stale in [seq for seq in self._frame_ts if seq <= seq_id]:
            del self._frame_ts[stale]

    def offset_ms(self, host_ts_ms: int) -> int | None:
        """Milliseconds since session start for a Host capture time, clamped at 0."""
        skew = self.skew_ms
        if self._started_at_ms is None or skew is None:
            return None
        return max(0, host_ts_ms + skew - self._started_at_ms)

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
