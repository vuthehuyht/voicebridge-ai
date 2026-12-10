"""Unit tests for shared atomic listener presence pruning and tts_count sync."""

from __future__ import annotations

import json
import logging
from typing import Any
from unittest.mock import AsyncMock

import fakeredis.aioredis
import pytest
from redis.exceptions import RedisError, ResponseError

from app.services.listener_presence import (
    LISTENER_PRESENCE_TTL_SECONDS,
    LUA_PRUNE_AND_COUNT,
    LUA_PRUNE_AND_SNAPSHOT,
    LUA_REBUILD_TTS_COUNT,
    is_listener_active,
    lang_count_key,
    listener_meta_key,
    listeners_key,
    prune_and_count_listeners,
    prune_and_snapshot_listeners,
    rebuild_tts_count_from_listeners,
    tts_count_key,
)


@pytest.mark.asyncio
async def test_prune_evicts_stale_tts_listener_and_decrements_tts_count() -> None:
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    room_id = "rm-prune-1"
    now = 1_000.0
    await redis_client.zadd(
        listeners_key(room_id), {"lst-stale": now - (LISTENER_PRESENCE_TTL_SECONDS + 10.0)}
    )
    await redis_client.hset(
        listener_meta_key(room_id),
        "lst-stale",
        json.dumps({"displayName": "Guest", "preferredLang": "en-US", "ttsEnabled": True}),
    )
    await redis_client.hset(tts_count_key(room_id), mapping={"en-US": "1"})

    active = await prune_and_count_listeners(redis_client, room_id, now=now)

    assert active == 0
    assert await redis_client.zcard(listeners_key(room_id)) == 0
    assert await redis_client.hlen(listener_meta_key(room_id)) == 0
    assert await redis_client.hget(tts_count_key(room_id), "en-US") == "0"
    await redis_client.aclose()


@pytest.mark.asyncio
async def test_prune_clamps_tts_count_at_zero() -> None:
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    room_id = "rm-prune-clamp"
    now = 1_000.0
    await redis_client.zadd(
        listeners_key(room_id), {"lst-stale": now - (LISTENER_PRESENCE_TTL_SECONDS + 15.0)}
    )
    await redis_client.hset(
        listener_meta_key(room_id),
        "lst-stale",
        json.dumps({"displayName": "Guest", "preferredLang": "en-US", "ttsEnabled": True}),
    )
    await redis_client.hset(tts_count_key(room_id), mapping={"en-US": "0"})

    active = await prune_and_count_listeners(redis_client, room_id, now=now)

    assert active == 0
    assert await redis_client.hget(tts_count_key(room_id), "en-US") == "0"
    await redis_client.aclose()


@pytest.mark.asyncio
async def test_prune_preserves_fresh_listeners_and_their_tts_count() -> None:
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    room_id = "rm-prune-mixed"
    now = 1_000.0
    await redis_client.zadd(
        listeners_key(room_id),
        {"lst-stale": now - (LISTENER_PRESENCE_TTL_SECONDS + 1.0), "lst-fresh": now - 10.0},
    )
    await redis_client.hset(
        listener_meta_key(room_id),
        mapping={
            "lst-stale": json.dumps(
                {"displayName": "Stale", "preferredLang": "en-US", "ttsEnabled": True}
            ),
            "lst-fresh": json.dumps(
                {"displayName": "Fresh", "preferredLang": "en-US", "ttsEnabled": True}
            ),
        },
    )
    await redis_client.hset(tts_count_key(room_id), mapping={"en-US": "2"})

    active = await prune_and_count_listeners(redis_client, room_id, now=now)

    assert active == 1
    assert await redis_client.zrange(listeners_key(room_id), 0, -1) == ["lst-fresh"]
    assert await redis_client.hget(tts_count_key(room_id), "en-US") == "1"
    await redis_client.aclose()


