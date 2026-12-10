"""Shared atomic listener presence pruning and active-count helpers.

Used by both RoomService (HTTP join/heartbeat/read paths) and RoomBillingSession
(1-second billing tick) so stale listeners (>90s without heartbeat) are evicted and
`room:{roomId}:tts_count` drops to 0 even after all listeners leave.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Awaitable, Callable, Sequence
from typing import Any, cast

import redis.asyncio as aioredis
from redis.exceptions import RedisError, ResponseError

logger = logging.getLogger(__name__)

# >60s so background browser tabs (which throttle setInterval to ~60s) are not pruned while active.
LISTENER_PRESENCE_TTL_SECONDS = 90

# Atomic Redis Lua scripts prevent TOCTOU races on maxListeners, tts_count, and lang_count drift.
LUA_PRUNE_HELPER = """
local function prune_stale(listeners_key, meta_key, tts_key, lang_key, cutoff)
  local stale = redis.call('ZRANGEBYSCORE', listeners_key, '-inf', cutoff)
  for _, lid in ipairs(stale) do
    local raw = redis.call('HGET', meta_key, lid)
    if raw then
      local ok, meta = pcall(cjson.decode, raw)
      if ok and type(meta) == 'table' then
        local lang = meta['preferredLang']
        if type(lang) == 'string' and lang ~= '' then
          if meta['ttsEnabled'] == true then
            local nv = redis.call('HINCRBY', tts_key, lang, -1)
            if nv < 0 then
              redis.call('HSET', tts_key, lang, 0)
            end
          end
          if lang_key and lang_key ~= '' then
            local lc = redis.call('HINCRBY', lang_key, lang, -1)
            if lc <= 0 then
              redis.call('HDEL', lang_key, lang)
            end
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
prune_stale(KEYS[1], KEYS[2], KEYS[3], KEYS[4], tonumber(ARGV[1]))
return redis.call('ZCARD', KEYS[1])
"""
)

LUA_PRUNE_AND_SNAPSHOT = (
    LUA_PRUNE_HELPER
    + """
prune_stale(KEYS[1], KEYS[2], KEYS[3], KEYS[4], tonumber(ARGV[1]))
local count = redis.call('ZCARD', KEYS[1])
local raw = redis.call('HGETALL', KEYS[4])
if count > 0 and #raw == 0 then
  local active = redis.call('ZRANGE', KEYS[1], 0, -1)
  for _, lid in ipairs(active) do
    local mraw = redis.call('HGET', KEYS[2], lid)
    if mraw then
      local ok, meta = pcall(cjson.decode, mraw)
      if ok and type(meta) == 'table' then
        local lang = meta['preferredLang']
        if type(lang) == 'string' and lang ~= '' then
          redis.call('HINCRBY', KEYS[4], lang, 1)
        end
      end
    end
  end
  raw = redis.call('HGETALL', KEYS[4])
end
local out = {tostring(count)}
for i = 1, #raw, 2 do
  local cnt = tonumber(raw[i + 1]) or 0
  if cnt > 0 then
    table.insert(out, raw[i])
    table.insert(out, tostring(cnt))
  end
end
return out
"""
)

LUA_REBUILD_TTS_COUNT = (
    LUA_PRUNE_HELPER
    + """
prune_stale(KEYS[1], KEYS[2], KEYS[3], KEYS[4], tonumber(ARGV[1]))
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


def lang_count_key(room_id: str) -> str:
    return f"room:{{{room_id}}}:lang_count"


def _extract_preferred_lang(raw: str | bytes | None) -> str | None:
    """Return preferredLang for any active listener regardless of ttsEnabled."""
    if not raw:
        return None
    try:
        meta = json.loads(raw)
    except ValueError:
        return None
    if isinstance(meta, dict):
        lang = meta.get("preferredLang")
        if isinstance(lang, str) and lang:
            return lang
    return None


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
    lc_key = lang_count_key(room_id)
    stale_ids = await redis_client.zrangebyscore(l_key, "-inf", cutoff)
    if stale_ids:
        raw_metas = await redis_client.hmget(m_key, *stale_ids)
        for raw in raw_metas:
            tts_lang = _extract_tts_lang(raw)
            if tts_lang is not None:
                nv = await redis_client.hincrby(t_key, tts_lang, -1)
                if nv < 0:
                    await redis_client.hset(t_key, tts_lang, "0")
            pref_lang = _extract_preferred_lang(raw)
            if pref_lang is not None:
                lc = await redis_client.hincrby(lc_key, pref_lang, -1)
                if lc <= 0:
                    await redis_client.hdel(lc_key, pref_lang)
        async with redis_client.pipeline(transaction=True) as pipe:
            pipe.zrem(l_key, *stale_ids)
            pipe.hdel(m_key, *stale_ids)
            await pipe.execute()
    return max(0, int(await redis_client.zcard(l_key)))


