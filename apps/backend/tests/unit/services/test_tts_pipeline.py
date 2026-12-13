"""Unit tests for RealtimeTtsPipeline (demand-driven TTS gating + S3 upload, FR-305)."""

from __future__ import annotations

from typing import Any

import fakeredis.aioredis
import pytest
from redis.exceptions import RedisError

from app.integrations.s3 import MockS3Client
from app.integrations.tts import MockTTSClient
from app.services.tts_pipeline import (
    AI_KILLSWITCH_REDIS_KEY,
    RealtimeTtsPipeline,
    filter_killswitched_langs,
    langs_with_tts_listeners,
)


@pytest.mark.asyncio
async def test_synthesizes_only_languages_with_active_tts_listeners() -> None:
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    await redis_client.hset("room:{rm_1}:tts_count", mapping={"en-US": 2, "ja-JP": 0})
    tts = MockTTSClient()
    s3 = MockS3Client()
    pipeline = RealtimeTtsPipeline(tts_client=tts, s3_client=s3, redis_client=redis_client)

    result = await pipeline.synthesize_segment(
        room_id="rm_1",
        segment_id="seg-1",
        translations={"en-US": "Hello", "ja-JP": "Konnichiwa"},
        is_final=True,
    )

    assert set(result.keys()) == {"en-US"}
    assert result["en-US"].endswith("tts/rm_1/seg-1_en-US.mp3")
    assert {c["lang"] for c in tts.calls} == {"en-US"}
    await redis_client.aclose()


@pytest.mark.asyncio
async def test_never_synthesizes_partial_segments() -> None:
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    await redis_client.hset("room:{rm_2}:tts_count", mapping={"en-US": 5})
    tts = MockTTSClient()
    pipeline = RealtimeTtsPipeline(
        tts_client=tts, s3_client=MockS3Client(), redis_client=redis_client
    )

    result = await pipeline.synthesize_segment(
        room_id="rm_2",
        segment_id="seg-2",
        translations={"en-US": "Hello"},
        is_final=False,
    )

    assert result == {}
    assert tts.calls == []
    await redis_client.aclose()


@pytest.mark.asyncio
async def test_missing_tts_count_key_treated_as_zero() -> None:
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    tts = MockTTSClient()
    pipeline = RealtimeTtsPipeline(
        tts_client=tts, s3_client=MockS3Client(), redis_client=redis_client
    )

    result = await pipeline.synthesize_segment(
        room_id="rm_no_key",
        segment_id="seg-3",
        translations={"en-US": "Hello"},
        is_final=True,
    )

    assert result == {}
    await redis_client.aclose()


@pytest.mark.asyncio
async def test_one_language_failure_does_not_block_another() -> None:
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    await redis_client.hset("room:{rm_3}:tts_count", mapping={"en-US": 1, "ja-JP": 1})
    tts = MockTTSClient(raise_for_langs={"ja-JP"})
    pipeline = RealtimeTtsPipeline(
        tts_client=tts, s3_client=MockS3Client(), redis_client=redis_client
    )

    result = await pipeline.synthesize_segment(
        room_id="rm_3",
        segment_id="seg-4",
        translations={"en-US": "Hello", "ja-JP": "Konnichiwa"},
        is_final=True,
    )

    assert set(result.keys()) == {"en-US"}
    await redis_client.aclose()


@pytest.mark.asyncio
async def test_provider_returning_none_is_treated_as_no_audio() -> None:
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    await redis_client.hset("room:{rm_4}:tts_count", mapping={"en-US": 1})

    class _NoneTTS(MockTTSClient):
        async def synthesize(self, *, text: str, lang: str) -> bytes | None:
            await super().synthesize(text=text, lang=lang)
            return None

    pipeline = RealtimeTtsPipeline(
        tts_client=_NoneTTS(), s3_client=MockS3Client(), redis_client=redis_client
    )
    result = await pipeline.synthesize_segment(
        room_id="rm_4",
        segment_id="seg-5",
        translations={"en-US": "Hello"},
        is_final=True,
    )
    assert result == {}
    await redis_client.aclose()


@pytest.mark.asyncio
async def test_redis_error_during_tts_count_lookup_is_swallowed_not_raised() -> None:
    class _FailingRedis:
        async def hget(self, *_a: Any, **_k: Any) -> str | None:
            raise RedisError("Redis unavailable")

        async def hgetall(self, *_a: Any, **_k: Any) -> dict[str, str]:
            raise RedisError("Redis unavailable")

    pipeline = RealtimeTtsPipeline(
        tts_client=MockTTSClient(),
        s3_client=MockS3Client(),
        redis_client=_FailingRedis(),  # type: ignore[arg-type]
    )

    result = await pipeline.synthesize_segment(
        room_id="rm_5",
        segment_id="seg-6",
        translations={"en-US": "Hello"},
        is_final=True,
    )

    assert result == {}


