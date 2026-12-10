"""Unit tests for offline-gap bookkeeping that bounds free backfill (app.ws.backfill_gaps)."""

from __future__ import annotations

import fakeredis.aioredis

from app.ws.backfill_gaps import (
    GAP_CLOCK_SLACK_FRAMES,
    MAX_FED_FRAMES_PER_GAP,
    MAX_TRACKED_GAPS,
    BackfillGap,
    BackfillGapStore,
    backfill_gaps_key,
    find_gap,
    open_session_gap,
)

NOW_MS = 10_000_000


def test_open_gap_bounds_seqs_by_offline_wall_time() -> None:
    gap = BackfillGap(from_seq=101, opened_at_ms=NOW_MS - 60_000)

    assert gap.committed_seq == 100
    # 60s offline = 600 frames (+ clock slack) starting right after the last live seq.
    assert gap.upper_seq(NOW_MS) == 100 + 600 + GAP_CLOCK_SLACK_FRAMES
    assert gap.contains(101, 700, NOW_MS)
    assert not gap.contains(101, 100 + 600 + GAP_CLOCK_SLACK_FRAMES + 1, NOW_MS)
    assert not gap.contains(100, 200, NOW_MS)


def test_close_clamps_a_seq_jump_to_the_newest_seqs_wall_time_explains() -> None:
    gap = BackfillGap(from_seq=101, opened_at_ms=NOW_MS - 10_000)

    gap.close(to_seq=1_000_000, now_ms=NOW_MS)

    allowed = 100 + GAP_CLOCK_SLACK_FRAMES
    assert gap.to_seq == 1_000_000
    assert gap.from_seq == 1_000_000 - allowed + 1
    assert gap.committed_seq == gap.from_seq - 1


def test_close_before_any_offline_frame_leaves_an_empty_gap() -> None:
    gap = BackfillGap(from_seq=101, opened_at_ms=NOW_MS - 5_000)

    gap.close(to_seq=100, now_ms=NOW_MS)

    assert gap.is_empty


def test_budget_left_counts_fed_frames() -> None:
    gap = BackfillGap(from_seq=1, opened_at_ms=0, fed_frames=MAX_FED_FRAMES_PER_GAP - 1)
    assert gap.budget_left == 1
    gap.fed_frames += 1
    assert gap.budget_left == 0


def test_open_session_gap_requires_a_previous_live_frame() -> None:
    gaps: list[BackfillGap] = []
    assert (
        open_session_gap(gaps, last_received_seq=0, last_frame_at_ms=NOW_MS, now_ms=NOW_MS) is None
    )
    assert (
        open_session_gap(gaps, last_received_seq=50, last_frame_at_ms=None, now_ms=NOW_MS) is None
    )
    assert gaps == []


def test_open_session_gap_reuses_the_open_gap_when_the_watermark_did_not_move() -> None:
    gaps: list[BackfillGap] = []
    first = open_session_gap(
        gaps, last_received_seq=50, last_frame_at_ms=NOW_MS - 30_000, now_ms=NOW_MS
    )
    assert first is not None
    first.fed_frames = 42

    again = open_session_gap(
        gaps, last_received_seq=50, last_frame_at_ms=NOW_MS - 30_000, now_ms=NOW_MS + 1_000
    )

    assert again is first
    assert len(gaps) == 1
    assert again.fed_frames == 42


def test_open_session_gap_closes_a_stale_open_gap_at_the_new_watermark() -> None:
    gaps = [BackfillGap(from_seq=51, opened_at_ms=NOW_MS - 30_000)]

    new_gap = open_session_gap(
        gaps, last_received_seq=200, last_frame_at_ms=NOW_MS - 1_000, now_ms=NOW_MS
    )

    assert new_gap is not None and new_gap.from_seq == 201
    assert gaps[0].to_seq == 200
    assert len(gaps) == 2


def test_open_session_gap_keeps_only_recent_gaps() -> None:
    gaps = [
        BackfillGap(from_seq=i * 10 + 1, opened_at_ms=0, to_seq=i * 10 + 5)
        for i in range(MAX_TRACKED_GAPS)
    ]

    open_session_gap(gaps, last_received_seq=999, last_frame_at_ms=NOW_MS, now_ms=NOW_MS)

    assert len(gaps) == MAX_TRACKED_GAPS
    assert gaps[-1].from_seq == 1000
    assert gaps[0].from_seq == 11


def test_find_gap_requires_full_containment() -> None:
    gaps = [BackfillGap(from_seq=11, opened_at_ms=0, to_seq=20)]

    assert find_gap(gaps, 11, 20, NOW_MS) is gaps[0]
    assert find_gap(gaps, 12, 15, NOW_MS) is gaps[0]
    assert find_gap(gaps, 10, 15, NOW_MS) is None
    assert find_gap(gaps, 15, 21, NOW_MS) is None


async def test_store_round_trips_gaps_with_ttl() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    store = BackfillGapStore(redis)
    gaps = [BackfillGap(from_seq=11, opened_at_ms=5, to_seq=20, committed_seq=15, fed_frames=7)]

    await store.save("rm-gap", gaps)
    loaded = await store.load("rm-gap")

    assert loaded == gaps
    assert await redis.ttl(backfill_gaps_key("rm-gap")) > 0
    await redis.aclose()


async def test_store_load_ignores_missing_or_malformed_payloads() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    store = BackfillGapStore(redis)

    assert await store.load("rm-none") == []
    await redis.set(backfill_gaps_key("rm-bad"), "not json")
    assert await store.load("rm-bad") == []
    await redis.set(backfill_gaps_key("rm-bad2"), '[{"unexpected": 1}]')
    assert await store.load("rm-bad2") == []
    await redis.aclose()


def test_backfill_gaps_key_uses_room_hash_tag() -> None:
    assert backfill_gaps_key("abc") == "room:{abc}:backfill_gaps"
