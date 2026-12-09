"""Shared per-session credit aggregation helper used by WalletService and RoomAnalyticsService."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from app.core.config import BillingConfig, get_settings
from app.models.room import UsageLedger
from app.schemas.responses.wallet import SessionIntervalItem
from app.utils.credits import TWO_DP, ZERO_CREDITS

_BUCKET_KEYS = ("promo", "plan", "topup")


@dataclass(frozen=True, slots=True)
class AggregatedSessionCredits:
    """Aggregated four-component credit breakdown and interval rows for one room."""

    total_audio_seconds: Decimal
    total_listener_seconds: int
    total_translated_chars: int
    total_tts_chars: int
    stt_credits: Decimal
    mt_credits: Decimal
    tts_credits: Decimal
    listener_credits: Decimal
    total_credits: Decimal
    bucket_breakdown: dict[str, str]
    intervals: list[SessionIntervalItem]


def aggregate_session_credits(
    ledgers: Sequence[UsageLedger],
    *,
    pricing: BillingConfig | None = None,
) -> AggregatedSessionCredits:
    """Aggregate UsageLedger rows into 4-component credits, 3-bucket totals, and interval items."""
    cfg = pricing or get_settings().billing

    total_audio_sec = ZERO_CREDITS
    total_listener_sec = 0
    total_mt_chars = 0
    total_tts_chars = 0
    total_credits = ZERO_CREDITS
    bucket_totals = dict.fromkeys(_BUCKET_KEYS, ZERO_CREDITS)
    intervals: list[SessionIntervalItem] = []

    for row in ledgers:
        total_audio_sec += Decimal(row.audio_seconds)
        total_listener_sec += int(row.listener_seconds)
        total_mt_chars += int(row.mt_character_count)
        total_tts_chars += int(row.tts_character_count)
        total_credits += Decimal(row.credits_deducted)

        bd = row.deducted_breakdown or {}
        for key in _BUCKET_KEYS:
            if key in bd:
                bucket_totals[key] += Decimal(str(bd[key]))

        intervals.append(
            SessionIntervalItem(
                interval_index=row.interval_index,
                start_time=row.start_time,
                end_time=row.end_time,
                duration_seconds=Decimal(row.duration_seconds).quantize(TWO_DP),
                audio_seconds=Decimal(row.audio_seconds).quantize(TWO_DP),
                listener_seconds=row.listener_seconds,
                mt_character_count=row.mt_character_count,
                tts_character_count=row.tts_character_count,
                credits_deducted=Decimal(row.credits_deducted).quantize(TWO_DP),
                deducted_breakdown=dict(bd),
            )
        )

    stt_credits = ((total_audio_sec / Decimal("60")) * cfg.stt_credits_per_min).quantize(
        TWO_DP, rounding=ROUND_HALF_UP
    )
    mt_credits = (
        (Decimal(total_mt_chars) / Decimal("1000")) * cfg.mt_credits_per_1k_chars
    ).quantize(TWO_DP, rounding=ROUND_HALF_UP)
    tts_credits = (
        (Decimal(total_tts_chars) / Decimal("1000")) * cfg.tts_credits_per_1k_chars
    ).quantize(TWO_DP, rounding=ROUND_HALF_UP)
    listener_credits = (
        (Decimal(total_listener_sec) / Decimal("6000")) * cfg.listener_credits_per_100_min
    ).quantize(TWO_DP, rounding=ROUND_HALF_UP)

    return AggregatedSessionCredits(
        total_audio_seconds=total_audio_sec.quantize(TWO_DP, rounding=ROUND_HALF_UP),
        total_listener_seconds=total_listener_sec,
        total_translated_chars=total_mt_chars,
        total_tts_chars=total_tts_chars,
        stt_credits=stt_credits,
        mt_credits=mt_credits,
        tts_credits=tts_credits,
        listener_credits=listener_credits,
        total_credits=total_credits.quantize(TWO_DP, rounding=ROUND_HALF_UP),
        bucket_breakdown={k: f"{v:.2f}" for k, v in bucket_totals.items()},
        intervals=intervals,
    )
