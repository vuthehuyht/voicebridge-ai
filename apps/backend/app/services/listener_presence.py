"""Shared atomic listener presence pruning and active-count helpers.

Used by both RoomService (HTTP join/heartbeat/read paths) and RoomBillingSession
(1-second billing tick) so stale listeners (>90s without heartbeat) are evicted and
`room:{roomId}:tts_count` drops to 0 even after all listeners leave.
"""

from __future__ import annotations

import json
import logging
import time
from typing import Any, cast

import redis.asyncio as aioredis
from redis.exceptions import RedisError, ResponseError

logger = logging.getLogger(__name__)

# >60s so background browser tabs (which throttle setInterval to ~60s) are not pruned while active.
LISTENER_PRESENCE_TTL_SECONDS = 90

# Atomic Redis Lua scripts prevent TOCTOU races on maxListeners and tts_count drift.
LUA_PRUNE_HELPER = """
local function prune_stale(listeners_key, meta_key, tts_key, cutoff)
  local stale = redis.call('ZRANGEBYSCORE', listeners_key, '-inf', cutoff)
  for _, lid in ipairs(stale) do
    local raw = redis.call('HGET', meta_key, lid)
    if raw then
      local ok, meta = pcall(cjson.decode, raw)
      if ok and type(meta) == 'table' and meta['ttsEnabled'] == true then
        local lang = meta['preferredLang']
        if type(lang) == 'string' and lang ~= '' then
          local nv = redis.call('HINCRBY', tts_key, lang, -1)
          if nv < 0 then
            redis.call('HSET', tts_key, lang, 0)
          end
        end
      end
    end
    redis.call('ZREM', listeners_key, lid)
    redis.call('HDEL', meta_key, lid)
  end
end
"""

LUA_PRUNE_AND_COUNT = (
    LUA_PRUNE_HELPER
    + """
prune_stale(KEYS[1], KEYS[2], KEYS[3], tonumber(ARGV[1]))
return redis.call('ZCARD', KEYS[1])
"""
)

LUA_REBUILD_TTS_COUNT = (
    LUA_PRUNE_HELPER
    + """
prune_stale(KEYS[1], KEYS[2], KEYS[3], tonumber(ARGV[1]))
redis.call('DEL', KEYS[3])
local active = redis.call('ZRANGE', KEYS[1], 0, -1)
for _, lid in ipairs(active) do
  local raw = redis.call('HGET', KEYS[2], lid)
  if raw then
    local ok, meta = pcall(cjson.decode, raw)
    if ok and type(meta) == 'table' and meta['ttsEnabled'] == true then
      local lang = meta['preferredLang']
      if type(lang) == 'string' and lang ~= '' then
        redis.call('HINCRBY', KEYS[3], lang, 1)
      end
    end
  end
end
return #active
"""
)


def listeners_key(room_id: str) -> str:
    return f"room:{{{room_id}}}:listeners"


def listener_meta_key(room_id: str) -> str:
    return f"room:{{{room_id}}}:listener_meta"


def tts_count_key(room_id: str) -> str:
    return f"room:{{{room_id}}}:tts_count"


def _extract_tts_lang(raw: str | bytes | None) -> str | None:
    """Return preferredLang when listener metadata enables TTS with a non-empty string."""
    if not raw:
        return None
    try:
        meta = json.loads(raw)
    except ValueError:
        return None
    if isinstance(meta, dict) and meta.get("ttsEnabled") is True:
        lang = meta.get("preferredLang")
        if isinstance(lang, str) and lang:
            return lang
    return None


async def prune_and_count_listeners_fallback(
    redis_client: aioredis.Redis,
    room_id: str,
    cutoff: float,
) -> int:
    """Transactional fallback when running against fakeredis without Lua (lupa)."""
    l_key = listeners_key(room_id)
    m_key = listener_meta_key(room_id)
    t_key = tts_count_key(room_id)
    stale_ids = await redis_client.zrangebyscore(l_key, "-inf", cutoff)
    if stale_ids:
        raw_metas = await redis_client.hmget(m_key, *stale_ids)
        for raw in raw_metas:
            lang = _extract_tts_lang(raw)
            if lang is not None:
                nv = await redis_client.hincrby(t_key, lang, -1)
                if nv < 0:
                    await redis_client.hset(t_key, lang, "0")
        async with redis_client.pipeline(transaction=True) as pipe:
            pipe.zrem(l_key, *stale_ids)
            pipe.hdel(m_key, *stale_ids)
            await pipe.execute()
    return max(0, int(await redis_client.zcard(l_key)))