@pytest.mark.asyncio
async def test_prune_handles_non_tts_and_malformed_meta_safely() -> None:
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    room_id = "rm-prune-bad-meta"
    now = 1_000.0
    await redis_client.zadd(
        listeners_key(room_id),
        {
            "lst-no-tts": now - (LISTENER_PRESENCE_TTL_SECONDS + 10.0),
            "lst-bad-json": now - (LISTENER_PRESENCE_TTL_SECONDS + 10.0),
        },
    )
    await redis_client.hset(
        listener_meta_key(room_id),
        mapping={
            "lst-no-tts": json.dumps(
                {"displayName": "Silent", "preferredLang": "ja-JP", "ttsEnabled": False}
            ),
            "lst-bad-json": "{not-valid-json",
        },
    )
    await redis_client.hset(tts_count_key(room_id), mapping={"ja-JP": "1"})

    active = await prune_and_count_listeners(redis_client, room_id, now=now)

    assert active == 0
    assert await redis_client.zcard(listeners_key(room_id)) == 0
    assert await redis_client.hlen(listener_meta_key(room_id)) == 0
    assert await redis_client.hget(tts_count_key(room_id), "ja-JP") == "1"
    await redis_client.aclose()


@pytest.mark.asyncio
async def test_prune_returns_zero_when_redis_is_none() -> None:
    assert await prune_and_count_listeners(None, "rm-none") == 0


@pytest.mark.asyncio
async def test_prune_uses_lua_eval_when_supported() -> None:
    mock_redis: Any = AsyncMock()
    mock_redis.eval = AsyncMock(return_value=2)
    now = 1_000.0

    active = await prune_and_count_listeners(mock_redis, "rm-lua", now=now)

    assert active == 2
    mock_redis.eval.assert_awaited_once_with(
        LUA_PRUNE_AND_COUNT,
        4,
        listeners_key("rm-lua"),
        listener_meta_key("rm-lua"),
        tts_count_key("rm-lua"),
        lang_count_key("rm-lua"),
        str(now - LISTENER_PRESENCE_TTL_SECONDS),
    )


@pytest.mark.asyncio
async def test_prune_returns_zero_on_redis_errors(caplog: pytest.LogCaptureFixture) -> None:
    mock_redis: Any = AsyncMock()
    mock_redis.eval = AsyncMock(side_effect=ResponseError("NOSCRIPT error"))
    with caplog.at_level(logging.WARNING):
        assert await prune_and_count_listeners(mock_redis, "rm-resp-err") == 0
    assert "rm-resp-err" in caplog.text

    caplog.clear()
    mock_redis.eval = AsyncMock(side_effect=RedisError("connection lost"))
    with caplog.at_level(logging.WARNING):
        assert await prune_and_count_listeners(mock_redis, "rm-redis-err") == 0
    assert "rm-redis-err" in caplog.text


@pytest.mark.asyncio
async def test_prune_evicts_exact_ttl_boundary_and_keeps_above_cutoff() -> None:
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    room_id = "rm-prune-boundary"
    now = 1_000.0
    cutoff = now - LISTENER_PRESENCE_TTL_SECONDS
    await redis_client.zadd(
        listeners_key(room_id),
        {"lst-at-cutoff": cutoff, "lst-just-fresh": cutoff + 0.001},
    )
    await redis_client.hset(
        listener_meta_key(room_id),
        mapping={
            "lst-at-cutoff": json.dumps(
                {"displayName": "Edge", "preferredLang": "en-US", "ttsEnabled": True}
            ),
            "lst-just-fresh": json.dumps(
                {"displayName": "Fresh", "preferredLang": "en-US", "ttsEnabled": True}
            ),
        },
    )
    await redis_client.hset(tts_count_key(room_id), mapping={"en-US": "2"})

    active = await prune_and_count_listeners(redis_client, room_id, now=now)

    assert active == 1
    assert await redis_client.zrange(listeners_key(room_id), 0, -1) == ["lst-just-fresh"]
    assert await redis_client.hget(tts_count_key(room_id), "en-US") == "1"
    await redis_client.aclose()


