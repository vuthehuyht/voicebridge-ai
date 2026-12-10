"""Pure transcript format renderers for S3 export (EP08-S2, FR-306 / FR-408).

Zero I/O and zero business state: converts room metadata + committed
TranscriptRecord entries into master.json dict, .txt, .md, .srt, .vtt, and .csv.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from app.services.transcript_log import TranscriptRecord
from app.utils.time import ensure_utc

_CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


@dataclass(frozen=True)
class TranscriptMeta:
    """Room metadata snapshot required to build S3 transcript packages."""

    room_id: str
    title: str
    source_lang: str
    target_langs: list[str]
    started_at: datetime | None
    ended_at: datetime | None


def _start_ms(record: TranscriptRecord) -> int:
    return max(0, record.start_time_ms or 0)


def _end_ms(record: TranscriptRecord) -> int:
    start = _start_ms(record)
    if record.end_time_ms is None:
        return start
    return max(start, record.end_time_ms)


def _iso_utc(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    return ensure_utc(dt).strftime("%Y-%m-%dT%H:%M:%SZ")


def format_clock(ms: int) -> str:
    """Format milliseconds as `mm:ss` (< 1h) or `h:mm:ss` (>= 1h) per Spec 04 §3.2."""
    total_sec = max(0, ms) // 1000
    hours, rem = divmod(total_sec, 3600)
    minutes, seconds = divmod(rem, 60)
    if hours > 0:
        return f"{hours}:{minutes:02d}:{seconds:02d}"
    return f"{minutes:02d}:{seconds:02d}"


def _format_subtitle_time(ms: int, sep: str) -> str:
    clamped = max(0, ms)
    total_sec, millis = divmod(clamped, 1000)
    hours, rem = divmod(total_sec, 3600)
    minutes, seconds = divmod(rem, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}{sep}{millis:03d}"


def format_srt_time(ms: int) -> str:
    """Format milliseconds as SubRip timestamp `HH:MM:SS,mmm`."""
    return _format_subtitle_time(ms, ",")


def format_vtt_time(ms: int) -> str:
    """Format milliseconds as WebVTT timestamp `HH:MM:SS.mmm`."""
    return _format_subtitle_time(ms, ".")


def _text_for_lang(record: TranscriptRecord, lang: str) -> str:
    if lang == record.source_lang:
        return record.source_text
    translated = record.translations.get(lang)
    return translated if translated else record.source_text


def _neutralize_csv_cell(value: str) -> str:
    if value.startswith(_CSV_FORMULA_PREFIXES):
        return f"'{value}"
    return value


def build_master(
    meta: TranscriptMeta,
    records: Sequence[TranscriptRecord],
) -> dict[str, object]:
    """Build canonical master.json dict matching Spec 04 §3.3 (plus `ts`)."""
    return {
        "roomId": meta.room_id,
        "title": meta.title,
        "sourceLang": meta.source_lang,
        "targetLangs": list(meta.target_langs),
        "startedAt": _iso_utc(meta.started_at),
        "endedAt": _iso_utc(meta.ended_at),
        "totalSegments": len(records),
        "segments": [
            {
                "segmentId": rec.segment_id,
                "seqStart": rec.seq_start,
                "seqEnd": rec.seq_end,
                "startTimeMs": _start_ms(rec),
                "endTimeMs": _end_ms(rec),
                "ts": rec.ts,
                "speakerName": None,
                "sourceText": rec.source_text,
                "translations": dict(rec.translations),
                **({"backfill": True} if rec.backfill else {}),
            }
            for rec in records
        ],
    }


def render_txt(meta: TranscriptMeta, records: Sequence[TranscriptRecord]) -> str:
    """Render human-readable plain text transcript."""
    lines: list[str] = [
        meta.title,
        f"Room: {meta.room_id} | Source: {meta.source_lang}",
        "",
    ]
    for rec in records:
        lines.append(f"[{format_clock(_start_ms(rec))}] {rec.source_text}")
        for lang in meta.target_langs:
            lines.append(f"  {lang}: {_text_for_lang(rec, lang)}")
    return "\n".join(lines) + "\n"


def render_md(meta: TranscriptMeta, records: Sequence[TranscriptRecord]) -> str:
    """Render Markdown transcript with title and per-utterance list items."""
    lines: list[str] = [
        f"# {meta.title}",
        "",
        f"- **Room**: `{meta.room_id}`",
        f"- **Source**: `{meta.source_lang}`",
        f"- **Targets**: {', '.join(meta.target_langs)}",
        "",
    ]
    for rec in records:
        lines.append(f"- **[{format_clock(_start_ms(rec))}]** {rec.source_text}")
        for lang in meta.target_langs:
            lines.append(f"  - `{lang}`: {_text_for_lang(rec, lang)}")
    return "\n".join(lines) + "\n"


def render_srt(records: Sequence[TranscriptRecord], lang: str) -> str:
    """Render SubRip (.srt) cues for a single language."""
    if not records:
        return ""
    blocks = [
        f"{idx}\n{format_srt_time(_start_ms(rec))} --> {format_srt_time(_end_ms(rec))}\n"
        f"{_text_for_lang(rec, lang)}"
        for idx, rec in enumerate(records, start=1)
    ]
    return "\n\n".join(blocks) + "\n"


def render_vtt(records: Sequence[TranscriptRecord], lang: str) -> str:
    """Render WebVTT (.vtt) cues for a single language."""
    if not records:
        return "WEBVTT\n\n"
    blocks = [
        f"{format_vtt_time(_start_ms(rec))} --> {format_vtt_time(_end_ms(rec))}\n"
        f"{_text_for_lang(rec, lang)}"
        for rec in records
    ]
    return "WEBVTT\n\n" + "\n\n".join(blocks) + "\n"


def render_csv(meta: TranscriptMeta, records: Sequence[TranscriptRecord]) -> bytes:
    """Render UTF-8 BOM CSV with formula-injection neutralization."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(["startTimeMs", "endTimeMs", "sourceText", *meta.target_langs])
    for rec in records:
        writer.writerow(
            [
                _start_ms(rec),
                _end_ms(rec),
                _neutralize_csv_cell(rec.source_text),
                *[
                    _neutralize_csv_cell(_text_for_lang(rec, lang))
                    for lang in meta.target_langs
                ],
            ]
        )
    return ("\ufeff" + buf.getvalue()).encode("utf-8")