async def prune_and_count_listeners(
    redis_client: aioredis.Redis | None,
    room_id: str,
    *,
    ttl_seconds: int = LISTENER_PRESENCE_TTL_SECONDS,
    now: float | None = None,
) -> int:
    """Atomically evict stale listeners (>ttl_seconds) and return active count."""
    if redis_client is None:
        return 0
    cutoff = (time.time() if now is None else now) - ttl_seconds
    try:
        try:
            res = await cast(
                Any,
                redis_client.eval(
                    LUA_PRUNE_AND_COUNT,
                    3,
                    listeners_key(room_id),
                    listener_meta_key(room_id),
                    tts_count_key(room_id),
                    str(cutoff),
                ),
            )
            return max(0, int(res))
        except ResponseError as exc:
            if "unknown command" in str(exc).lower():
                return await prune_and_count_listeners_fallback(redis_client, room_id, cutoff)
            logger.warning("Failed to prune/count listeners in Redis for %s: %s", room_id, exc)
            return 0
    except RedisError as exc:
        logger.warning("Failed to prune/count listeners in Redis for %s: %s", room_id, exc)
        return 0


async def rebuild_tts_count_from_listeners_fallback(
    redis_client: aioredis.Redis,
    room_id: str,
    cutoff: float,
) -> int:
    """Transactional fallback to rebuild tts_count from active listeners without Lua."""
    await prune_and_count_listeners_fallback(redis_client, room_id, cutoff)
    l_key = listeners_key(room_id)
    m_key = listener_meta_key(room_id)
    t_key = tts_count_key(room_id)
    active_ids = await redis_client.zrange(l_key, 0, -1)
    counts: dict[str, int] = {}
    if active_ids:
        raw_metas = await redis_client.hmget(m_key, *active_ids)
        for raw in raw_metas:
            lang = _extract_tts_lang(raw)
            if lang is not None:
                counts[lang] = counts.get(lang, 0) + 1
    async with redis_client.pipeline(transaction=True) as pipe:
        pipe.delete(t_key)
        if counts:
            pipe.hset(t_key, mapping={lang: str(cnt) for lang, cnt in counts.items()})
        await pipe.execute()
    return len(active_ids)


async def rebuild_tts_count_from_listeners(
    redis_client: aioredis.Redis | None,
    room_id: str,
    *,
    ttl_seconds: int = LISTENER_PRESENCE_TTL_SECONDS,
    now: float | None = None,
) -> int | None:
    """Atomically prune stale listeners and rebuild tts_count from active listener_meta.

    Returns active listener count on success, or None when Redis fails so the caller
    can keep ttsDegraded enabled and retry on the next tick.
    """
    if redis_client is None:
        return 0
    cutoff = (time.time() if now is None else now) - ttl_seconds
    try:
        try:
            res = await cast(
                Any,
                redis_client.eval(
                    LUA_REBUILD_TTS_COUNT,
                    3,
                    listeners_key(room_id),
                    listener_meta_key(room_id),
                    tts_count_key(room_id),
                    str(cutoff),
                ),
            )
            return max(0, int(res))
        except ResponseError as exc:
            if "unknown command" in str(exc).lower():
                return await rebuild_tts_count_from_listeners_fallback(
                    redis_client, room_id, cutoff
                )
            logger.warning("Failed to rebuild tts_count in Redis for %s: %s", room_id, exc)
            return None
    except RedisError as exc:
        logger.warning("Failed to rebuild tts_count in Redis for %s: %s", room_id, exc)
        return None


async def is_listener_active(
    redis_client: aioredis.Redis | None,
    room_id: str,
    listener_id: str,
    *,
    ttl_seconds: int = LISTENER_PRESENCE_TTL_SECONDS,
    now: float | None = None,
) -> bool | None:
    """Return True if listener_id has a fresh heartbeat (> now - ttl_seconds).

    Returns False when `redis_client` is None, absent, or expired; returns None on RedisError.
    """
    if redis_client is None:
        return False
    cutoff = (time.time() if now is None else now) - ttl_seconds
    try:
        score = await redis_client.zscore(listeners_key(room_id), listener_id)
    except RedisError as exc:
        logger.warning(
            "Failed to check listener presence in Redis for room=%s listener=%s: %s",
            room_id,
            listener_id,
            exc,
        )
        return None
    if score is None:
        return False
    return float(score) > cutoff
