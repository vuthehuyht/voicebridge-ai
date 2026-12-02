"""Unit tests for datetime normalization helpers (app.utils.time)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone

from app.utils.time import ensure_utc


def test_ensure_utc_treats_naive_values_as_utc() -> None:
    naive = datetime(2026, 1, 2, 3, 4, 5)

    result = ensure_utc(naive)

    assert result == datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
    assert result.tzinfo is UTC


def test_ensure_utc_converts_aware_values_to_utc() -> None:
    gmt7 = timezone(timedelta(hours=7))
    aware = datetime(2026, 1, 2, 10, 0, tzinfo=gmt7)

    result = ensure_utc(aware)

    assert result == aware
    assert result.utcoffset() == timedelta(0)
    assert result.hour == 3