async def _run_presence_lua[T](
    redis_client: aioredis.Redis,
    *,
    script: str,
    room_id: str,
    cutoff: float,
    parse: Callable[[object], T],
    fallback: Callable[[], Awaitable[T]],
    on_error: T,
    action_label: str,
) -> T:
    try:
        try:
            res = await cast(
                Any,
                redis_client.eval(
                    script,
                    4,
                    listeners_key(room_id),
                    listener_meta_key(room_id),
                    tts_count_key(room_id),
                    lang_count_key(room_id),
                    str(cutoff),
                ),
            )
            return parse(res)
        except ResponseError as exc:
            if "unknown command" in str(exc).lower():
                return await fallback()
            logger.warning("Failed to %s in Redis for %s: %s", action_label, room_id, exc)
            return on_error
    except RedisError as exc:
        logger.warning("Failed to %s in Redis for %s: %s", action_label, room_id, exc)
        return on_error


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
    return await _run_presence_lua(
        redis_client,
        script=LUA_PRUNE_AND_COUNT,
        room_id=room_id,
        cutoff=cutoff,
        parse=lambda res: max(0, int(cast(Any, res))),
        fallback=lambda: prune_and_count_listeners_fallback(redis_client, room_id, cutoff),
        on_error=0,
        action_label="prune/count listeners",
    )


def _parse_snapshot_reply(reply: list[object]) -> tuple[int, dict[str, int]]:
    if not reply:
        return 0, {}
    count = max(0, int(str(reply[0])))
    langs: dict[str, int] = {}
    rest = reply[1:]
    for idx in range(0, len(rest) - 1, 2):
        raw_lang = rest[idx]
        lang = raw_lang.decode("utf-8") if isinstance(raw_lang, bytes) else str(raw_lang)
        cnt = int(str(rest[idx + 1]))
        if lang and cnt > 0:
            langs[lang] = cnt
    return count, langs


async def prune_and_snapshot_listeners_fallback(
    redis_client: aioredis.Redis,
    room_id: str,
    cutoff: float,
) -> tuple[int, dict[str, int]]:
    """Fallback when running against fakeredis without Lua: prune and read O(langs) hash."""
    active_count = await prune_and_count_listeners_fallback(redis_client, room_id, cutoff)
    if active_count == 0:
        return 0, {}

    lc_key = lang_count_key(room_id)
    raw_hash = await redis_client.hgetall(lc_key)
    if not raw_hash:
        active_ids = await redis_client.zrange(listeners_key(room_id), 0, -1)
        raw_metas = await redis_client.hmget(listener_meta_key(room_id), *active_ids)
        seeded: dict[str, int] = {}
        for raw in raw_metas:
            lang = _extract_preferred_lang(raw)
            if lang is not None:
                seeded[lang] = seeded.get(lang, 0) + 1
        if seeded:
            await redis_client.hset(lc_key, mapping={k: str(v) for k, v in seeded.items()})
        return active_count, seeded

    lang_counts: dict[str, int] = {}
    for raw_k, raw_v in raw_hash.items():
        lang = raw_k.decode("utf-8") if isinstance(raw_k, bytes) else str(raw_k)
        cnt = int(raw_v)
        if lang and cnt > 0:
            lang_counts[lang] = cnt
    return active_count, lang_counts


async def prune_and_snapshot_listeners(
    redis_client: aioredis.Redis | None,
    room_id: str,
    *,
    ttl_seconds: int = LISTENER_PRESENCE_TTL_SECONDS,
    now: float | None = None,
) -> tuple[int, dict[str, int]]:
    """Atomically prune stale listeners and return (active_count, preferred_lang_counts)."""
    if redis_client is None:
        return 0, {}
    cutoff = (time.time() if now is None else now) - ttl_seconds
    return await _run_presence_lua(
        redis_client,
        script=LUA_PRUNE_AND_SNAPSHOT,
        room_id=room_id,
        cutoff=cutoff,
        parse=lambda res: _parse_snapshot_reply(list(cast(Any, res)) if res else []),
        fallback=lambda: prune_and_snapshot_listeners_fallback(redis_client, room_id, cutoff),
        on_error=(0, {}),
        action_label="snapshot listeners",
    )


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
    return await _run_presence_lua(
        redis_client,
        script=LUA_REBUILD_TTS_COUNT,
        room_id=room_id,
        cutoff=cutoff,
        parse=lambda res: max(0, int(cast(Any, res))),
        fallback=lambda: rebuild_tts_count_from_listeners_fallback(redis_client, room_id, cutoff),
        on_error=None,
        action_label="rebuild tts_count",
    )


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


async def count_online_listeners(
    redis_client: aioredis.Redis,
    room_ids: Sequence[str],
    *,
    cutoff: float,
    batch_size: int = 200,
) -> int | None:
    """Count online listeners across active rooms via batched Redis ZCOUNT pipelines.

    Returns `None` when Redis fails so callers avoid reporting false zero gauges.
    """
    if not room_ids:
        return 0
    total = 0
    for start in range(0, len(room_ids), batch_size):
        batch = room_ids[start : start + batch_size]
        try:
            async with redis_client.pipeline(transaction=False) as pipe:
                for room_id in batch:
                    pipe.zcount(listeners_key(room_id), f"({cutoff}", "+inf")
                counts = await pipe.execute()
            total += sum(int(count or 0) for count in counts)
        except RedisError as exc:
            logger.warning("Failed to count online listeners in Redis: %s", exc)
            return None
    return total