@pytest.mark.asyncio
async def test_prune_ignores_non_dict_json_and_empty_preferred_lang() -> None:
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    room_id = "rm-prune-nondict"
    now = 1_000.0
    await redis_client.zadd(
        listeners_key(room_id),
        {
            "lst-null": now - (LISTENER_PRESENCE_TTL_SECONDS + 10.0),
            "lst-num": now - (LISTENER_PRESENCE_TTL_SECONDS + 10.0),
            "lst-list": now - (LISTENER_PRESENCE_TTL_SECONDS + 10.0),
            "lst-empty-lang": now - (LISTENER_PRESENCE_TTL_SECONDS + 10.0),
        },
    )
    await redis_client.hset(
        listener_meta_key(room_id),
        mapping={
            "lst-null": "null",
            "lst-num": "123",
            "lst-list": "[1]",
            "lst-empty-lang": json.dumps(
                {"displayName": "Blank", "preferredLang": "", "ttsEnabled": True}
            ),
        },
    )
    await redis_client.hset(tts_count_key(room_id), mapping={"en-US": "1"})

    active = await prune_and_count_listeners(redis_client, room_id, now=now)

    assert active == 0
    assert await redis_client.zcard(listeners_key(room_id)) == 0
    assert await redis_client.hlen(listener_meta_key(room_id)) == 0
    assert await redis_client.hgetall(tts_count_key(room_id)) == {"en-US": "1"}
    await redis_client.aclose()


@pytest.mark.asyncio
async def test_prune_catches_redis_error_during_fallback(
    caplog: pytest.LogCaptureFixture,
) -> None:
    mock_redis: Any = AsyncMock()
    mock_redis.eval = AsyncMock(side_effect=ResponseError("ERR unknown command 'eval'"))
    mock_redis.zrangebyscore = AsyncMock(side_effect=RedisError("fallback connection lost"))

    with caplog.at_level(logging.WARNING):
        active = await prune_and_count_listeners(mock_redis, "rm-fallback-err")

    assert active == 0
    assert "rm-fallback-err" in caplog.text


@pytest.mark.asyncio
async def test_rebuild_tts_count_recomputes_from_active_listeners_and_drops_stale() -> None:
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    room_id = "rm-rebuild-1"
    now = 1_000.0
    await redis_client.zadd(
        listeners_key(room_id),
        {
            "lst-en-1": now - 5.0,
            "lst-en-2": now - 10.0,
            "lst-ja-1": now - 15.0,
            "lst-silent": now - 5.0,
            "lst-bad-meta": now - 5.0,
            "lst-bad-json": now - 5.0,
            "lst-null-lang": now - 5.0,
            "lst-empty-lang": now - 5.0,
            "lst-stale": now - (LISTENER_PRESENCE_TTL_SECONDS + 10.0),
        },
    )
    await redis_client.hset(
        listener_meta_key(room_id),
        mapping={
            "lst-en-1": json.dumps(
                {"displayName": "E1", "preferredLang": "en-US", "ttsEnabled": True}
            ),
            "lst-en-2": json.dumps(
                {"displayName": "E2", "preferredLang": "en-US", "ttsEnabled": True}
            ),
            "lst-ja-1": json.dumps(
                {"displayName": "J1", "preferredLang": "ja-JP", "ttsEnabled": True}
            ),
            "lst-silent": json.dumps(
                {"displayName": "S1", "preferredLang": "ko-KR", "ttsEnabled": False}
            ),
            "lst-bad-meta": "123",
            "lst-bad-json": "{bad",
            "lst-null-lang": json.dumps(
                {"displayName": "Null", "preferredLang": None, "ttsEnabled": True}
            ),
            "lst-empty-lang": json.dumps(
                {"displayName": "Blank", "preferredLang": "", "ttsEnabled": True}
            ),
            "lst-stale": json.dumps(
                {"displayName": "Stale", "preferredLang": "en-US", "ttsEnabled": True}
            ),
        },
    )
    await redis_client.hset(tts_count_key(room_id), mapping={"fr-FR": "9"})

    active = await rebuild_tts_count_from_listeners(redis_client, room_id, now=now)

    assert active == 8
    assert await redis_client.hgetall(tts_count_key(room_id)) == {"en-US": "2", "ja-JP": "1"}
    assert await redis_client.zscore(listeners_key(room_id), "lst-stale") is None
    await redis_client.aclose()


@pytest.mark.asyncio
async def test_rebuild_tts_count_deletes_key_when_no_tts_listeners_remain() -> None:
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    room_id = "rm-rebuild-empty"
    now = 1_000.0
    await redis_client.zadd(listeners_key(room_id), {"lst-silent": now - 5.0})
    await redis_client.hset(
        listener_meta_key(room_id),
        "lst-silent",
        json.dumps({"displayName": "Silent", "preferredLang": "en-US", "ttsEnabled": False}),
    )
    await redis_client.hset(tts_count_key(room_id), mapping={"en-US": "3"})

    active = await rebuild_tts_count_from_listeners(redis_client, room_id, now=now)

    assert active == 1
    assert await redis_client.exists(tts_count_key(room_id)) == 0
    await redis_client.aclose()


