"""Persisted offline gaps that bound free backfill transcription (spec 03 §2.6.4, §2.6.6).

Backfill audio is never metered, so the server must not trust the client's declared range.
A gap is the run of seqs the Host captured while its ingest socket was down: it starts right
after the last live frame (`last_received_seq + 1`) and ends right before the first live frame
of the next ingest session. The client numbers every captured 100ms frame (speech or not), so
a gap's seq span can never honestly exceed the wall time it was offline; wider claims are
clamped to their newest seqs. Each gap also caps how many frames may be fed to STT and
remembers the highest seq already finalized, so reconnecting cannot re-transcribe the same
audio or open fresh free budget.
"""

from __future__ import annotations

import json
import logging
import math
from dataclasses import asdict, dataclass

import redis.asyncio as aioredis
from redis.exceptions import RedisError

from app.ws.session_clock import FRAME_DURATION_MS

logger = logging.getLogger(__name__)

# 3 minutes of buffered speech at 100ms/frame (client ring buffer capacity).
MAX_BACKFILL_FRAMES = 1800
# Tolerance at the gap edges for capture jitter and timer drift between Host and server.
GAP_CLOCK_SLACK_FRAMES = 20
# Frames re-sent after a mid-backfill drop: fed to STT before the drop but never finalized.
RESEND_SLACK_FRAMES = 300
MAX_FED_FRAMES_PER_GAP = MAX_BACKFILL_FRAMES + RESEND_SLACK_FRAMES
MAX_TRACKED_GAPS = 5
BACKFILL_GAPS_TTL_SECONDS = 12 * 3600


def backfill_gaps_key(room_id: str) -> str:
    """Redis key (room hash tag) holding the JSON list of recent offline gaps."""
    return f"room:{{{room_id}}}:backfill_gaps"


def _elapsed_frames(opened_at_ms: int, now_ms: int) -> int:
    return math.ceil(max(0, now_ms - opened_at_ms) / FRAME_DURATION_MS) + GAP_CLOCK_SLACK_FRAMES


@dataclass(slots=True)
class BackfillGap:
    """One offline window; `to_seq is None` while no live frame has closed it yet."""

    from_seq: int
    opened_at_ms: int
    to_seq: int | None = None
    committed_seq: int = 0
    fed_frames: int = 0

    def __post_init__(self) -> None:
        self.committed_seq = max(self.committed_seq, self.from_seq - 1)

    def upper_seq(self, now_ms: int) -> int:
        """Highest seq a backfill frame may carry in this gap right now."""
        if self.to_seq is not None:
            return self.to_seq
        return self.from_seq + _elapsed_frames(self.opened_at_ms, now_ms) - 1

    def close(self, to_seq: int, now_ms: int) -> None:
        """End the gap before the first live seq, keeping only seqs wall time can explain."""
        self.to_seq = to_seq
        allowed = _elapsed_frames(self.opened_at_ms, now_ms)
        if to_seq - self.from_seq + 1 > allowed:
            self.from_seq = to_seq - allowed + 1
            self.committed_seq = max(self.committed_seq, self.from_seq - 1)

    @property
    def is_empty(self) -> bool:
        return self.to_seq is not None and self.to_seq < self.from_seq

    def contains(self, from_seq: int, to_seq: int, now_ms: int) -> bool:
        return self.from_seq <= from_seq <= to_seq <= self.upper_seq(now_ms)

    @property
    def budget_left(self) -> int:
        return max(0, MAX_FED_FRAMES_PER_GAP - self.fed_frames)


class BackfillGapStore:
    """Load/save the room's recent gaps; only the ingest lock owner writes, so no CAS needed."""

    def __init__(self, redis_client: aioredis.Redis) -> None:
        self._redis = redis_client

    async def load(self, room_id: str) -> list[BackfillGap]:
        try:
            raw = await self._redis.get(backfill_gaps_key(room_id))
        except RedisError as exc:
            logger.warning("Failed to load backfill gaps for room %s: %s", room_id, exc)
            return []
        if not raw:
            return []
        try:
            items = json.loads(raw)
            return [BackfillGap(**item) for item in items if isinstance(item, dict)]
        except (TypeError, ValueError) as exc:
            logger.warning("Discarding malformed backfill gaps for room %s: %s", room_id, exc)
            return []

    async def save(self, room_id: str, gaps: list[BackfillGap]) -> None:
        payload = json.dumps([asdict(gap) for gap in gaps[-MAX_TRACKED_GAPS:]])
        try:
            await self._redis.set(backfill_gaps_key(room_id), payload, ex=BACKFILL_GAPS_TTL_SECONDS)
        except RedisError as exc:
            logger.warning("Failed to save backfill gaps for room %s: %s", room_id, exc)


def open_session_gap(
    gaps: list[BackfillGap],
    *,
    last_received_seq: int,
    last_frame_at_ms: int | None,
    now_ms: int,
) -> BackfillGap | None:
    """Record the offline window that ends with this new ingest session; return it if open.

    An open gap left by an earlier session that never got a live frame is reused when the
    watermark has not moved, and closed at the watermark otherwise (that session crashed
    before persisting its first live seq).
    """
    if last_received_seq <= 0 or last_frame_at_ms is None:
        return None
    next_seq = last_received_seq + 1
    for gap in gaps:
        if gap.to_seq is None and gap.from_seq != next_seq:
            gap.close(last_received_seq, now_ms)
    gaps[:] = [gap for gap in gaps if not gap.is_empty]
    for gap in gaps:
        if gap.to_seq is None and gap.from_seq == next_seq:
            return gap
    gap = BackfillGap(from_seq=next_seq, opened_at_ms=last_frame_at_ms)
    gaps.append(gap)
    del gaps[:-MAX_TRACKED_GAPS]
    return gap


def find_gap(
    gaps: list[BackfillGap], from_seq: int, to_seq: int, now_ms: int
) -> BackfillGap | None:
    """Return the gap fully containing `[from_seq, to_seq]`, if any."""
    for gap in gaps:
        if gap.contains(from_seq, to_seq, now_ms):
            return gap
    return None
