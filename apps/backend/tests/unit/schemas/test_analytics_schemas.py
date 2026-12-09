"""Unit tests for Session Analytics Pydantic response schemas (app.schemas.responses.analytics)."""

from datetime import UTC, datetime
from decimal import Decimal

from app.schemas.responses.analytics import (
    AnalyticsCreditBreakdown,
    AnalyticsTimelinePoint,
    LanguageDistributionItem,
    RoomAnalyticsResponse,
)


def test_room_analytics_response_serializes_camelcase_aliases() -> None:
    now = datetime(2026, 12, 11, 10, 0, tzinfo=UTC)
    resp = RoomAnalyticsResponse(
        room_id="rm-1",
        room_code="123-456",
        room_title="Q4 Townhall",
        status="ENDED",
        source_lang="vi-VN",
        target_langs=["en-US", "ja-JP"],
        started_at=now,
        ended_at=now,
        total_duration_sec=120,
        peak_listeners=15,
        avg_listeners=10.5,
        analytics_level="DETAILED_CSV",
        has_detailed_analytics=True,
        can_export_csv=True,
        can_export_pdf=False,
        credit_breakdown=AnalyticsCreditBreakdown(
            stt_credits=Decimal("11.00"),
            mt_credits=Decimal("3.50"),
            tts_credits=Decimal("4.00"),
            listener_credits=Decimal("1.50"),
            total_credits=Decimal("20.00"),
            bucket_breakdown={"promo": "20.00", "plan": "0.00", "topup": "0.00"},
            total_audio_seconds=Decimal("120.00"),
            total_listener_seconds=1260,
            total_translated_chars=1000,
            total_tts_chars=1000,
        ),
        timeline=[
            AnalyticsTimelinePoint(
                interval_index=1,
                start_time=now,
                end_time=now,
                elapsed_seconds=0,
                duration_seconds=Decimal("15.00"),
                peak_listeners=15,
                avg_listeners=12.0,
                listener_seconds=180,
                credits_deducted=Decimal("5.00"),
            )
        ],
        language_distribution=[
            LanguageDistributionItem(
                language_code="en-US",
                listener_seconds=900,
                share_percent=71.4,
            )
        ],
        intervals=[],
    )

    dumped = resp.model_dump(by_alias=True)
    assert dumped["roomId"] == "rm-1"
    assert dumped["roomCode"] == "123-456"
    assert dumped["roomTitle"] == "Q4 Townhall"
    assert dumped["analyticsLevel"] == "DETAILED_CSV"
    assert dumped["hasDetailedAnalytics"] is True
    assert dumped["canExportCsv"] is True
    assert dumped["canExportPdf"] is False
    assert dumped["creditBreakdown"]["sttCredits"] == Decimal("11.00")
    assert dumped["timeline"][0]["peakListeners"] == 15
    assert dumped["languageDistribution"][0]["sharePercent"] == 71.4
