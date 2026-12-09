"""Room Session Analytics, CSV Export, and PDF Report Service (FR-408, EP08-S4)."""

from __future__ import annotations

import asyncio
import csv
import io
import math
import re
from collections.abc import Sequence
from decimal import Decimal

from app.core.exceptions import RoomNotFoundException
from app.models.room import Room, UsageLedger
from app.repositories.wallet_repository import WalletRepository
from app.schemas.entitlements import AnalyticsLevel
from app.schemas.responses.analytics import (
    AnalyticsCreditBreakdown,
    AnalyticsTimelinePoint,
    LanguageDistributionItem,
    RoomAnalyticsResponse,
)
from app.services.analytics_pdf_service import AnalyticsPdfService
from app.services.entitlement_guard import EntitlementGuard
from app.services.session_credit_breakdown import aggregate_session_credits
from app.utils.credits import TWO_DP
from app.utils.time import ensure_utc

_CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _safe_room_slug(room_id: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "_", room_id)


def _neutralize_csv_cell(value: str) -> str:
    if value.startswith(_CSV_FORMULA_PREFIXES):
        return f"'{value}"
    return value


def _row_peak_listeners(row: UsageLedger) -> int:
    if row.peak_listeners > 0:
        return int(row.peak_listeners)
    if row.listener_seconds > 0:
        # Fallback for legacy rows recorded before peak_listeners existed.
        dur = max(1.0, float(row.duration_seconds))
        return math.ceil(row.listener_seconds / dur)
    return 0


def _build_timeline_and_languages(
    room: Room,
    ledgers: Sequence[UsageLedger],
) -> tuple[list[AnalyticsTimelinePoint], list[LanguageDistributionItem], int]:
    timeline: list[AnalyticsTimelinePoint] = []
    lang_totals: dict[str, int] = {}
    overall_peak = 0

    anchor_dt = (
        ensure_utc(room.started_at)
        if room.started_at is not None
        else (ensure_utc(ledgers[0].start_time) if ledgers else None)
    )

    for row in ledgers:
        row_peak = _row_peak_listeners(row)
        overall_peak = max(overall_peak, row_peak)

        dur_float = float(row.duration_seconds)
        avg_row = round(row.listener_seconds / dur_float, 1) if dur_float > 0 else 0.0
        elapsed = (
            max(0, int((ensure_utc(row.start_time) - anchor_dt).total_seconds()))
            if anchor_dt is not None
            else 0
        )

        timeline.append(
            AnalyticsTimelinePoint(
                interval_index=row.interval_index,
                start_time=row.start_time,
                end_time=row.end_time,
                elapsed_seconds=elapsed,
                duration_seconds=Decimal(row.duration_seconds).quantize(TWO_DP),
                peak_listeners=row_peak,
                avg_listeners=avg_row,
                listener_seconds=row.listener_seconds,
                credits_deducted=Decimal(row.credits_deducted).quantize(TWO_DP),
            )
        )

        for lang, secs in (row.language_listener_seconds or {}).items():
            if lang and int(secs) > 0:
                lang_totals[lang] = lang_totals.get(lang, 0) + int(secs)

    total_lang_sec = sum(lang_totals.values())
    language_distribution = [
        LanguageDistributionItem(
            language_code=lang,
            listener_seconds=secs,
            share_percent=round((secs / total_lang_sec) * 100.0, 1) if total_lang_sec > 0 else 0.0,
        )
        for lang, secs in sorted(lang_totals.items(), key=lambda item: (-item[1], item[0]))
    ]
    return timeline, language_distribution, overall_peak


def _render_analytics_csv_bytes(analytics: RoomAnalyticsResponse) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)

    writer.writerow(["Section", "Metric", "Value"])
    writer.writerow(["Summary", "Room ID", _neutralize_csv_cell(analytics.room_id)])
    writer.writerow(["Summary", "Room Code", _neutralize_csv_cell(analytics.room_code or "")])
    writer.writerow(["Summary", "Room Title", _neutralize_csv_cell(analytics.room_title)])
    writer.writerow(["Summary", "Status", _neutralize_csv_cell(analytics.status)])
    writer.writerow(["Summary", "Total Duration (sec)", analytics.total_duration_sec])
    writer.writerow(["Summary", "Peak Listeners", analytics.peak_listeners])
    writer.writerow(["Summary", "Average Listeners", f"{analytics.avg_listeners:.1f}"])
    writer.writerow(["Summary", "Total Credits", str(analytics.credit_breakdown.total_credits)])
    writer.writerow(["Summary", "STT Credits", str(analytics.credit_breakdown.stt_credits)])
    writer.writerow(["Summary", "MT Credits", str(analytics.credit_breakdown.mt_credits)])
    writer.writerow(["Summary", "TTS Credits", str(analytics.credit_breakdown.tts_credits)])
    writer.writerow(
        ["Summary", "Listener Credits", str(analytics.credit_breakdown.listener_credits)]
    )
    buckets = analytics.credit_breakdown.bucket_breakdown
    writer.writerow(["Summary", "Promo Credits", buckets.get("promo", "0.00")])
    writer.writerow(["Summary", "Plan Credits", buckets.get("plan", "0.00")])
    writer.writerow(["Summary", "Top-up Credits", buckets.get("topup", "0.00")])

    writer.writerow([])
    writer.writerow(["Language Code", "Listener Seconds", "Share (%)"])
    for item in analytics.language_distribution:
        writer.writerow(
            [
                _neutralize_csv_cell(item.language_code),
                item.listener_seconds,
                f"{item.share_percent:.1f}",
            ]
        )

    writer.writerow([])
    writer.writerow(
        [
            "Interval Index",
            "Start Time",
            "End Time",
            "Elapsed Seconds",
            "Duration Seconds",
            "Peak Listeners",
            "Avg Listeners",
            "Listener Seconds",
            "Credits Deducted",
        ]
    )
    for point in analytics.timeline:
        writer.writerow(
            [
                point.interval_index,
                point.start_time.isoformat(),
                point.end_time.isoformat(),
                point.elapsed_seconds,
                str(point.duration_seconds),
                point.peak_listeners,
                f"{point.avg_listeners:.1f}",
                point.listener_seconds,
                str(point.credits_deducted),
            ]
        )

    return ("\ufeff" + buf.getvalue()).encode("utf-8")