@pytest.mark.asyncio
async def test_rebuild_tts_count_uses_lua_eval_and_handles_none_and_errors(
    caplog: pytest.LogCaptureFixture,
) -> None:
    assert await rebuild_tts_count_from_listeners(None, "rm-none") == 0

    mock_redis: Any = AsyncMock()
    mock_redis.eval = AsyncMock(return_value=3)
    now = 1_000.0
    assert await rebuild_tts_count_from_listeners(mock_redis, "rm-lua", now=now) == 3
    mock_redis.eval.assert_awaited_once_with(
        LUA_REBUILD_TTS_COUNT,
        4,
        listeners_key("rm-lua"),
        listener_meta_key("rm-lua"),
        tts_count_key("rm-lua"),
        lang_count_key("rm-lua"),
        str(now - LISTENER_PRESENCE_TTL_SECONDS),
    )

    mock_redis.eval = AsyncMock(side_effect=ResponseError("NOSCRIPT error"))
    with caplog.at_level(logging.WARNING):
        assert await rebuild_tts_count_from_listeners(mock_redis, "rm-resp-err") is None
    assert "rm-resp-err" in caplog.text

    caplog.clear()
    mock_redis.eval = AsyncMock(side_effect=ResponseError("ERR unknown command 'eval'"))
    mock_redis.zrangebyscore = AsyncMock(side_effect=RedisError("fallback down"))
    with caplog.at_level(logging.WARNING):
        assert await rebuild_tts_count_from_listeners(mock_redis, "rm-fb-err") is None
    assert "rm-fb-err" in caplog.text


@pytest.mark.asyncio
async def test_is_listener_active_checks_ttl_boundary_missing_and_redis_error(
    caplog: pytest.LogCaptureFixture,
) -> None:
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    room_id = "rm-active-check"
    now = 1_000.0
    cutoff = now - LISTENER_PRESENCE_TTL_SECONDS
    await redis_client.zadd(
        listeners_key(room_id),
        {"lst-fresh": cutoff + 0.001, "lst-at-cutoff": cutoff},
    )

    assert await is_listener_active(redis_client, room_id, "lst-fresh", now=now) is True
    assert await is_listener_active(redis_client, room_id, "lst-at-cutoff", now=now) is False
    assert await is_listener_active(redis_client, room_id, "lst-missing", now=now) is False
    assert await is_listener_active(None, room_id, "lst-fresh", now=now) is False
    await redis_client.aclose()

    mock_redis: Any = AsyncMock()
    mock_redis.zscore = AsyncMock(side_effect=RedisError("redis down"))
    with caplog.at_level(logging.WARNING):
        assert await is_listener_active(mock_redis, room_id, "lst-err", now=now) is None
    assert room_id in caplog.text


@pytest.mark.asyncio
async def test_prune_and_snapshot_counts_all_active_languages_and_prunes_stale() -> None:
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    room_id = "rm-snapshot-1"
    now = 1_000.0
    await redis_client.zadd(
        listeners_key(room_id),
        {
            "lst-stale": now - (LISTENER_PRESENCE_TTL_SECONDS + 5.0),
            "lst-en-tts": now - 5.0,
            "lst-en-silent": now - 10.0,
            "lst-ja-silent": now - 15.0,
            "lst-bad-meta": now - 20.0,
        },
    )
    await redis_client.hset(
        listener_meta_key(room_id),
        mapping={
            "lst-stale": json.dumps({"preferredLang": "fr-FR", "ttsEnabled": True}),
            "lst-en-tts": json.dumps({"preferredLang": "en-US", "ttsEnabled": True}),
            "lst-en-silent": json.dumps({"preferredLang": "en-US", "ttsEnabled": False}),
            "lst-ja-silent": json.dumps({"preferredLang": "ja-JP", "ttsEnabled": False}),
            "lst-bad-meta": "{broken",
        },
    )
    await redis_client.hset(tts_count_key(room_id), mapping={"fr-FR": "1", "en-US": "1"})

    active, langs = await prune_and_snapshot_listeners(redis_client, room_id, now=now)

    assert active == 4
    assert langs == {"en-US": 2, "ja-JP": 1}
    assert await redis_client.hget(tts_count_key(room_id), "fr-FR") == "0"
    assert await redis_client.hgetall(lang_count_key(room_id)) == {"en-US": "2", "ja-JP": "1"}
    await redis_client.aclose()


