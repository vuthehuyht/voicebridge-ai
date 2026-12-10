"""Unit tests for Redis ZSET TranscriptLog."""

from __future__ import annotations

import fakeredis.aioredis
import pytest
from redis.exceptions import RedisError

from app.services.transcript_log import (
    DEFAULT_TRANSCRIPT_LOG_TTL_SECONDS,
    TranscriptLog,
    TranscriptRecord,
    legacy_live_transcripts_key,
    transcript_log_key,
)


def _record(
    segment_id: str,
    seq_start: int,
    seq_end: int,
    source_text: str,
    translations: dict[str, str] | None = None,
    ts: int = 1000,
    start_time_ms: int | None = None,
    end_time_ms: int | None = None,
) -> TranscriptRecord:
    return TranscriptRecord(
        segment_id=segment_id,
        seq_start=seq_start,
        seq_end=seq_end,
        source_lang="vi-VN",
        source_text=source_text,
        translations=translations or {},
        ts=ts,
        start_time_ms=start_time_ms,
        end_time_ms=end_time_ms,
    )


@pytest.mark.asyncio
async def test_upsert_replaces_the_same_seq_start() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    log = TranscriptLog(redis_client=redis, ttl_seconds=1200)

    await log.upsert("rm_1", _record("seg-1", 10, 12, "a", {"en-US": "A"}))
    await log.upsert("rm_1", _record("seg-1", 10, 14, "b", {"en-US": "B"}))

    records = await log.list_records("rm_1", after_seq=0, limit=10)
    assert len(records) == 1
    assert records[0].source_text == "b"
    assert records[0].translations == {"en-US": "B"}
    assert await redis.zcard(transcript_log_key("rm_1")) == 1
    await redis.aclose()


@pytest.mark.asyncio
async def test_upsert_without_legacy_skips_the_legacy_list() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    log = TranscriptLog(redis_client=redis)

    await log.upsert("rm_legacy", _record("seg-new", 50, 52, "live"))
    await log.upsert("rm_legacy", _record("seg-old", 10, 12, "backfill"), legacy=False)

    assert await redis.zcard(transcript_log_key("rm_legacy")) == 2
    assert await redis.llen(legacy_live_transcripts_key("rm_legacy")) == 1
    await redis.aclose()


@pytest.mark.asyncio
async def test_list_records_is_ordered_after_cursor_and_limited() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    log = TranscriptLog(redis_client=redis)

    for seq in (5, 1, 9, 3):
        await log.upsert("rm_ord", _record(f"seg-{seq}", seq, seq + 1, f"text-{seq}"))

    records = await log.list_records("rm_ord", after_seq=1, limit=2)
    assert [r.seq_start for r in records] == [3, 5]
    await redis.aclose()


@pytest.mark.asyncio
async def test_list_records_falls_back_to_legacy_list_when_zset_is_empty() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    log = TranscriptLog(redis_client=redis)

    legacy_key = legacy_live_transcripts_key("rm_leg")
    await redis.rpush(
        legacy_key,
        _record("seg-4", 4, 5, "four").to_json(),
        _record("seg-2", 2, 3, "two-old").to_json(),
        _record("seg-2", 2, 3, "two-new").to_json(),
        "not-valid-json",
    )

    records = await log.list_records("rm_leg", after_seq=0, limit=10)
    assert [(r.seq_start, r.source_text) for r in records] == [
        (2, "two-new"),
        (4, "four"),
    ]
    await redis.aclose()


@pytest.mark.asyncio
async def test_list_segments_formats_lang_and_missing_translation() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    log = TranscriptLog(redis_client=redis)

    await log.upsert(
        "rm_lang",
        _record("seg-1", 1, 3, "Xin chào", {"en-US": "hi"}),
    )

    en_segments = await log.list_segments("rm_lang", lang="en-US", after_seq=0, limit=10)
    assert en_segments[0]["translatedText"] == "hi"
    assert en_segments[0]["sourceText"] == "Xin chào"

    ja_segments = await log.list_segments("rm_lang", lang="ja-JP", after_seq=0, limit=10)
    assert ja_segments[0]["translatedText"] is None
    assert ja_segments[0]["sourceText"] == "Xin chào"
    await redis.aclose()


def test_to_segment_marks_replay() -> None:
    rec = _record("seg-1", 10, 12, "Xin chào", {"en-US": "Hello"}, ts=1234)
    seg = rec.to_segment("rm_1", "en-US", replay=True)

    assert seg["event"] == "SUBTITLE_SEGMENT"
    assert seg["roomId"] == "rm_1"
    assert seg["replay"] is True
    assert seg["isFinal"] is True
    assert seg["ttsAudioUrl"] is None
    assert seg["translatedText"] == "Hello"

    live_seg = rec.to_segment("rm_1", "en-US", replay=False)
    assert "replay" not in live_seg