class RoomAnalyticsService:
    """Computes host-facing session analytics and exports tier-gated CSV/PDF reports."""

    def __init__(
        self,
        *,
        wallet_repo: WalletRepository,
        entitlement_guard: EntitlementGuard,
    ) -> None:
        self.wallet_repo = wallet_repo
        self.entitlement_guard = entitlement_guard

    async def get_room_analytics(self, host_id: str, room_id: str) -> RoomAnalyticsResponse:
        """Aggregate room metrics and enforce tier visibility for detailed charts."""
        room = await self.wallet_repo.get_room_for_host(room_id, host_id)
        if room is None:
            raise RoomNotFoundException(f"Room '{room_id}' not found")

        resolved = await self.entitlement_guard.get_entitlements(host_id)
        level: AnalyticsLevel = resolved.entitlements.analytics_level
        has_detailed = level in ("DETAILED_CSV", "DETAILED_PDF")
        return await self._assemble_analytics(room, level=level, include_detailed=has_detailed)

    async def export_analytics_csv(self, host_id: str, room_id: str) -> tuple[bytes, str]:
        """Export full session analytics as UTF-8 BOM CSV (BUSINESS+ required)."""
        await self.entitlement_guard.require_analytics_level(host_id, "DETAILED_CSV")
        analytics = await self._load_full_analytics(host_id, room_id, level="DETAILED_CSV")
        slug = _safe_room_slug(analytics.room_code or analytics.room_id)
        return _render_analytics_csv_bytes(analytics), f"session-analytics-{slug}.csv"

    async def export_analytics_pdf(
        self,
        host_id: str,
        room_id: str,
        *,
        pdf_service: AnalyticsPdfService,
    ) -> tuple[bytes, str]:
        """Export full session analytics as a formatted PDF report (ENTERPRISE required)."""
        await self.entitlement_guard.require_analytics_level(host_id, "DETAILED_PDF")
        analytics = await self._load_full_analytics(host_id, room_id, level="DETAILED_PDF")
        pdf_bytes = await asyncio.to_thread(pdf_service.render_pdf, analytics)
        slug = _safe_room_slug(analytics.room_code or analytics.room_id)
        return pdf_bytes, f"session-analytics-{slug}.pdf"

    async def _load_full_analytics(
        self, host_id: str, room_id: str, *, level: AnalyticsLevel
    ) -> RoomAnalyticsResponse:
        room = await self.wallet_repo.get_room_for_host(room_id, host_id)
        if room is None:
            raise RoomNotFoundException(f"Room '{room_id}' not found")
        return await self._assemble_analytics(room, level=level, include_detailed=True)

    async def _assemble_analytics(
        self,
        room: Room,
        *,
        level: AnalyticsLevel,
        include_detailed: bool,
    ) -> RoomAnalyticsResponse:
        ledgers = await self.wallet_repo.list_usage_ledgers_for_room(room.id)
        agg = aggregate_session_credits(ledgers)
        timeline, lang_dist, peak_listeners = _build_timeline_and_languages(room, ledgers)

        ledger_duration = sum((float(r.duration_seconds) for r in ledgers), 0.0)
        denom = float(room.total_duration_sec) if room.total_duration_sec > 0 else ledger_duration
        avg_listeners = round(agg.total_listener_seconds / denom, 1) if denom > 0 else 0.0

        return RoomAnalyticsResponse(
            room_id=room.id,
            room_code=room.room_code,
            room_title=room.title,
            status=room.status,
            source_lang=room.source_language,
            target_langs=list(room.target_languages or []),
            started_at=room.started_at,
            ended_at=room.ended_at,
            total_duration_sec=room.total_duration_sec,
            peak_listeners=peak_listeners,
            avg_listeners=avg_listeners,
            analytics_level=level,
            has_detailed_analytics=include_detailed,
            can_export_csv=level in ("DETAILED_CSV", "DETAILED_PDF"),
            can_export_pdf=level == "DETAILED_PDF",
            credit_breakdown=AnalyticsCreditBreakdown(
                stt_credits=agg.stt_credits,
                mt_credits=agg.mt_credits,
                tts_credits=agg.tts_credits,
                listener_credits=agg.listener_credits,
                total_credits=agg.total_credits,
                bucket_breakdown=agg.bucket_breakdown,
                total_audio_seconds=agg.total_audio_seconds,
                total_listener_seconds=agg.total_listener_seconds,
                total_translated_chars=agg.total_translated_chars,
                total_tts_chars=agg.total_tts_chars,
            ),
            timeline=timeline if include_detailed else [],
            language_distribution=lang_dist if include_detailed else [],
            intervals=agg.intervals,
        )