@pytest.mark.asyncio
async def test_prune_and_snapshot_reads_existing_lang_count_and_decrements_stale() -> None:
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    room_id = "rm-snapshot-o-langs"
    now = 1_000.0
    await redis_client.zadd(
        listeners_key(room_id),
        {"lst-stale": now - (LISTENER_PRESENCE_TTL_SECONDS + 5.0), "lst-fresh": now - 5.0},
    )
    await redis_client.hset(
        listener_meta_key(room_id),
        mapping={
            "lst-stale": json.dumps({"preferredLang": "ja-JP", "ttsEnabled": False}),
            "lst-fresh": json.dumps({"preferredLang": "en-US", "ttsEnabled": False}),
        },
    )
    await redis_client.hset(lang_count_key(room_id), mapping={"ja-JP": "1", "en-US": "1"})

    active, langs = await prune_and_snapshot_listeners(redis_client, room_id, now=now)
    assert active == 1
    assert langs == {"en-US": 1}
    assert await redis_client.hgetall(lang_count_key(room_id)) == {"en-US": "1"}
    await redis_client.aclose()


@pytest.mark.asyncio
async def test_prune_and_snapshot_lua_and_errors(caplog: pytest.LogCaptureFixture) -> None:
    assert await prune_and_snapshot_listeners(None, "rm-none") == (0, {})

    mock_redis: Any = AsyncMock()
    mock_redis.eval = AsyncMock(return_value=["3", b"en-US", "2", "ja-JP", "1"])
    now = 1_000.0
    active, langs = await prune_and_snapshot_listeners(mock_redis, "rm-lua", now=now)
    assert (active, langs) == (3, {"en-US": 2, "ja-JP": 1})
    mock_redis.eval.assert_awaited_once_with(
        LUA_PRUNE_AND_SNAPSHOT,
        4,
        listeners_key("rm-lua"),
        listener_meta_key("rm-lua"),
        tts_count_key("rm-lua"),
        lang_count_key("rm-lua"),
        str(now - LISTENER_PRESENCE_TTL_SECONDS),
    )

    mock_redis.eval = AsyncMock(side_effect=ResponseError("NOSCRIPT"))
    with caplog.at_level(logging.WARNING):
        assert await prune_and_snapshot_listeners(mock_redis, "rm-snap-err") == (0, {})
    assert "rm-snap-err" in caplog.text

    caplog.clear()
    mock_redis.eval = AsyncMock(side_effect=RedisError("redis down"))
    with caplog.at_level(logging.WARNING):
        assert await prune_and_snapshot_listeners(mock_redis, "rm-snap-redis-err") == (0, {})
    assert "rm-snap-redis-err" in caplog.text


async def test_count_online_listeners_batches_and_handles_redis_errors() -> None:
    from unittest.mock import MagicMock

    import fakeredis.aioredis

    from app.services.listener_presence import count_online_listeners

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    cutoff = 1_000.0
    await redis.zadd(listeners_key("rm-1"), {"a": cutoff + 1, "b": cutoff})
    await redis.zadd(listeners_key("rm-2"), {"c": cutoff + 5})

    assert await count_online_listeners(redis, [], cutoff=cutoff) == 0
    assert await count_online_listeners(redis, ["rm-1", "rm-2"], cutoff=cutoff, batch_size=1) == 2
    await redis.aclose()

    pipe = MagicMock()
    pipe.zcount = MagicMock()
    pipe.execute = AsyncMock(side_effect=RedisError("pipeline down"))
    pipe_cm = AsyncMock()
    pipe_cm.__aenter__.return_value = pipe
    pipe_cm.__aexit__.return_value = None
    broken = MagicMock()
    broken.pipeline.return_value = pipe_cm

    assert await count_online_listeners(broken, ["rm-1"], cutoff=cutoff) is None
