"""Unit tests for Redis LiveTranscriptStore."""

from __future__ import annotations

import fakeredis.aioredis
import pytest

from app.services.live_transcript_store import LiveTranscriptRecord, LiveTranscriptStore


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
