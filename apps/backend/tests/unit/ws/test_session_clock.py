"""Unit tests for SessionClock session-relative subtitle timing (spec 04 §3.2)."""

from datetime import UTC, datetime

from app.ws.session_clock import FRAME_DURATION_MS, MAX_TRACKED_FRAMES, SessionClock

STARTED_AT = datetime(2026, 11, 29, 9, 0, 0, tzinfo=UTC)
STARTED_AT_MS = int(STARTED_AT.timestamp() * 1000)


def test_offset_corrects_host_clock_running_behind_server() -> None:
    clock = SessionClock(STARTED_AT)
    # Host clock is 5 minutes behind the server; the frame was captured 90s into the session.
    host_ts = STARTED_AT_MS + 90_000 - 300_000
    clock.observe_frame(seq_id=1, host_ts_ms=host_ts, server_received_ms=STARTED_AT_MS + 90_040)

    assert clock.skew_ms == 300_040
    assert clock.offset_ms(host_ts) == 90_040


def test_skew_keeps_minimum_sample_to_filter_network_delay() -> None:
    clock = SessionClock(STARTED_AT)
    clock.observe_frame(seq_id=1, host_ts_ms=1_000, server_received_ms=1_250)  # 250ms late
    clock.observe_frame(seq_id=2, host_ts_ms=1_100, server_received_ms=1_130)  # 30ms late
    clock.observe_frame(seq_id=3, host_ts_ms=1_200, server_received_ms=1_900)  # replayed

    assert clock.skew_ms == 30


def test_frame_without_receive_time_records_timestamp_but_not_skew() -> None:
    clock = SessionClock(STARTED_AT)
    clock.observe_frame(seq_id=1, host_ts_ms=STARTED_AT_MS + 500, server_received_ms=None)

    assert clock.skew_ms is None
    clock.observe_frame(
        seq_id=2, host_ts_ms=STARTED_AT_MS + 600, server_received_ms=STARTED_AT_MS + 600
    )
    start_ms, _ = clock.segment_timing(seq_start=1, seq_end=2, fallback_ts_ms=0)
    assert clock.skew_ms == 0
    assert start_ms == 500


def test_offset_is_none_without_session_start_or_frames() -> None:
    assert SessionClock(None).offset_ms(123) is None
    assert SessionClock(STARTED_AT).offset_ms(123) is None


def test_offset_clamps_negative_values_to_zero() -> None:
    clock = SessionClock(STARTED_AT)
    clock.observe_frame(seq_id=1, host_ts_ms=0, server_received_ms=STARTED_AT_MS)

    assert clock.offset_ms(-5_000) == 0


def test_segment_timing_uses_first_and_last_frame_of_the_segment() -> None:
    clock = SessionClock(STARTED_AT)
    for seq in range(1, 31):
        clock.observe_frame(
            seq_id=seq,
            host_ts_ms=STARTED_AT_MS + seq * 100,
            server_received_ms=STARTED_AT_MS + seq * 100,
        )

    start_ms, end_ms = clock.segment_timing(seq_start=10, seq_end=30, fallback_ts_ms=0)

    assert start_ms == 1_000
    assert end_ms == 3_000 + FRAME_DURATION_MS


def test_segment_timing_falls_back_to_segment_timestamp_for_unknown_frames() -> None:
    clock = SessionClock(STARTED_AT)
    clock.observe_frame(seq_id=1, host_ts_ms=STARTED_AT_MS, server_received_ms=STARTED_AT_MS)
    clock.forget_through(1)

    start_ms, end_ms = clock.segment_timing(
        seq_start=1, seq_end=1, fallback_ts_ms=STARTED_AT_MS + 4_000
    )

    assert start_ms == 4_000
    assert end_ms == 4_000 + FRAME_DURATION_MS


def test_tracked_frames_stay_bounded() -> None:
    clock = SessionClock(STARTED_AT)
    for seq in range(1, MAX_TRACKED_FRAMES + 51):
        ts = STARTED_AT_MS + seq * 100
        clock.observe_frame(seq_id=seq, host_ts_ms=ts, server_received_ms=ts)

    fallback = STARTED_AT_MS + 999_999
    evicted_start, _ = clock.segment_timing(seq_start=1, seq_end=1, fallback_ts_ms=fallback)
    kept_start, _ = clock.segment_timing(
        seq_start=MAX_TRACKED_FRAMES + 50, seq_end=MAX_TRACKED_FRAMES + 50, fallback_ts_ms=fallback
    )
    # The oldest frames were evicted, so only they fall back to the segment timestamp.
    assert evicted_start == 999_999
    assert kept_start == (MAX_TRACKED_FRAMES + 50) * 100


def test_naive_session_start_is_treated_as_utc() -> None:
    clock = SessionClock(STARTED_AT.replace(tzinfo=None))
    clock.observe_frame(seq_id=1, host_ts_ms=0, server_received_ms=STARTED_AT_MS + 5_000)

    assert clock.offset_ms(0) == 5_000
