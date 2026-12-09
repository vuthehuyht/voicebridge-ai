"""Unit tests for AnalyticsPdfService (app.services.analytics_pdf_service)."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from app.schemas.responses.analytics import (
    AnalyticsCreditBreakdown,
    AnalyticsTimelinePoint,
    LanguageDistributionItem,
    RoomAnalyticsResponse,
)
from app.services.analytics_pdf_service import AnalyticsPdfService


def _sample_analytics(*, with_series: bool) -> RoomAnalyticsResponse:
    now = datetime(2026, 12, 11, 10, 0, tzinfo=UTC)
    timeline = (
        [
            AnalyticsTimelinePoint(
                interval_index=i,
                start_time=now + timedelta(seconds=15 * (i - 1)),
                end_time=now + timedelta(seconds=15 * i),
                elapsed_seconds=15 * (i - 1),
                duration_seconds=Decimal("15.00"),
                peak_listeners=i * 4,
                avg_listeners=float(i * 3),
                listener_seconds=i * 45,
                credits_deducted=Decimal("2.50"),
            )
            for i in range(1, 5)
        ]
        if with_series
        else []
    )
    langs = (
        [
            LanguageDistributionItem(
                language_code="en-US", listener_seconds=300, share_percent=66.7
            ),
            LanguageDistributionItem(
                language_code="ja-JP", listener_seconds=150, share_percent=33.3
            ),
        ]
        if with_series
        else []
    )
    return RoomAnalyticsResponse(
        room_id="rm-pdf-1",
        room_code="888-999",
        room_title="Hội nghị Tổng kết Quý IV — Tiếng Việt Unicode",
        status="ENDED",
        source_lang="vi-VN",
        target_langs=["en-US", "ja-JP"],
        started_at=now,
        ended_at=now + timedelta(minutes=2),
        total_duration_sec=120,
        peak_listeners=16 if with_series else 0,
        avg_listeners=9.0 if with_series else 0.0,
        analytics_level="DETAILED_PDF",
        has_detailed_analytics=True,
        can_export_csv=True,
        can_export_pdf=True,
        credit_breakdown=AnalyticsCreditBreakdown(
            stt_credits=Decimal("11.00"),
            mt_credits=Decimal("3.50"),
            tts_credits=Decimal("4.00"),
            listener_credits=Decimal("0.20"),
            total_credits=Decimal("18.70"),
            bucket_breakdown={"promo": "10.00", "plan": "8.70", "topup": "0.00"},
            total_audio_seconds=Decimal("120.00"),
            total_listener_seconds=450 if with_series else 0,
            total_translated_chars=1000,
            total_tts_chars=1000,
        ),
        timeline=timeline,
        language_distribution=langs,
        intervals=[],
    )


def test_render_analytics_pdf_with_series_and_vietnamese_title() -> None:
    pdf_bytes = AnalyticsPdfService().render_pdf(_sample_analytics(with_series=True))
    assert pdf_bytes.startswith(b"%PDF-")
    assert len(pdf_bytes) > 2000


def test_render_analytics_pdf_empty_series() -> None:
    pdf_bytes = AnalyticsPdfService().render_pdf(_sample_analytics(with_series=False))
    assert pdf_bytes.startswith(b"%PDF-")
    assert len(pdf_bytes) > 1000


def test_render_analytics_pdf_handles_long_title_many_languages_and_long_timeline() -> None:
    from app.services.analytics_pdf_service import _AnalyticsPdf, _downsample_timeline, _fit_text

    now = datetime(2026, 12, 11, 10, 0, tzinfo=UTC)
    base = _sample_analytics(with_series=True)
    long_timeline = [
        AnalyticsTimelinePoint(
            interval_index=i,
            start_time=now + timedelta(seconds=15 * (i - 1)),
            end_time=now + timedelta(seconds=15 * i),
            elapsed_seconds=15 * (i - 1),
            duration_seconds=Decimal("15.00"),
            peak_listeners=(i % 17) + 1,
            avg_listeners=5.0,
            listener_seconds=75,
            credits_deducted=Decimal("1.00"),
        )
        for i in range(1, 201)
    ]
    many_langs = [
        LanguageDistributionItem(
            language_code=f"lang-{i:02d}", listener_seconds=100 - i, share_percent=10.0
        )
        for i in range(10)
    ]
    heavy = base.model_copy(
        update={
            "room_title": "Very Long Conference Title " * 10,
            "target_langs": [f"lang-{i:02d}" for i in range(10)],
            "timeline": long_timeline,
            "language_distribution": many_langs,
        }
    )

    pdf_bytes = AnalyticsPdfService().render_pdf(heavy)
    assert pdf_bytes.startswith(b"%PDF-")

    assert len(_downsample_timeline(long_timeline, max_bars=60)) == 60
    pdf_doc = _AnalyticsPdf()
    pdf_doc.add_page()
    pdf_doc.font(8.5)
    fitted = _fit_text(pdf_doc, "A" * 200, 40.0)
    assert fitted.endswith("...")
    assert pdf_doc.get_string_width(fitted) <= 40.0


def test_render_analytics_pdf_handles_cjk_thai_emoji_and_singular_remaining() -> None:
    base = _sample_analytics(with_series=True)
    nine_langs = [
        LanguageDistributionItem(
            language_code=f"lang-{i:02d}", listener_seconds=100 - i, share_percent=11.1
        )
        for i in range(9)
    ]
    tricky = base.model_copy(
        update={
            "room_title": "会議 สรุปประชุม 🚀✨",
            "language_distribution": nine_langs,
        }
    )
    pdf_bytes = AnalyticsPdfService().render_pdf(tricky)
    assert pdf_bytes.startswith(b"%PDF-")