@pytest.mark.asyncio
async def test_refresh_ttl_extends_both_keys() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    log = TranscriptLog(redis_client=redis, ttl_seconds=7200)

    await log.upsert("rm_ttl", _record("seg-1", 1, 2, "hi"))
    await redis.expire(transcript_log_key("rm_ttl"), 30)
    await redis.expire(legacy_live_transcripts_key("rm_ttl"), 30)

    await log.refresh_ttl("rm_ttl")
    await log.refresh_ttl("rm_missing")

    assert DEFAULT_TRANSCRIPT_LOG_TTL_SECONDS == 12 * 3600
    assert await redis.ttl(transcript_log_key("rm_ttl")) > 7000
    assert await redis.ttl(legacy_live_transcripts_key("rm_ttl")) > 7000
    assert await redis.exists(transcript_log_key("rm_missing")) == 0
    await redis.aclose()


@pytest.mark.asyncio
async def test_list_segments_swallows_redis_errors() -> None:
    class _BrokenRedis:
        async def zcard(self, *_args: object, **_kwargs: object) -> int:
            raise RedisError("connection reset")

    log = TranscriptLog(redis_client=_BrokenRedis())  # type: ignore[arg-type]
    assert await log.list_segments("rm_err", lang="en-US") == []


@pytest.mark.asyncio
async def test_round_trips_session_relative_timing_and_missing_timing() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    log = TranscriptLog(redis_client=redis)

    await log.upsert(
        "rm_timing",
        _record(
            "seg-1",
            1,
            3,
            "Xin chào",
            {"en-US": "Hello"},
            start_time_ms=140_000,
            end_time_ms=143_500,
        ),
    )
    await redis.zadd(
        transcript_log_key("rm_timing"),
        {'{"segmentId": "seg-2", "seqStart": 4, "seqEnd": 6, "sourceText": "Cũ", "ts": 2000}': 4},
    )

    segments = await log.list_segments("rm_timing", lang="en-US")
    assert segments[0]["startTimeMs"] == 140_000
    assert segments[0]["endTimeMs"] == 143_500
    assert segments[1]["startTimeMs"] is None
    assert segments[1]["endTimeMs"] is None
    await redis.aclose()


@pytest.mark.asyncio
async def test_read_all_pages_through_the_whole_log() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    log = TranscriptLog(redis_client=redis)

    for seq in range(2500):
        await log.upsert(
            "rm_long",
            _record(f"seg-{seq}", seq, seq, f"Line {seq}", {"vi-VN": f"Dòng {seq}"}),
        )

    records = await log.read_all("rm_long", page_size=1000)
    assert len(records) == 2500
    assert records[0].seq_start == 0
    assert records[-1].seq_start == 2499
    await redis.aclose()


@pytest.mark.asyncio
async def test_exists_and_delete_cover_both_keys() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    log = TranscriptLog(redis_client=redis)

    assert await log.exists("rm_ex") is False
    await log.upsert("rm_ex", _record("seg-1", 1, 1, "Hi", {"vi-VN": "Chào"}))
    assert await log.exists("rm_ex") is True

    await log.delete("rm_ex")
    assert await log.exists("rm_ex") is False
    assert await redis.exists(legacy_live_transcripts_key("rm_ex")) == 0
    await redis.aclose()


@pytest.mark.asyncio
async def test_read_all_zero_page_size_and_from_dict_default_source_lang() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    log = TranscriptLog(redis_client=redis)
    assert await log.read_all("rm_any", page_size=0) == []

    rec = TranscriptRecord.from_dict(
        {"seqStart": 0, "sourceText": "Hi", "ts": 100},
        default_source_lang="en-US",
    )
    assert rec is not None
    assert rec.source_lang == "en-US"
    assert rec.segment_id == "seg-0"
    await redis.aclose()


def test_backfill_flag_round_trips_and_only_appears_when_set() -> None:
    import dataclasses
    import json

    live = _record("seg-live", 1, 2, "live")
    backfilled = dataclasses.replace(_record("seg-bf", 3, 4, "late"), backfill=True)

    assert "backfill" not in json.loads(live.to_json())
    restored = TranscriptRecord.from_dict(json.loads(backfilled.to_json()))
    assert restored is not None and restored.backfill is True
    assert "backfill" not in live.to_segment("rm", "en-US")
    assert backfilled.to_segment("rm", "en-US")["backfill"] is True
