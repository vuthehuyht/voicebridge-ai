"""Crash-safe Redis journal of metered usage not yet flushed to PostgreSQL (FR-502).

Every 1s billing tick deducts the live Redis wallet and, in the same Lua script, adds the
tick's usage to `wallet:{hostId}:journal:<roomId>` (same hash slot as the wallet, so both
happen or neither does). A flush then:

1. claims the journal: it is renamed to `...:journal_inflight:<roomId>` and tagged with a
   random `token` (a claim left by a flush that died is returned again instead);
2. writes one `usage_ledger` row carrying that token as `flush_token` (unique), and commits;
3. acks the claim, deleting the inflight key.

A worker that dies anywhere in between leaves the usage in Redis, and whoever claims it next
(the room's next ingest session, any REST room transition, or the hourly `CreditSweepWorker`)
finishes the flush. The unique
`flush_token` turns a retried or concurrent write of the same claim into a no-op, so usage
is never billed twice.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal

import redis.asyncio as aioredis

from app.utils.credits import TWO_DP

# Long enough to outlive any outage a host can come back from; a journal no one recovers
# is logged by the next flush attempt and otherwise expires.
USAGE_JOURNAL_TTL_SECONDS = 7 * 86400

# Journal field prefix holding the last batch seq each billing session wrote into it.
SESSION_SEQ_PREFIX = "s:"
# Seq-hash field prefix holding the highest batch seq of a session any claim has taken.
CLAIMED_SEQ_PREFIX = "claimed:"

_CENTS = Decimal("100")
_MICROS = Decimal("1000000")

# Journal hash fields. Amounts are integers (cents, microseconds) so HINCRBY stays exact.
_F_CREDITS = "credits_cents"
_F_AUDIO = "audio_us"
_F_MT = "mt_chars"
_F_MT_PARTIAL = "mt_partial_chars"
_F_TTS = "tts_chars"
_F_LISTENER = "listener_seconds"
_F_FANOUT = "fanout_events"
_F_PEAK_LISTENERS = "peak_listeners"
LANG_LISTENER_PREFIX = "l:"

# KEYS: journal, inflight, seq hash. ARGV: token, TTL.
# Returns the inflight claim as a flat field/value list (empty when there is nothing to claim);
# the last element is "1" when the claim was left by an earlier flush that never acked it.
# A new claim also raises `claimed:<sessionId>` in the seq hash to the highest batch seq it
# took from each billing session (journal fields `s:<sessionId>`): whoever holds the claim
# bills those batches, so a session must never journal them again after a Redis data loss.
_LUA_CLAIM = """
if redis.call('EXISTS', KEYS[2]) == 1 then
  local claim = redis.call('HGETALL', KEYS[2])
  table.insert(claim, '1')
  return claim
end
if redis.call('EXISTS', KEYS[1]) == 0 then
  return {}
end
local ttl = tonumber(ARGV[2])
redis.call('RENAME', KEYS[1], KEYS[2])
redis.call('HSET', KEYS[2], 'token', ARGV[1])
redis.call('EXPIRE', KEYS[2], ttl)
local claim = redis.call('HGETALL', KEYS[2])
for i = 1, #claim, 2 do
  if string.sub(claim[i], 1, 2) == 's:' then
    local marker = 'claimed:' .. string.sub(claim[i], 3)
    if tonumber(claim[i + 1]) > tonumber(redis.call('HGET', KEYS[3], marker) or '0') then
      redis.call('HSET', KEYS[3], marker, claim[i + 1])
    end
  end
end
redis.call('EXPIRE', KEYS[3], ttl)
table.insert(claim, '0')
return claim
"""

# KEYS: inflight. ARGV: token. Only the claim that was written may be dropped.
_LUA_ACK = """
if redis.call('HGET', KEYS[1], 'token') == ARGV[1] then
  return redis.call('DEL', KEYS[1])
end
return 0
"""


def usage_journal_key(host_id: str, room_id: str) -> str:
    """Usage metered (and deducted in Redis) since the room's last claimed flush."""
    return f"wallet:{{{host_id}}}:journal:{room_id}"


def usage_journal_inflight_key(host_id: str, room_id: str) -> str:
    """The claimed window a flush is writing to PostgreSQL."""
    return f"wallet:{{{host_id}}}:journal_inflight:{room_id}"


def usage_journal_seq_key(host_id: str, room_id: str) -> str:
    """Last batch sequence applied per billing session, so a resent batch is not added twice."""
    return f"wallet:{{{host_id}}}:journal_seq:{room_id}"


