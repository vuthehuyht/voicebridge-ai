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
    listener_meta_key,
    listeners_key,
    prune_and_count_listeners,
    tts_count_key,
)


@pytest.mark.asyncio
async def test_prune_evicts_stale_tts_listener_and_decrements_tts_count() -> None:
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    room_id = "rm-prune-1"
    now = 1_000.0
    await redis_client.zadd(listeners_key(room_id), {"lst-stale": now - 50.0})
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
    await redis_client.zadd(listeners_key(room_id), {"lst-stale": now - 60.0})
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
        {"lst-stale": now - 46.0, "lst-fresh": now - 10.0},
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
        {"lst-no-tts": now - 50.0, "lst-bad-json": now - 50.0},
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
        3,
        listeners_key("rm-lua"),
        listener_meta_key("rm-lua"),
        tts_count_key("rm-lua"),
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
            "lst-null": now - 50.0,
            "lst-num": now - 50.0,
            "lst-list": now - 50.0,
            "lst-empty-lang": now - 50.0,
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
