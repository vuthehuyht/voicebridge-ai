"""Unit tests for Redis LiveTranscriptStore."""

from __future__ import annotations

import fakeredis.aioredis
import pytest
from redis.exceptions import RedisError

from app.services.live_transcript_store import (
    DEFAULT_LIVE_TRANSCRIPT_TTL_SECONDS,
    LiveTranscriptRecord,
    LiveTranscriptStore,
)


@pytest.mark.asyncio
async def test_live_transcript_store_appends_and_filters_by_seq_and_lang() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    store = LiveTranscriptStore(redis_client=redis, ttl_seconds=1200)

    await store.append_final_segment(
        "rm_1",
        LiveTranscriptRecord(
            segment_id="seg-1",
            seq_start=1,
            seq_end=3,
            source_lang="vi-VN",
            source_text="Xin chào",
            translations={"en-US": "Hello", "ja-JP": "こんにちは"},
            ts=1000,
        ),
    )
    await store.append_final_segment(
        "rm_1",
        LiveTranscriptRecord(
            segment_id="seg-2",
            seq_start=4,
            seq_end=6,
            source_lang="vi-VN",
            source_text="Cảm ơn",
            translations={"en-US": "Thank you"},
            ts=2000,
        ),
    )

    all_en = await store.list_segments("rm_1", lang="en-US")
    assert len(all_en) == 2
    assert all_en[0]["translatedText"] == "Hello"
    assert all_en[1]["translatedText"] == "Thank you"

    after_1_ja = await store.list_segments("rm_1", lang="ja-JP", after_seq=1)
    assert len(after_1_ja) == 1
    assert after_1_ja[0]["segmentId"] == "seg-2"
    assert after_1_ja[0]["translatedText"] is None

    await redis.aclose()


@pytest.mark.asyncio
async def test_live_transcript_store_defaults_to_twelve_hour_ttl() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    store = LiveTranscriptStore(redis_client=redis)

    await store.append_final_segment(
        "rm_ttl",
        LiveTranscriptRecord(
            segment_id="seg-1",
            seq_start=1,
            seq_end=2,
            source_lang="vi-VN",
            source_text="Xin chào",
            translations={},
            ts=1000,
        ),
    )

    assert DEFAULT_LIVE_TRANSCRIPT_TTL_SECONDS == 12 * 3600
    ttl = await redis.ttl("room:{rm_ttl}:live_transcripts")
    assert DEFAULT_LIVE_TRANSCRIPT_TTL_SECONDS - 5 <= ttl <= DEFAULT_LIVE_TRANSCRIPT_TTL_SECONDS
    await redis.aclose()


@pytest.mark.asyncio
async def test_live_transcript_store_refresh_ttl_extends_existing_key_only() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    store = LiveTranscriptStore(redis_client=redis, ttl_seconds=7200)
    await redis.rpush("room:{rm_paused}:live_transcripts", "{}")
    await redis.expire("room:{rm_paused}:live_transcripts", 30)

    await store.refresh_ttl("rm_paused")
    await store.refresh_ttl("rm_missing")

    assert await redis.ttl("room:{rm_paused}:live_transcripts") > 7000
    # EXPIRE on a missing key must not create an empty transcript.
    assert await redis.exists("room:{rm_missing}:live_transcripts") == 0
    await redis.aclose()


@pytest.mark.asyncio
async def test_live_transcript_store_refresh_ttl_swallows_redis_errors() -> None:
    class _BrokenRedis:
        async def expire(self, *_args: object, **_kwargs: object) -> bool:
            raise RedisError("connection reset")

    store = LiveTranscriptStore(redis_client=_BrokenRedis())  # type: ignore[arg-type]

    await store.refresh_ttl("rm_1")


@pytest.mark.asyncio
async def test_live_transcript_store_round_trips_session_relative_timing() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    store = LiveTranscriptStore(redis_client=redis)
    await store.append_final_segment(
        "rm_timing",
        LiveTranscriptRecord(
            segment_id="seg-1",
            seq_start=1,
            seq_end=3,
            source_lang="vi-VN",
            source_text="Xin chào",
            translations={"en-US": "Hello"},
            ts=1000,
            start_time_ms=140_000,
            end_time_ms=143_500,
        ),
    )
    # A record written before timing existed must still be readable.
    await redis.rpush(
        "room:{rm_timing}:live_transcripts",
        '{"segmentId": "seg-2", "seqStart": 4, "seqEnd": 6, "sourceText": "Cũ", "ts": 2000}',
    )

    segments = await store.list_segments("rm_timing", lang="en-US")

    assert segments[0]["startTimeMs"] == 140_000
    assert segments[0]["endTimeMs"] == 143_500
    assert segments[1]["startTimeMs"] is None
    assert segments[1]["endTimeMs"] is None
    await redis.aclose()
