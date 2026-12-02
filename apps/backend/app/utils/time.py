"""Datetime normalization helpers shared by repositories, services, workers and WS handlers."""

from __future__ import annotations

from datetime import UTC, datetime


def ensure_utc(dt: datetime) -> datetime:
    """Return a UTC-aware datetime, treating naive values as UTC.

    Some drivers (e.g. SQLite in tests) drop tzinfo from TIMESTAMPTZ columns; comparing or
    calling ``.timestamp()`` on those naive values would otherwise use the host's local zone.
    """
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)
