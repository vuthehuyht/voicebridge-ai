"""Unit tests for shared billing presentation helpers (app.utils.billing_display)."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest

from app.utils.billing_display import (
    BUCKET_LABELS,
    PROVIDER_LABELS,
    STATUS_LABELS,
    TRANSACTION_TYPE_LABELS,
    format_credits,
    format_date_vn,
    format_datetime_vn,
    format_usd,
    label,
)


@pytest.mark.parametrize(
    ("amount", "expected"),
    [
        (Decimal("1800.00"), "1.800 Cr"),
        (Decimal("1050.50"), "1.050,5 Cr"),
        (Decimal("0"), "0 Cr"),
        (Decimal("1234567.891"), "1.234.567,89 Cr"),
        (Decimal("-25.5"), "-25,5 Cr"),
        (100, "100 Cr"),
    ],
)
def test_format_credits_matches_web_vi_vn_format(amount: Decimal | int, expected: str) -> None:
    assert format_credits(amount) == expected


@pytest.mark.parametrize(
    ("amount", "expected"),
    [
        (Decimal("19"), "$19.00"),
        (Decimal("1234.5"), "$1,234.50"),
        (Decimal("0.005"), "$0.01"),
        (Decimal("-10"), "-$10.00"),
    ],
)
def test_format_usd_matches_web_en_us_format(amount: Decimal, expected: str) -> None:
    assert format_usd(amount) == expected


def test_datetime_helpers_render_vietnam_local_time() -> None:
    moment = datetime(2026, 11, 29, 18, 13, tzinfo=UTC)
    assert format_datetime_vn(moment) == "30/11/2026 01:13 (GMT+7)"
    assert format_date_vn(moment) == "30/11/2026"
    # Naive timestamps are treated as UTC (DB values are stored in UTC).
    assert format_datetime_vn(datetime(2026, 11, 29, 6, 13)) == "29/11/2026 13:13 (GMT+7)"


def test_label_translates_known_codes_and_keeps_unknown_ones() -> None:
    assert label(TRANSACTION_TYPE_LABELS, "SUBSCRIPTION") == "Đăng ký / nâng cấp gói"
    assert label(TRANSACTION_TYPE_LABELS, "top_up") == "Mua thêm credit"
    assert label(PROVIDER_LABELS, "STRIPE") == "Thẻ quốc tế (Stripe)"
    assert label(BUCKET_LABELS, "PLAN") == "Credit của gói (theo chu kỳ)"
    assert label(STATUS_LABELS, "SUCCEEDED") == "Đã thanh toán"
    assert label(STATUS_LABELS, "EXPIRED") == "Hết hạn"
    assert label(STATUS_LABELS, "SOMETHING_NEW") == "SOMETHING_NEW"
    assert label(STATUS_LABELS, None) == "-"
