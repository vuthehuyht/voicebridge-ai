"""Shared atomic listener presence pruning and active-count helpers.

Used by both RoomService (HTTP join/heartbeat/read paths) and RoomBillingSession
(1-second billing tick) so stale listeners (>45s without heartbeat) are evicted and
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

LISTENER_PRESENCE_TTL_SECONDS = 45

# Atomic Redis Lua scripts prevent TOCTOU races on maxListeners and tts_count drift.
LUA_PRUNE_HELPER = """
local function prune_stale(listeners_key, meta_key, tts_key, cutoff)
  local stale = redis.call('ZRANGEBYSCORE', listeners_key, '-inf', cutoff)
  for _, lid in ipairs(stale) do
    local raw = redis.call('HGET', meta_key, lid)
    if raw then
      local ok, meta = pcall(cjson.decode, raw)
      if ok and type(meta) == 'table' and meta['ttsEnabled'] == true and meta['preferredLang'] then
        local lang = tostring(meta['preferredLang'])
        if lang ~= '' then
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


def listeners_key(room_id: str) -> str:
    return f"room:{room_id}:listeners"


def listener_meta_key(room_id: str) -> str:
    return f"room:{room_id}:listener_meta"


def tts_count_key(room_id: str) -> str:
    return f"room:{room_id}:tts_count"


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
            if not raw:
                continue
            try:
                meta = json.loads(raw)
                if (
                    isinstance(meta, dict)
                    and meta.get("ttsEnabled") is True
                    and meta.get("preferredLang")
                ):
                    lang = str(meta["preferredLang"])
                    nv = await redis_client.hincrby(t_key, lang, -1)
                    if nv < 0:
                        await redis_client.hset(t_key, lang, "0")
            except ValueError:
                continue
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