@pytest.mark.asyncio
async def test_tts_degraded_flag_skips_synthesis_even_with_active_count() -> None:
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    await redis_client.hset("room:{rm_deg}:tts_count", mapping={"en-US": 2})
    await redis_client.hset("room:{rm_deg}:state", mapping={"ttsDegraded": "1"})
    tts = MockTTSClient()
    pipeline = RealtimeTtsPipeline(
        tts_client=tts, s3_client=MockS3Client(), redis_client=redis_client
    )

    result = await pipeline.synthesize_segment(
        room_id="rm_deg",
        segment_id="seg-deg",
        translations={"en-US": "Hello"},
        is_final=True,
    )

    assert result == {}
    assert tts.calls == []
    await redis_client.aclose()


def test_langs_with_tts_listeners_keeps_only_non_empty_text_with_listeners() -> None:
    translations = {
        "en-US": "Hello",
        "ja-JP": "   ",
        "th-TH": "Sawasdee",
        "id-ID": "Halo",
        "ko-KR": "Annyeong",
    }
    counts = {"en-US": "2", "ja-JP": "3", "th-TH": "0", "id-ID": "garbage"}

    assert langs_with_tts_listeners(translations, counts) == {"en-US": "Hello"}


@pytest.mark.asyncio
async def test_synthesize_and_upload_run_in_parallel_across_languages() -> None:
    import asyncio
    import time

    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    await redis_client.hset("room:{rm_par}:tts_count", mapping={"en-US": 1, "ja-JP": 1})

    class _SlowUploadS3(MockS3Client):
        async def upload_bytes(
            self, s3_key: str, data: bytes, content_type: str = "application/octet-stream"
        ) -> str:
            await asyncio.sleep(0.06)
            return await super().upload_bytes(s3_key, data, content_type=content_type)

    pipeline = RealtimeTtsPipeline(
        tts_client=MockTTSClient(),
        s3_client=_SlowUploadS3(),
        redis_client=redis_client,
    )
    started = time.monotonic()
    result = await pipeline.synthesize_segment(
        room_id="rm_par",
        segment_id="seg-par",
        translations={"en-US": "Hello", "ja-JP": "Konnichiwa"},
        is_final=True,
    )
    elapsed = time.monotonic() - started

    assert set(result.keys()) == {"en-US", "ja-JP"}
    assert elapsed < 0.11
    await redis_client.aclose()


@pytest.mark.asyncio
async def test_tts_pipeline_respects_killswitch_and_tolerates_redis_get_error() -> None:
    import json

    pending = {"vi-VN": "Xin chao", "en-US": "Hello"}
    assert filter_killswitched_langs(pending, json.dumps({"textOnlyGlobal": True})) == {}
    assert filter_killswitched_langs(
        pending, json.dumps({"disabledProviders": ["azure_speech"]})
    ) == {"en-US": "Hello"}

    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    await redis_client.hset("room:{rm_ks}:tts_count", mapping={"vi-VN": 1, "en-US": 1})
    await redis_client.set(
        AI_KILLSWITCH_REDIS_KEY,
        json.dumps({"disabledProviders": ["azure_speech"]}),
    )
    tts = MockTTSClient()
    pipeline = RealtimeTtsPipeline(
        tts_client=tts, s3_client=MockS3Client(), redis_client=redis_client
    )

    result = await pipeline.synthesize_segment(
        room_id="rm_ks",
        segment_id="seg-ks-1",
        translations={"vi-VN": "Xin chao", "en-US": "Hello"},
        is_final=True,
    )
    assert set(result.keys()) == {"en-US"}

    # Transient Redis error on global killswitch key must not suppress TTS
    async def _broken_get(_key: str) -> Any:
        raise RedisError("Transient cluster error")

    redis_client.get = _broken_get  # type: ignore[method-assign]
    fallback_result = await pipeline.synthesize_segment(
        room_id="rm_ks",
        segment_id="seg-ks-2",
        translations={"vi-VN": "Xin chao", "en-US": "Hello"},
        is_final=True,
    )
    assert set(fallback_result.keys()) == {"vi-VN", "en-US"}
    await redis_client.aclose()


@pytest.mark.asyncio
async def test_tts_pipeline_records_5xx_counter_per_provider_on_synthesis_error() -> None:
    from app.services.tts_pipeline import AI_ERROR_5XX_REDIS_KEY

    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    await redis_client.hset("room:{rm_err}:tts_count", mapping={"vi-VN": 1, "en-US": 1})

    class _FailingTtsClient(MockTTSClient):
        async def synthesize(self, *, text: str, lang: str) -> bytes | None:
            _ = (text, lang)
            raise RuntimeError("TTS upstream 503")

    pipeline = RealtimeTtsPipeline(
        tts_client=_FailingTtsClient(),
        s3_client=MockS3Client(),
        redis_client=redis_client,
    )
    result = await pipeline.synthesize_segment(
        room_id="rm_err",
        segment_id="seg-err-1",
        translations={"vi-VN": "Xin chao", "en-US": "Hello"},
        is_final=True,
    )
    assert result == {}
    assert await redis_client.hget(AI_ERROR_5XX_REDIS_KEY, "azure_speech") == "1"
    assert await redis_client.hget(AI_ERROR_5XX_REDIS_KEY, "aws_polly") == "1"
    await redis_client.aclose()