@dataclass(frozen=True)
class JournalBatch:
    """Usage metered since the previous batch; `credits` is also what Redis deducts with it."""

    seq: int
    started_at: datetime
    ended_at: datetime
    credits: Decimal
    audio_seconds: Decimal
    mt_chars: int
    mt_partial_chars: int
    tts_chars: int
    listener_seconds: int
    fanout_events: int
    peak_listeners: int = 0
    language_listener_seconds: dict[str, int] = field(default_factory=dict)

    def increments(self) -> list[str]:
        """Flat `field, integer increment` pairs for the journal Lua script."""
        pairs: dict[str, int] = {
            _F_CREDITS: int((self.credits * _CENTS).to_integral_value(ROUND_HALF_UP)),
            _F_AUDIO: int((self.audio_seconds * _MICROS).to_integral_value(ROUND_HALF_UP)),
            _F_MT: self.mt_chars,
            _F_MT_PARTIAL: self.mt_partial_chars,
            _F_TTS: self.tts_chars,
            _F_LISTENER: self.listener_seconds,
            _F_FANOUT: self.fanout_events,
        }
        for lang, seconds in self.language_listener_seconds.items():
            if lang and seconds > 0:
                pairs[f"{LANG_LISTENER_PREFIX}{lang}"] = (
                    pairs.get(f"{LANG_LISTENER_PREFIX}{lang}", 0) + seconds
                )
        return [
            item
            for field_name, value in pairs.items()
            if value
            for item in (field_name, str(value))
        ]


@dataclass(frozen=True)
class JournalClaim:
    """One journal window claimed for a PostgreSQL flush."""

    token: str
    resumed: bool
    start_time: datetime
    end_time: datetime
    credits: Decimal
    audio_seconds: Decimal
    mt_chars: int
    mt_partial_chars: int
    tts_chars: int
    listener_seconds: int
    fanout_events: int
    # Highest batch seq the claim holds per billing session id.
    session_seqs: dict[str, int]
    peak_listeners: int = 0
    language_listener_seconds: dict[str, int] = field(default_factory=dict)


def _as_str(value: object) -> str:
    return value.decode("utf-8") if isinstance(value, bytes) else str(value)


def _parse_time(raw: str | None, fallback: datetime) -> datetime:
    if not raw:
        return fallback
    parsed = datetime.fromisoformat(raw)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _parse_claim(reply: list[object], now: datetime) -> JournalClaim:
    *flat, resumed_flag = (_as_str(item) for item in reply)
    fields = dict(zip(flat[0::2], flat[1::2], strict=True))

    def count(name: str) -> int:
        return int(fields.get(name, "0"))

    # The window spans the metered batches, not the time the claim happened to run: a journal
    # recovered hours after a crash still reports the seconds it actually covers.
    start = _parse_time(fields.get("started_at"), now)
    return JournalClaim(
        token=fields["token"],
        resumed=resumed_flag == "1",
        start_time=start,
        end_time=max(start, _parse_time(fields.get("last_at"), now)),
        credits=(Decimal(count(_F_CREDITS)) / _CENTS).quantize(TWO_DP),
        audio_seconds=Decimal(count(_F_AUDIO)) / _MICROS,
        mt_chars=count(_F_MT),
        mt_partial_chars=count(_F_MT_PARTIAL),
        tts_chars=count(_F_TTS),
        listener_seconds=count(_F_LISTENER),
        fanout_events=count(_F_FANOUT),
        session_seqs={
            name[len(SESSION_SEQ_PREFIX) :]: int(value)
            for name, value in fields.items()
            if name.startswith(SESSION_SEQ_PREFIX)
        },
        peak_listeners=count(_F_PEAK_LISTENERS),
        language_listener_seconds={
            name[len(LANG_LISTENER_PREFIX) :]: int(value)
            for name, value in fields.items()
            if name.startswith(LANG_LISTENER_PREFIX) and int(value) > 0
        },
    )


class UsageJournal:
    """Claim and acknowledge a room's journaled usage (writes happen in the wallet Lua)."""

    def __init__(self, redis_client: aioredis.Redis) -> None:
        self._redis = redis_client

    async def claim(self, host_id: str, room_id: str) -> JournalClaim | None:
        """Claim the room's unflushed usage, or the claim an earlier flush never acked."""
        now = datetime.now(UTC)
        reply = await self._redis.eval(
            _LUA_CLAIM,
            3,
            usage_journal_key(host_id, room_id),
            usage_journal_inflight_key(host_id, room_id),
            usage_journal_seq_key(host_id, room_id),
            uuid.uuid4().hex,
            str(USAGE_JOURNAL_TTL_SECONDS),
        )
        if not reply:
            return None
        return _parse_claim(list(reply), now)

    async def has_unflushed(self, host_id: str, room_id: str) -> bool:
        """Whether the room has journaled usage or an unacked claim (cheap pre-check)."""
        return bool(
            await self._redis.exists(
                usage_journal_key(host_id, room_id),
                usage_journal_inflight_key(host_id, room_id),
            )
        )

    async def ack(self, host_id: str, room_id: str, token: str) -> None:
        """Drop a claim once its `usage_ledger` row is committed."""
        await self._redis.eval(_LUA_ACK, 1, usage_journal_inflight_key(host_id, room_id), token)
