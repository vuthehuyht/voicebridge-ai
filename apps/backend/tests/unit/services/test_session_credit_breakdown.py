"""Unit tests for shared session credit aggregation helper."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from app.core.config import BillingConfig
from app.models.room import UsageLedger
from app.services.session_credit_breakdown import aggregate_session_credits


def test_aggregate_session_credits_empty_ledgers() -> None:
    agg = aggregate_session_credits([])
    assert agg.total_audio_seconds == Decimal("0.00")
    assert agg.total_listener_seconds == 0
    assert agg.total_translated_chars == 0
    assert agg.total_tts_chars == 0
    assert agg.stt_credits == Decimal("0.00")
    assert agg.mt_credits == Decimal("0.00")
    assert agg.tts_credits == Decimal("0.00")
    assert agg.listener_credits == Decimal("0.00")
    assert agg.total_credits == Decimal("0.00")
    assert agg.bucket_breakdown == {"promo": "0.00", "plan": "0.00", "topup": "0.00"}
    assert agg.intervals == []


def test_aggregate_session_credits_sums_components_and_buckets() -> None:
    t0 = datetime(2026, 12, 11, 10, 0, tzinfo=UTC)
    ledgers = [
        UsageLedger(
            room_id="rm-agg",
            interval_index=1,
            start_time=t0,
            end_time=t0 + timedelta(seconds=15),
            duration_seconds=Decimal("15.00"),
            audio_seconds=Decimal("30.00"),
            listener_seconds=3000,
            mt_character_count=1000,
            tts_character_count=500,
            total_cost=Decimal("0.010000"),
            credits_deducted=Decimal("8.50"),
            deducted_breakdown={"promo": "5.00", "plan": "3.50", "topup": "0.00"},
        ),
        UsageLedger(
            room_id="rm-agg",
            interval_index=2,
            start_time=t0 + timedelta(seconds=15),
            end_time=t0 + timedelta(seconds=30),
            duration_seconds=Decimal("15.00"),
            audio_seconds=Decimal("30.00"),
            listener_seconds=3000,
            mt_character_count=1000,
            tts_character_count=500,
            total_cost=Decimal("0.010000"),
            credits_deducted=Decimal("8.50"),
            deducted_breakdown={"promo": "0.00", "plan": "6.50", "topup": "2.00"},
        ),
    ]
    pricing = BillingConfig(
        stt_credits_per_min=Decimal("5.50"),
        mt_credits_per_1k_chars=Decimal("3.50"),
        tts_credits_per_1k_chars=Decimal("4.00"),
        listener_credits_per_100_min=Decimal("0.50"),
    )

    agg = aggregate_session_credits(ledgers, pricing=pricing)
    assert agg.total_audio_seconds == Decimal("60.00")
    assert agg.total_listener_seconds == 6000
    assert agg.total_translated_chars == 2000
    assert agg.total_tts_chars == 1000
    assert agg.stt_credits == Decimal("17.00")
    assert agg.mt_credits == Decimal("0.00")
    assert agg.tts_credits == Decimal("0.00")
    assert agg.listener_credits == Decimal("0.00")
    assert agg.total_credits == Decimal("17.00")
    assert agg.bucket_breakdown == {"promo": "5.00", "plan": "10.00", "topup": "2.00"}
    assert len(agg.intervals) == 2
