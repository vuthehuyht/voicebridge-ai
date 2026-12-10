"""Unit tests for pure transcript format renderers (app.services.transcript_formats)."""

from __future__ import annotations

import csv
import io
from datetime import UTC, datetime

from app.services.transcript_formats import (
    TranscriptMeta,
    build_master,
    format_clock,
    format_srt_time,
    format_vtt_time,
    render_csv,
    render_md,
    render_srt,
    render_txt,
    render_vtt,
)
from app.services.transcript_log import TranscriptRecord


def _sample_meta() -> TranscriptMeta:
    return TranscriptMeta(
        room_id="rm-fmt-1",
        title="Weekly Sync",
        source_lang="en-US",
        target_langs=["vi-VN", "ja-JP"],
        started_at=datetime(2026, 12, 7, 10, 0, 0, tzinfo=UTC),
        ended_at=datetime(2026, 12, 7, 10, 5, 0, tzinfo=UTC),
    )


def _sample_records() -> list[TranscriptRecord]:
    return [
        TranscriptRecord(
            segment_id="seg-1",
            seq_start=0,
            seq_end=2,
            ts=1733565600500,
            start_time_ms=0,
            end_time_ms=2800,
            source_lang="en-US",
            source_text="Hello, everyone\nWelcome",
            translations={"vi-VN": "Xin chào mọi người", "ja-JP": "皆さんこんにちは"},
        ),
        TranscriptRecord(
            segment_id="seg-2",
            seq_start=3,
            seq_end=4,
            ts=1733565665000,
            start_time_ms=3909000,
            end_time_ms=None,
            source_lang="en-US",
            source_text="=SUM(A1:A2)",
            translations={"vi-VN": "+cmd"},
        ),
    ]


def test_format_clock_and_subtitle_timestamps() -> None:
    assert format_clock(0) == "00:00"
    assert format_clock(140_000) == "02:20"
    assert format_clock(3_909_000) == "1:05:09"
    assert format_srt_time(3_723_004) == "01:02:03,004"
    assert format_vtt_time(3_723_004) == "01:02:03.004"


def test_build_master_matches_spec_and_handles_empty() -> None:
    meta = _sample_meta()
    data = build_master(meta, _sample_records())
    assert data["roomId"] == "rm-fmt-1"
    assert data["title"] == "Weekly Sync"
    assert data["sourceLang"] == "en-US"
    assert data["targetLangs"] == ["vi-VN", "ja-JP"]
    assert data["startedAt"] == "2026-12-07T10:00:00Z"
    assert data["endedAt"] == "2026-12-07T10:05:00Z"
    assert data["totalSegments"] == 2
    segs = data["segments"]
    assert isinstance(segs, list) and len(segs) == 2
    assert segs[0]["speakerName"] is None
    assert segs[0]["ts"] == 1733565600500
    assert segs[1]["endTimeMs"] == 3909000

    empty = build_master(meta, [])
    assert empty["totalSegments"] == 0
    assert empty["segments"] == []


def test_build_master_defaults_missing_start_and_end_time_ms() -> None:
    rec = TranscriptRecord(
        segment_id="seg-legacy",
        seq_start=1,
        seq_end=1,
        ts=1000,
        start_time_ms=None,
        end_time_ms=None,
        source_lang="en-US",
        source_text="Legacy",
        translations={},
    )
    data = build_master(_sample_meta(), [rec])
    segs = data["segments"]
    assert isinstance(segs, list)
    assert segs[0]["startTimeMs"] == 0
    assert segs[0]["endTimeMs"] == 0


def test_render_txt_md_srt_vtt() -> None:
    meta = _sample_meta()
    records = _sample_records()

    txt = render_txt(meta, records)
    assert "[00:00] Hello, everyone\nWelcome" in txt
    assert "  vi-VN: Xin chào mọi người" in txt
    assert "[1:05:09] =SUM(A1:A2)" in txt
    assert "  ja-JP: =SUM(A1:A2)" in txt

    md = render_md(meta, records)
    assert md.startswith("# Weekly Sync\n")
    assert "- **[00:00]** Hello, everyone\nWelcome" in md

    srt_vi = render_srt(records, "vi-VN")
    assert srt_vi.startswith("1\n00:00:00,000 --> 00:00:02,800\nXin chào mọi người\n")
    assert render_srt(records, "en-US").startswith(
        "1\n00:00:00,000 --> 00:00:02,800\nHello, everyone\nWelcome\n"
    )
    # Missing ja-JP translation on seg-2 falls back to sourceText
    assert "=SUM(A1:A2)" in render_srt(records, "ja-JP")

    vtt_vi = render_vtt(records, "vi-VN")
    assert vtt_vi.startswith("WEBVTT\n\n00:00:00.000 --> 00:00:02.800\nXin chào mọi người\n")

    assert render_srt([], "vi-VN") == ""
    assert render_vtt([], "vi-VN") == "WEBVTT\n\n"


def test_render_csv_has_bom_quotes_multiline_and_neutralizes_formulas() -> None:
    raw = render_csv(_sample_meta(), _sample_records())
    assert raw.startswith(b"\xef\xbb\xbf")
    rows = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"))))
    assert rows[0] == ["startTimeMs", "endTimeMs", "sourceText", "vi-VN", "ja-JP"]
    assert rows[1][2] == "Hello, everyone\nWelcome"
    assert rows[2][2] == "'=SUM(A1:A2)"
    assert rows[2][3] == "'+cmd"
    assert rows[2][4] == "'=SUM(A1:A2)"


def test_build_master_marks_only_backfilled_segments() -> None:
    import dataclasses

    records = _sample_records()
    records[1] = dataclasses.replace(records[1], backfill=True)

    segs = build_master(_sample_meta(), records)["segments"]

    assert isinstance(segs, list)
    assert "backfill" not in segs[0]
    assert segs[1]["backfill"] is True
