"""Unit tests for System Admin response schemas."""

from __future__ import annotations

from datetime import UTC, datetime

from app.schemas.responses.admin import (
    AdminCogsOverviewResponse,
    AdminCreditOverviewResponse,
    AdminMarginOverviewResponse,
    AdminOperationsOverviewResponse,
    AdminOverviewResponse,
    AdminRevenueByProviderResponse,
    AdminRevenueOverviewResponse,
)


def test_admin_overview_response_serializes_camel_case_and_nullables() -> None:
    now = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)
    payload = AdminOverviewResponse(
        period="month",
        start_date=now,
        end_date=now,
        revenue=AdminRevenueOverviewResponse(
            total_usd=0.0,
            subscription_usd=0.0,
            topup_usd=0.0,
            refund_usd=0.0,
            by_provider=AdminRevenueByProviderResponse(stripe_usd=0.0, vietqr_usd=0.0),
            transaction_count=0,
        ),
        credits=AdminCreditOverviewResponse(
            granted=100.0,
            consumed=20.0,
            expired=10.0,
            net_delta=70.0,
        ),
        cogs=AdminCogsOverviewResponse(
            stt_usd=0.1,
            mt_usd=0.05,
            tts_usd=0.02,
            fanout_usd=0.01,
            summary_usd=0.03,
            total_usd=0.21,
        ),
        margin=AdminMarginOverviewResponse(
            gross_profit_usd=-0.21,
            gross_margin_pct=None,
            warning_threshold_pct=55.0,
            is_low_margin_alert=True,
        ),
        operations=AdminOperationsOverviewResponse(
            active_rooms_count=2,
            total_listeners_online=None,
            dau=3,
            mau=5,
            total_active_hosts=10,
        ),
    )

    dumped = payload.model_dump(by_alias=True)
    assert dumped["startDate"] == now
    assert dumped["endDate"] == now
    assert dumped["revenue"]["byProvider"]["stripeUsd"] == 0.0
    assert dumped["revenue"]["transactionCount"] == 0
    assert dumped["credits"]["netDelta"] == 70.0
    assert dumped["cogs"]["summaryUsd"] == 0.03
    assert dumped["margin"]["grossMarginPct"] is None
    assert dumped["margin"]["isLowMarginAlert"] is True
    assert dumped["operations"]["totalListenersOnline"] is None
    assert dumped["operations"]["totalActiveHosts"] == 10
