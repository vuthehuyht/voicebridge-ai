"""Per-Second Credit Metering, Atomic 3-Bucket Redis Deduction & ACID Flush (EPIC-07)."""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import logging
import time
import uuid
from collections import deque
from collections.abc import Awaitable, Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal
from typing import Literal

import redis.asyncio as aioredis
from redis.exceptions import RedisError, ResponseError, WatchError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import BillingConfig, get_settings
from app.core.metrics import METRIC_BILLING_ERRORS, get_metrics_emitter
from app.models.plan import CreditLedger
from app.models.room import UsageLedger
from app.models.wallet import Wallet
from app.repositories.plan_repository import PlanRepository
from app.repositories.room_repository import RoomRepository
from app.repositories.wallet_repository import WalletRepository
from app.services.listener_presence import (
    LISTENER_PRESENCE_TTL_SECONDS,
    prune_and_snapshot_listeners,
    rebuild_tts_count_from_listeners,
    tts_count_key,
)
from app.services.usage_journal import (
    USAGE_JOURNAL_TTL_SECONDS,
    JournalBatch,
    JournalClaim,
    UsageJournal,
    usage_journal_key,
    usage_journal_seq_key,
)
from app.services.wallet_service import (
    WALLET_SEED_FLOOR_TTL_SECONDS,
    wallet_active_rooms_key,
    wallet_redis_key,
    wallet_seed_floor_key,
)
from app.utils.credits import TWO_DP, ZERO_CREDITS, ledger_bucket_breakdown

logger = logging.getLogger(__name__)

SIX_DP = Decimal("0.000001")
SECONDS_PER_MINUTE = Decimal("60")
CHARS_PER_THOUSAND = Decimal("1000")
LISTENER_SECONDS_UNIT = Decimal("6000")
LISTENER_TTL_SECONDS = LISTENER_PRESENCE_TTL_SECONDS
DEGRADATION_ENTER_MINUTES = 1.0
DEGRADATION_EXIT_MINUTES = 2.0
WALLET_REDIS_TTL_SECONDS = 86400
SEED_ATTEMPTS = 3
_INACTIVE_ROOM_STATUSES = ("ENDED", "CLOSED", "PAUSED")
# An attempt that did not credit the wallet (lock held, charge pending, card declined) must
# not be retried by every 1s tick: each attempt pre-flushes, i.e. one PG transaction and one
# usage_ledger row. The worker re-reads the Auto Top-up settings from PostgreSQL on every
# attempt, so a host who re-enables it mid-room is picked up within one cooldown.
AUTO_TOPUP_RETRY_COOLDOWN_SECONDS = 60.0

WarningLevel = Literal[
    "NONE",
    "LOW_BALANCE_WARNING",
    "GRACEFUL_DEGRADATION",
    "QUOTA_EXHAUSTED",
]

# Atomic 3-bucket deduction in Redis: promo -> plan -> topup, clamping each bucket at 0.00.
# An empty reply means the wallet key is missing (eviction, TTL lapse, node replacement): the
# caller must reseed from PostgreSQL instead of treating the absent hash as a 0.00 Cr balance.
# Never create the key here, otherwise an all-zero hash would block the reseed.
_LUA_DEDUCT_FUNCTION = """
local function deduct(key, amount, ttl)
if redis.call('EXISTS', key) == 0 then
  return {}
end
redis.call('EXPIRE', key, ttl)
if not amount or amount <= 0 then
  local p = tonumber(redis.call('HGET', key, 'promo') or '0')
  local l = tonumber(redis.call('HGET', key, 'plan') or '0')
  local t = tonumber(redis.call('HGET', key, 'topup') or '0')
  local tot = p + l + t
  return {
    string.format('%.2f', p),
    string.format('%.2f', l),
    string.format('%.2f', t),
    string.format('%.2f', tot)
  }
end

local promo = tonumber(redis.call('HGET', key, 'promo') or '0')
local plan = tonumber(redis.call('HGET', key, 'plan') or '0')
local topup = tonumber(redis.call('HGET', key, 'topup') or '0')

local rem = amount
local d_promo = math.min(promo, rem)
rem = rem - d_promo
local d_plan = math.min(plan, rem)
rem = rem - d_plan
local d_topup = math.min(topup, rem)

local n_promo = math.max(0, promo - d_promo)
local n_plan = math.max(0, plan - d_plan)
local n_topup = math.max(0, topup - d_topup)
local n_total = n_promo + n_plan + n_topup

redis.call('HSET', key,
  'promo', string.format('%.2f', n_promo),
  'plan', string.format('%.2f', n_plan),
  'topup', string.format('%.2f', n_topup),
  'total', string.format('%.2f', n_total)
)
return {
  string.format('%.2f', n_promo),
  string.format('%.2f', n_plan),
  string.format('%.2f', n_topup),
  string.format('%.2f', n_total)
}
end
"""

_LUA_DEDUCT_THREE_BUCKETS = (
    _LUA_DEDUCT_FUNCTION + "return deduct(KEYS[1], tonumber(ARGV[1]), tonumber(ARGV[2]))"
)

# KEYS: wallet, usage journal, journal seq. ARGV: amount, wallet TTL, billing session id,
# batch seq, journal TTL, batch start, batch end, peak_listeners, then `field, increment` pairs.
# The journal write and the deduction are one script, so a crash can never deduct usage that
# is not journaled. A batch at or below the session's last applied seq was already applied
# (its reply was lost): skip both halves and only read the balance back. The journal is
# written even when the wallet key is missing; the caller reseeds net of it. The reply ends
# with two values: '1' when the session had no seq recorded yet (expected on its first batch,
# later it means Redis lost the journal holding its earlier batches), then the highest seq
# of the session that a claim has taken (`claimed:<sessionId>`, see `usage_journal`).
_LUA_DEDUCT_AND_JOURNAL = (
    _LUA_DEDUCT_FUNCTION
    + """
local amount = tonumber(ARGV[1])
local ttl = tonumber(ARGV[5])
local prev = redis.call('HGET', KEYS[3], ARGV[3])
if tonumber(ARGV[4]) <= tonumber(prev or '0') then
  amount = 0
else
  redis.call('HSET', KEYS[3], ARGV[3], ARGV[4])
  redis.call('EXPIRE', KEYS[3], ttl)
  redis.call('HSETNX', KEYS[2], 'started_at', ARGV[6])
  redis.call('HSET', KEYS[2], 'last_at', ARGV[7], 's:' .. ARGV[3], ARGV[4])
  local peak = tonumber(ARGV[8] or '0')
  if peak > tonumber(redis.call('HGET', KEYS[2], 'peak_listeners') or '0') then
    redis.call('HSET', KEYS[2], 'peak_listeners', tostring(peak))
  end
  for i = 9, #ARGV, 2 do
    redis.call('HINCRBY', KEYS[2], ARGV[i], ARGV[i + 1])
  end
  redis.call('EXPIRE', KEYS[2], ttl)
end
local res = deduct(KEYS[1], amount, tonumber(ARGV[2]))
table.insert(res, prev and '0' or '1')
table.insert(res, redis.call('HGET', KEYS[3], 'claimed:' .. ARGV[3]) or '0')
return res
"""
)


# KEYS: active_rooms set, live wallet hash, seed floor. ARGV: room id, floor TTL.
# Drops the room; when it was the last one, deletes the live wallet and keeps the highest
# wallet version it held (seed 'version' or applied delta 'applied') as the seed floor.
_LUA_RELEASE_ROOM = """
redis.call('SREM', KEYS[1], ARGV[1])
if redis.call('SCARD', KEYS[1]) > 0 then
  return 0
end
local held = math.max(
  tonumber(redis.call('HGET', KEYS[2], 'version') or '-1'),
  tonumber(redis.call('HGET', KEYS[2], 'applied') or '-1')
)
if held >= 0 then
  local floor = tonumber(redis.call('GET', KEYS[3]) or '-1')
  redis.call('SET', KEYS[3], tostring(math.max(floor, held)), 'EX', tonumber(ARGV[2]))
end
redis.call('DEL', KEYS[2], KEYS[1])
return 1
"""


@dataclass(frozen=True)
class UsageSnapshot:
    """Immutable snapshot of metered usage for a flush window."""

    start_time: datetime
    end_time: datetime
    duration_seconds: Decimal
    audio_seconds: Decimal
    mt_chars: int
    tts_chars: int
    listener_seconds: int
    fanout_events: int
    # Partial re-translation characters: real MT spend (COGS) that is never billed.
    mt_partial_chars: int = 0
    peak_listeners: int = 0
    language_listener_seconds: dict[str, int] = field(default_factory=dict)


@dataclass(frozen=True)
class UsageCostResult:
    """Computed Credits and internal AWS/Azure USD COGS for a usage snapshot."""

    credits_exact: Decimal
    credits_rounded: Decimal
    stt_cost_usd: Decimal
    mt_cost_usd: Decimal
    tts_cost_usd: Decimal
    fanout_cost_usd: Decimal
    total_cost_usd: Decimal


@dataclass(frozen=True)
class RedisWalletState:
    """Live 3-bucket credit balances stored in Redis."""

    promo: Decimal
    plan: Decimal
    topup: Decimal

    @property
    def total(self) -> Decimal:
        return (self.promo + self.plan + self.topup).quantize(TWO_DP, rounding=ROUND_HALF_UP)


def compute_usage_cost(snapshot: UsageSnapshot, pricing: BillingConfig) -> UsageCostResult:
    """Apply the per-second Credit formula and parallel USD COGS calculation."""
    stt_cr = (snapshot.audio_seconds / SECONDS_PER_MINUTE) * pricing.stt_credits_per_min
    mt_cr = (Decimal(snapshot.mt_chars) / CHARS_PER_THOUSAND) * pricing.mt_credits_per_1k_chars
    tts_cr = (Decimal(snapshot.tts_chars) / CHARS_PER_THOUSAND) * pricing.tts_credits_per_1k_chars
    listener_cr = (
        Decimal(snapshot.listener_seconds) / LISTENER_SECONDS_UNIT
    ) * pricing.listener_credits_per_100_min
    credits_exact = (stt_cr + mt_cr + tts_cr + listener_cr).quantize(SIX_DP, rounding=ROUND_HALF_UP)
    credits_rounded = credits_exact.quantize(TWO_DP, rounding=ROUND_HALF_UP)

    stt_usd = (
        (snapshot.audio_seconds / SECONDS_PER_MINUTE) * pricing.stt_cogs_usd_per_min
    ).quantize(SIX_DP, rounding=ROUND_HALF_UP)
    mt_usd = (
        (Decimal(snapshot.mt_chars + snapshot.mt_partial_chars) / CHARS_PER_THOUSAND)
        * pricing.mt_cogs_usd_per_1k_chars
    ).quantize(SIX_DP, rounding=ROUND_HALF_UP)
    tts_usd = (
        (Decimal(snapshot.tts_chars) / CHARS_PER_THOUSAND) * pricing.tts_cogs_usd_per_1k_chars
    ).quantize(SIX_DP, rounding=ROUND_HALF_UP)
    fanout_usd = (
        (Decimal(snapshot.listener_seconds) / LISTENER_SECONDS_UNIT)
        * pricing.fanout_cogs_usd_per_100_min
    ).quantize(SIX_DP, rounding=ROUND_HALF_UP)
    total_usd = (stt_usd + mt_usd + tts_usd + fanout_usd).quantize(SIX_DP, rounding=ROUND_HALF_UP)
    return UsageCostResult(
        credits_exact=credits_exact,
        credits_rounded=credits_rounded,
        stt_cost_usd=stt_usd,
        mt_cost_usd=mt_usd,
        tts_cost_usd=tts_usd,
        fanout_cost_usd=fanout_usd,
        total_cost_usd=total_usd,
    )


class RoomUsageAccumulator:
    """In-memory usage meter between journal batches, with sub-cent carry-over precision.

    Usage leaves memory at most ~1s after it is metered: every tick hands it to the Redis
    usage journal as a `JournalBatch` together with the matching wallet deduction.
    """

    def __init__(
        self,
        *,
        pricing: BillingConfig,
        baseline_burn_rate_per_min: Decimal,
        now_utc: datetime | None = None,
        monotonic_now: float | None = None,
    ) -> None:
        self._pricing = pricing
        self._baseline_burn_rate = max(ZERO_CREDITS, baseline_burn_rate_per_min)
        start_dt = now_utc or datetime.now(UTC)
        mono = time.monotonic() if monotonic_now is None else monotonic_now
        self._session_started_mono = mono
        self._window_started_at = start_dt

        # Usage metered since the last journal batch
        self._win_audio_seconds = Decimal("0.00")
        self._win_mt_chars = 0
        self._win_mt_partial_chars = 0
        self._win_tts_chars = 0
        self._win_listener_seconds = 0
        self._win_fanout_events = 0
        self._win_peak_listeners = 0
        self._win_lang_listener_seconds: dict[str, int] = {}

        # Un-ticked 1s delta counters (consumed by tick_step every 1s)
        self._tick_audio_seconds = Decimal("0.00")
        self._tick_mt_chars = 0
        self._tick_tts_chars = 0
        self._tick_listener_seconds = 0

        # Sub-cent carry-over keeps 1s Redis deductions aligned with the journaled credits.
        self._carry_credits = Decimal("0.000000")
        self._unjournaled_credits = ZERO_CREDITS
        self._session_credits_exact = Decimal("0.000000")
        self._rolling_ticks: deque[tuple[float, Decimal]] = deque()

    @property
    def session_credits_used(self) -> Decimal:
        """Total credits metered in this WS session rounded to 0.01 Cr."""
        return self._session_credits_exact.quantize(TWO_DP, rounding=ROUND_HALF_UP)

    @property
    def unjournaled_credits(self) -> Decimal:
        """Whole cents metered by ticks that are not in a journal batch yet."""
        return self._unjournaled_credits

    def record_audio_seconds(self, seconds: float | Decimal) -> None:
        """Record speech audio duration (only called when vad_flag=1 and STT succeeded)."""
        sec = Decimal(str(seconds))
        if sec <= Decimal("0"):
            return
        self._win_audio_seconds += sec
        self._tick_audio_seconds += sec

    def record_mt_chars(self, chars: int) -> None:
        """Record translated characters (only called for successful MT calls)."""
        if chars <= 0:
            return
        self._win_mt_chars += chars
        self._tick_mt_chars += chars

    def record_mt_partial_chars(self, chars: int) -> None:
        """Record partial re-translation characters: counted as COGS only, never billed."""
        if chars <= 0:
            return
        self._win_mt_partial_chars += chars

    def record_tts_chars(self, chars: int) -> None:
        """Record synthesized TTS characters (only called for successful TTS + S3 upload)."""
        if chars <= 0:
            return
        self._win_tts_chars += chars
        self._tick_tts_chars += chars

    def consume_tick_delta(
        self,
        *,
        active_listeners: int,
        language_counts: dict[str, int] | None = None,
        fanout_events: int = 0,
        monotonic_now: float | None = None,
    ) -> tuple[Decimal, Decimal]:
        """Advance 1-second tick, returning (deductible_0_01_cr, burn_rate_per_min_cr)."""
        mono = time.monotonic() if monotonic_now is None else monotonic_now
        listeners = max(0, active_listeners)
        self._win_listener_seconds += listeners
        self._win_peak_listeners = max(self._win_peak_listeners, listeners)
        if language_counts:
            for lang, cnt in language_counts.items():
                if lang and cnt > 0:
                    self._win_lang_listener_seconds[lang] = (
                        self._win_lang_listener_seconds.get(lang, 0) + cnt
                    )
        self._win_fanout_events += max(0, fanout_events)
        self._tick_listener_seconds += listeners

        tick_snapshot = UsageSnapshot(
            start_time=self._window_started_at,
            end_time=self._window_started_at,
            duration_seconds=Decimal("1.00"),
            audio_seconds=self._tick_audio_seconds,
            mt_chars=self._tick_mt_chars,
            tts_chars=self._tick_tts_chars,
            listener_seconds=self._tick_listener_seconds,
            fanout_events=0,
        )
        self._tick_audio_seconds = Decimal("0.00")
        self._tick_mt_chars = 0
        self._tick_tts_chars = 0
        self._tick_listener_seconds = 0

        cost = compute_usage_cost(tick_snapshot, self._pricing)
        self._session_credits_exact += cost.credits_exact

        available = self._carry_credits + cost.credits_exact
        deductible = available.quantize(TWO_DP, rounding=ROUND_DOWN)
        self._carry_credits = available - deductible
        self._unjournaled_credits += deductible

        self._rolling_ticks.append((mono, cost.credits_exact))
        cutoff = mono - float(self._pricing.burn_rate_window_seconds)
        while self._rolling_ticks and self._rolling_ticks[0][0] < cutoff:
            self._rolling_ticks.popleft()

        burn_rate = self.compute_burn_rate_per_min(monotonic_now=mono)
        return deductible, burn_rate

    def compute_burn_rate_per_min(self, *, monotonic_now: float | None = None) -> Decimal:
        """Compute rolling Cr/min burn rate, falling back to baseline during warmup/silence."""
        mono = time.monotonic() if monotonic_now is None else monotonic_now
        elapsed_session = mono - self._session_started_mono
        if elapsed_session < 15.0 or not self._rolling_ticks:
            return self._baseline_burn_rate

        rolling_sum = sum((item[1] for item in self._rolling_ticks), Decimal("0"))
        if rolling_sum <= Decimal("0"):
            return self._baseline_burn_rate

        window_span = min(float(self._pricing.burn_rate_window_seconds), max(1.0, elapsed_session))
        per_min = (rolling_sum / Decimal(str(window_span))) * SECONDS_PER_MINUTE
        return per_min.quantize(TWO_DP, rounding=ROUND_HALF_UP)

    def take_journal_batch(
        self,
        *,
        seq: int,
        final: bool = False,
        now_utc: datetime | None = None,
    ) -> JournalBatch | None:
        """Hand usage metered since the last batch to the journal, or None when there is none.

        `credits` is the exact sum of the 1s whole-cent deductions, so journaled credits never
        drift from Redis. Only `final=True` also rounds the sub-cent carry-over (`ROUND_HALF_UP`),
        which Redis deducts together with the batch.
        """
        end_dt = now_utc or datetime.now(UTC)
        final_carry = ZERO_CREDITS
        if final and self._carry_credits > Decimal("0"):
            final_carry = self._carry_credits.quantize(TWO_DP, rounding=ROUND_HALF_UP)
            self._carry_credits = Decimal("0.000000")

        credits = (self._unjournaled_credits + final_carry).quantize(TWO_DP, rounding=ROUND_HALF_UP)
        has_usage = (
            self._win_audio_seconds > Decimal("0")
            or self._win_mt_chars > 0
            or self._win_mt_partial_chars > 0
            or self._win_tts_chars > 0
            or self._win_listener_seconds > 0
            or credits > ZERO_CREDITS
        )
        if not has_usage:
            return None

        batch = JournalBatch(
            seq=seq,
            started_at=self._window_started_at,
            ended_at=end_dt,
            credits=credits,
            audio_seconds=self._win_audio_seconds,
            mt_chars=self._win_mt_chars,
            mt_partial_chars=self._win_mt_partial_chars,
            tts_chars=self._win_tts_chars,
            listener_seconds=self._win_listener_seconds,
            fanout_events=self._win_fanout_events,
            peak_listeners=self._win_peak_listeners,
            language_listener_seconds=dict(self._win_lang_listener_seconds),
        )
        self._window_started_at = end_dt
        self._win_audio_seconds = Decimal("0.00")
        self._win_mt_chars = 0
        self._win_mt_partial_chars = 0
        self._win_tts_chars = 0
        self._win_listener_seconds = 0
        self._win_fanout_events = 0
        self._win_peak_listeners = 0
        self._win_lang_listener_seconds = {}
        self._unjournaled_credits = ZERO_CREDITS
        return batch


def _deduct_in_flush_order(wallet: Wallet, amount: Decimal) -> tuple[Decimal, Decimal, Decimal]:
    """Wallet buckets after deducting `amount` promo -> plan -> topup, as a flush would."""
    remaining = amount
    buckets: list[Decimal] = []
    for raw in (wallet.promo_credits, wallet.plan_credits, wallet.topup_credits):
        balance = Decimal(raw or ZERO_CREDITS)
        taken = min(balance, remaining)
        remaining -= taken
        buckets.append(balance - taken)
    return buckets[0], buckets[1], buckets[2]


async def seed_live_wallet_from_postgres(
    ledger: RedisWalletLedger,
    *,
    host_id: str,
    room_id: str,
    load_wallet: Callable[[], Awaitable[Wallet | None]],
    unflushed: Decimal = ZERO_CREDITS,
) -> bool:
    """Seed the live Redis wallet from a fresh PostgreSQL read minus this room's unflushed usage.

    Retries while the read is older than a change that missed the live wallet; a read taken
    after that change committed always passes, so one retry is normally enough.
    """
    for attempt in range(1, SEED_ATTEMPTS + 1):
        wallet = await load_wallet()
        if wallet is None:
            logger.error("Cannot seed Redis wallet: no PG wallet for host %s", host_id)
            return False
        last_attempt = attempt == SEED_ATTEMPTS
        if last_attempt:
            # A floor no fresh read reaches cannot be from a committed change; seeding from
            # PostgreSQL beats leaving no live wallet (which closes the room as out of credit).
            logger.error(
                "Redis wallet seed floor for host %s never reached; seeding anyway", host_id
            )
        promo, plan, topup = _deduct_in_flush_order(wallet, unflushed)
        if await ledger.ensure_initialized(
            host_id=host_id,
            room_id=room_id,
            promo=promo,
            plan=plan,
            topup=topup,
            version=wallet.version,
            ignore_floor=last_attempt,
        ):
            return True
    return False


def _wallet_state_from_reply(res: list[object] | None) -> RedisWalletState | None:
    if not res:
        return None
    return RedisWalletState(
        promo=Decimal(str(res[0])),
        plan=Decimal(str(res[1])),
        topup=Decimal(str(res[2])),
    )


@dataclass(frozen=True)
class JournalWrite:
    """Reply of one deduct-and-journal call."""

    # Live wallet after the deduction; None when its key is missing (reseed it).
    state: RedisWalletState | None
    # The session had no seq recorded before this batch.
    seq_missing: bool
    # Highest seq of the session any claim has taken so far.
    claimed_seq: int


class RedisWalletLedger:
    """Atomic 3-bucket Redis wallet operations supporting concurrent rooms per Host."""

    def __init__(self, redis_client: aioredis.Redis) -> None:
        self._redis = redis_client

    async def ensure_initialized(
        self,
        *,
        host_id: str,
        room_id: str,
        promo: Decimal,
        plan: Decimal,
        topup: Decimal,
        version: int,
        ignore_floor: bool = False,
    ) -> bool:
        """Register room in active_rooms and seed wallet:{hostId}:credits if not present.

        `version` is the wallet row version the balances were read at. Returns False, without
        seeding, when a wallet change newer than that snapshot was committed while no live
        wallet existed (its Redis delta had nowhere to go): re-read PostgreSQL and retry.
        """
        active_key = wallet_active_rooms_key(host_id)
        wallet_key = wallet_redis_key(host_id)
        floor_key = wallet_seed_floor_key(host_id)
        await self._redis.sadd(active_key, room_id)
        await self._redis.expire(active_key, WALLET_REDIS_TTL_SECONDS)

        total = (promo + plan + topup).quantize(TWO_DP, rounding=ROUND_HALF_UP)
        async with self._redis.pipeline(transaction=True) as pipe:
            while True:
                try:
                    await pipe.watch(wallet_key, floor_key)
                    if await pipe.exists(wallet_key):
                        await pipe.unwatch()  # type: ignore[no-untyped-call]
                        await self._redis.expire(wallet_key, WALLET_REDIS_TTL_SECONDS)
                        return True
                    if not ignore_floor and int(await pipe.get(floor_key) or -1) > version:
                        await pipe.unwatch()  # type: ignore[no-untyped-call]
                        return False
                    pipe.multi()  # type: ignore[no-untyped-call]
                    pipe.hset(
                        wallet_key,
                        mapping={
                            "promo": f"{promo:.2f}",
                            "plan": f"{plan:.2f}",
                            "topup": f"{topup:.2f}",
                            "total": f"{total:.2f}",
                            "version": str(version),
                        },
                    )
                    pipe.expire(wallet_key, WALLET_REDIS_TTL_SECONDS)
                    await pipe.execute()
                    return True
                except WatchError:
                    continue

    async def read_state(self, host_id: str) -> RedisWalletState | None:
        """Read current 3-bucket balances from Redis if present."""
        raw = await self._redis.hgetall(wallet_redis_key(host_id))
        if not raw:
            return None
        return RedisWalletState(
            promo=Decimal(str(raw.get("promo", "0.00"))).quantize(TWO_DP, rounding=ROUND_HALF_UP),
            plan=Decimal(str(raw.get("plan", "0.00"))).quantize(TWO_DP, rounding=ROUND_HALF_UP),
            topup=Decimal(str(raw.get("topup", "0.00"))).quantize(TWO_DP, rounding=ROUND_HALF_UP),
        )

    async def deduct_atomic(self, host_id: str, amount: Decimal) -> RedisWalletState | None:
        """Atomically deduct `amount` from promo -> plan -> topup, clamping at 0.00.

        Returns None when the wallet cache key does not exist, so callers can reseed it.
        """
        key = wallet_redis_key(host_id)
        normalized = max(ZERO_CREDITS, amount).quantize(TWO_DP, rounding=ROUND_HALF_UP)
        try:
            res = await self._redis.eval(
                _LUA_DEDUCT_THREE_BUCKETS,
                1,
                key,
                f"{normalized:.2f}",
                str(WALLET_REDIS_TTL_SECONDS),
            )
            return _wallet_state_from_reply(res)
        except ResponseError as exc:
            if "unknown command" not in str(exc).lower():
                raise
            return await self._deduct_watch_fallback(key, normalized)

    async def deduct_and_journal(
        self,
        host_id: str,
        room_id: str,
        session_id: str,
        batch: JournalBatch,
        *,
        deduct: bool = True,
    ) -> JournalWrite:
        """Deduct `batch.credits` and add the batch to the room's usage journal atomically.

        Resending a batch whose reply was lost is safe: the script skips a `seq` the billing
        session already applied. `deduct=False` only journals (rewriting a lost journal).
        """
        res = await self._redis.eval(
            _LUA_DEDUCT_AND_JOURNAL,
            3,
            wallet_redis_key(host_id),
            usage_journal_key(host_id, room_id),
            usage_journal_seq_key(host_id, room_id),
            f"{batch.credits:.2f}" if deduct else "0.00",
            str(WALLET_REDIS_TTL_SECONDS),
            session_id,
            str(batch.seq),
            str(USAGE_JOURNAL_TTL_SECONDS),
            batch.started_at.isoformat(),
            batch.ended_at.isoformat(),
            str(batch.peak_listeners),
            *batch.increments(),
        )
        *wallet, seq_missing, claimed = res
        return JournalWrite(
            state=_wallet_state_from_reply(wallet),
            seq_missing=seq_missing in ("1", b"1"),
            claimed_seq=int(claimed),
        )

    async def _deduct_watch_fallback(self, key: str, amount: Decimal) -> RedisWalletState | None:
        """WATCH/MULTI/EXEC fallback when Lua EVAL is unavailable (e.g. fakeredis)."""
        async with self._redis.pipeline(transaction=True) as pipe:
            while True:
                try:
                    await pipe.watch(key)
                    raw = await pipe.hgetall(key)
                    if not raw:
                        await pipe.unwatch()  # type: ignore[no-untyped-call]
                        return None
                    promo = Decimal(str(raw.get("promo", "0.00"))).quantize(
                        TWO_DP, rounding=ROUND_HALF_UP
                    )
                    plan = Decimal(str(raw.get("plan", "0.00"))).quantize(
                        TWO_DP, rounding=ROUND_HALF_UP
                    )
                    topup = Decimal(str(raw.get("topup", "0.00"))).quantize(
                        TWO_DP, rounding=ROUND_HALF_UP
                    )

                    if amount > ZERO_CREDITS:
                        rem = amount
                        d_promo = min(promo, rem)
                        rem -= d_promo
                        d_plan = min(plan, rem)
                        rem -= d_plan
                        d_topup = min(topup, rem)
                        promo = max(ZERO_CREDITS, promo - d_promo)
                        plan = max(ZERO_CREDITS, plan - d_plan)
                        topup = max(ZERO_CREDITS, topup - d_topup)

                    total = (promo + plan + topup).quantize(TWO_DP, rounding=ROUND_HALF_UP)
                    pipe.multi()  # type: ignore[no-untyped-call]
                    pipe.hset(
                        key,
                        mapping={
                            "promo": f"{promo:.2f}",
                            "plan": f"{plan:.2f}",
                            "topup": f"{topup:.2f}",
                            "total": f"{total:.2f}",
                        },
                    )
                    pipe.expire(key, WALLET_REDIS_TTL_SECONDS)
                    await pipe.execute()
                    return RedisWalletState(promo=promo, plan=plan, topup=topup)
                except WatchError:
                    continue

    async def release_room(self, host_id: str, room_id: str) -> None:
        """Remove room from active_rooms; delete Redis wallet cache only if no rooms remain.

        Deleting the cache raises the seed floor to every wallet version it held, so a room
        that read its PG snapshot before those changes re-reads PostgreSQL instead of seeding
        a balance without them.
        """
        keys = (
            wallet_active_rooms_key(host_id),
            wallet_redis_key(host_id),
            wallet_seed_floor_key(host_id),
        )
        try:
            await self._redis.eval(
                _LUA_RELEASE_ROOM, 3, *keys, room_id, str(WALLET_SEED_FLOOR_TTL_SECONDS)
            )
        except ResponseError as exc:
            if "unknown command" not in str(exc).lower():
                raise
            await self._release_room_watch_fallback(*keys, room_id)

    async def _release_room_watch_fallback(
        self, active_key: str, wallet_key: str, floor_key: str, room_id: str
    ) -> None:
        """WATCH/MULTI/EXEC fallback when Lua EVAL is unavailable."""
        await self._redis.srem(active_key, room_id)
        async with self._redis.pipeline(transaction=True) as pipe:
            while True:
                try:
                    await pipe.watch(active_key, wallet_key, floor_key)
                    if int(await pipe.scard(active_key)) > 0:
                        await pipe.unwatch()  # type: ignore[no-untyped-call]
                        return
                    raw = await pipe.hgetall(wallet_key)
                    held = max(int(raw.get("version", -1)), int(raw.get("applied", -1)))
                    floor = int(await pipe.get(floor_key) or -1)
                    pipe.multi()  # type: ignore[no-untyped-call]
                    if held >= 0:
                        pipe.set(floor_key, str(max(floor, held)), ex=WALLET_SEED_FLOOR_TTL_SECONDS)
                    pipe.delete(wallet_key, active_key)
                    await pipe.execute()
                    return
                except WatchError:
                    continue


async def write_room_usage_credit_ledger(
    db: AsyncSession,
    *,
    room_id: str,
    host_id: str,
) -> CreditLedger | None:
    """Idempotently upsert 1 aggregated ROOM_USAGE row into credit_ledger on END_ROOM.

    REST END_ROOM and the WS release() both call this. The room row lock makes the later
    writer wait for the earlier one to commit, so it finds that row and updates it with a sum
    that includes every flush committed so far, instead of inserting a duplicate.
    """
    await RoomRepository(session=db).lock_for_update(room_id)
    wallet_repo = WalletRepository(session=db)
    total_deducted, breakdown = await wallet_repo.sum_usage_ledgers_for_room(room_id)
    if total_deducted <= ZERO_CREDITS:
        return None

    wallet = await wallet_repo.get_by_host_id(host_id)
    balance_after = wallet.total_credits if wallet is not None else ZERO_CREDITS
    bucket_breakdown = ledger_bucket_breakdown(
        promo=-max(breakdown["promo"], ZERO_CREDITS),
        plan=-max(breakdown["plan"], ZERO_CREDITS),
        topup=-max(breakdown["topup"], ZERO_CREDITS),
    )

    existing_stmt = select(CreditLedger).where(
        CreditLedger.host_id == host_id,
        CreditLedger.event_type == "ROOM_USAGE",
        CreditLedger.reference_id == room_id,
    )
    existing = (await db.execute(existing_stmt)).scalar_one_or_none()
    if existing is not None:
        if (
            existing.credits_delta != -total_deducted
            or existing.bucket_breakdown != bucket_breakdown
        ):
            existing.credits_delta = -total_deducted
            existing.bucket_breakdown = bucket_breakdown
            existing.balance_after = balance_after
            await db.flush()
        return existing

    plan_repo = PlanRepository(session=db)
    entry = CreditLedger(
        host_id=host_id,
        event_type="ROOM_USAGE",
        reference_id=room_id,
        description=f"Session usage for room {room_id}",
        credits_delta=-total_deducted,
        bucket_breakdown=bucket_breakdown,
        balance_after=balance_after,
    )
    return await plan_repo.record_credit_ledger(entry)


def _claim_snapshot(claim: JournalClaim) -> UsageSnapshot:
    duration = Decimal(str((claim.end_time - claim.start_time).total_seconds()))
    return UsageSnapshot(
        start_time=claim.start_time,
        end_time=claim.end_time,
        duration_seconds=duration.quantize(TWO_DP, rounding=ROUND_HALF_UP),
        audio_seconds=claim.audio_seconds.quantize(TWO_DP, rounding=ROUND_HALF_UP),
        mt_chars=claim.mt_chars,
        tts_chars=claim.tts_chars,
        listener_seconds=claim.listener_seconds,
        fanout_events=claim.fanout_events,
        mt_partial_chars=claim.mt_partial_chars,
        peak_listeners=claim.peak_listeners,
        language_listener_seconds=dict(claim.language_listener_seconds),
    )


async def write_usage_window(
    db: AsyncSession,
    *,
    host_id: str,
    room_id: str,
    snapshot: UsageSnapshot,
    credits_to_flush: Decimal,
    cap_to_balance: bool,
    pricing: BillingConfig,
    flush_token: str,
    journal_seqs: dict[str, int] | None = None,
) -> UsageLedger:
    """Stage one flush window (wallet, usage_ledger, room total) in the caller's transaction."""
    cost = compute_usage_cost(snapshot, pricing)
    wallet_repo = WalletRepository(session=db)
    room_repo = RoomRepository(session=db)
    if credits_to_flush > ZERO_CREDITS:
        _, breakdown = await wallet_repo.deduct_credits_atomic(
            host_id,
            credits_to_flush,
            cap_to_balance=cap_to_balance,
        )
    else:
        breakdown = {
            "promo": ZERO_CREDITS,
            "plan": ZERO_CREDITS,
            "topup": ZERO_CREDITS,
        }
    actual_deducted = (breakdown["promo"] + breakdown["plan"] + breakdown["topup"]).quantize(
        TWO_DP, rounding=ROUND_HALF_UP
    )

    # Locked after the wallet (the order every flush takes) so concurrent sessions of one
    # room never both take max + 1.
    await room_repo.lock_for_update(room_id)
    interval_index = await wallet_repo.get_next_usage_interval_index(room_id)
    ledger = UsageLedger(
        room_id=room_id,
        interval_index=interval_index,
        flush_token=flush_token,
        journal_seqs=journal_seqs or None,
        start_time=snapshot.start_time,
        end_time=snapshot.end_time,
        duration_seconds=snapshot.duration_seconds,
        listener_seconds=snapshot.listener_seconds,
        peak_listeners=snapshot.peak_listeners,
        language_listener_seconds=dict(snapshot.language_listener_seconds),
        audio_seconds=snapshot.audio_seconds,
        stt_cost=cost.stt_cost_usd,
        mt_character_count=snapshot.mt_chars,
        mt_cost=cost.mt_cost_usd,
        tts_character_count=snapshot.tts_chars,
        tts_cost=cost.tts_cost_usd,
        fanout_event_count=snapshot.fanout_events,
        fanout_cost=cost.fanout_cost_usd,
        total_cost=cost.total_cost_usd,
        credits_deducted=actual_deducted,
        deducted_breakdown={
            "promo": f"{breakdown['promo']:.2f}",
            "plan": f"{breakdown['plan']:.2f}",
            "topup": f"{breakdown['topup']:.2f}",
        },
    )
    saved_ledger = await room_repo.record_usage_ledger(ledger)

    room = await room_repo.get_by_id(room_id)
    if room is not None:
        room.total_credits_used = (
            Decimal(room.total_credits_used or ZERO_CREDITS) + actual_deducted
        ).quantize(TWO_DP, rounding=ROUND_HALF_UP)

    return saved_ledger


OpenDb = Callable[[], AbstractAsyncContextManager[AsyncSession]]


async def _commit_claim(
    open_db: OpenDb,
    claim: JournalClaim,
    *,
    host_id: str,
    room_id: str,
    pricing: BillingConfig,
    cap_to_balance: bool,
) -> UsageLedger | None:
    """Commit a claim's `usage_ledger` row once; None when an earlier attempt already did."""
    async with open_db() as db:
        room_repo = RoomRepository(session=db)
        if await room_repo.usage_ledger_exists_for_flush_token(claim.token):
            return None
        try:
            row = await write_usage_window(
                db,
                host_id=host_id,
                room_id=room_id,
                snapshot=_claim_snapshot(claim),
                credits_to_flush=claim.credits,
                cap_to_balance=cap_to_balance,
                pricing=pricing,
                flush_token=claim.token,
                journal_seqs=claim.session_seqs,
            )
            await db.commit()
            return row
        except IntegrityError:
            await db.rollback()
            # Another task flushing the same claim committed first: nothing left to bill.
            if await room_repo.usage_ledger_exists_for_flush_token(claim.token):
                return None
            raise


async def commit_journal_claim(
    journal: UsageJournal,
    open_db: OpenDb,
    claim: JournalClaim,
    *,
    host_id: str,
    room_id: str,
    pricing: BillingConfig,
    cap_to_balance: bool,
) -> UsageLedger | None:
    """Commit a claim to PostgreSQL, then ack it; a failure leaves it in Redis for a retry."""
    row = await _commit_claim(
        open_db,
        claim,
        host_id=host_id,
        room_id=room_id,
        pricing=pricing,
        cap_to_balance=cap_to_balance,
    )
    await journal.ack(host_id, room_id, claim.token)
    return row


@dataclass(frozen=True)
class JournalFlushResult:
    """Claims a journal flush committed (or found committed) and the last row it wrote."""

    claims: tuple[JournalClaim, ...]
    last_row: UsageLedger | None


async def flush_usage_journal(
    journal: UsageJournal,
    open_db: OpenDb,
    *,
    host_id: str,
    room_id: str,
    pricing: BillingConfig,
    cap_to_balance: bool,
) -> JournalFlushResult:
    """Move a room's journaled usage into PostgreSQL.

    A claim an earlier flush left behind (crash, failed or cancelled commit) is finished first,
    then the live journal. Each claim is acked only after its row is committed, so a failure
    anywhere leaves the usage in Redis for the next flush instead of losing it.
    """
    claims: list[JournalClaim] = []
    last_row: UsageLedger | None = None
    for _ in range(2):
        claim = await journal.claim(host_id, room_id)
        if claim is None:
            break
        row = await commit_journal_claim(
            journal,
            open_db,
            claim,
            host_id=host_id,
            room_id=room_id,
            pricing=pricing,
            cap_to_balance=cap_to_balance,
        )
        claims.append(claim)
        last_row = row or last_row
        if not claim.resumed:
            break
    return JournalFlushResult(claims=tuple(claims), last_row=last_row)


def compute_warning_level(
    *,
    total_credits: Decimal,
    estimated_remaining_minutes: float,
    allow_auto_degrade_tts: bool,
    auto_degrade_tts: bool,
    currently_degraded: bool = False,
) -> WarningLevel:
    """Determine Host Studio warningLevel from live remaining balance and burn estimate."""
    if total_credits <= ZERO_CREDITS:
        return "QUOTA_EXHAUSTED"
    degrade_threshold = (
        DEGRADATION_EXIT_MINUTES if currently_degraded else DEGRADATION_ENTER_MINUTES
    )
    if (
        estimated_remaining_minutes < degrade_threshold
        and allow_auto_degrade_tts
        and auto_degrade_tts
    ):
        return "GRACEFUL_DEGRADATION"
    if estimated_remaining_minutes < 5.0:
        return "LOW_BALANCE_WARNING"
    return "NONE"


class RoomBillingSession:
    """Coordinates 1s Redis metering/deduction, 15s ACID PG flushes, and Auto Top-up.

    Every tick journals its usage in Redis (see `app.services.usage_journal`), so a crashed
    task loses at most the usage metered since its last tick; the room's next session recovers
    the rest before it starts billing.
    """

    def __init__(
        self,
        *,
        room_id: str,
        host_id: str,
        redis_client: aioredis.Redis,
        session_factory: async_sessionmaker[AsyncSession],
        baseline_burn_rate_per_min: Decimal,
        allow_auto_topup: bool = False,
        auto_topup_enabled: bool = False,
        auto_topup_threshold_credits: Decimal | None = None,
        auto_topup_retry_cooldown_seconds: float = AUTO_TOPUP_RETRY_COOLDOWN_SECONDS,
        allow_auto_degrade_tts: bool = False,
        auto_degrade_tts: bool = True,
        max_duration_seconds: int | None = None,
        prior_duration_seconds: int = 0,
        pricing: BillingConfig | None = None,
    ) -> None:
        self.room_id = room_id
        self.host_id = host_id
        self._redis = redis_client
        self._session_factory = session_factory
        self._pricing = pricing or get_settings().billing
        self._ledger = RedisWalletLedger(redis_client)
        self._journal = UsageJournal(redis_client)
        # Batches are numbered per session so a batch resent after a lost reply is skipped.
        self._session_id = uuid.uuid4().hex
        self._journal_seq = 0
        self._unsent_batch: JournalBatch | None = None
        # Batches this session journaled that no claim has taken yet: the session's copy of
        # its journal, rewritten if Redis loses the journal (data loss). Claimed batches are
        # dropped, because whoever holds the claim bills them (any session, or END_ROOM).
        self._unflushed_batches: list[JournalBatch] = []
        self._claimed_seq = 0
        # Batches with a lower seq were lost by Redis and still have to be checked against
        # PostgreSQL and rewritten (0: nothing pending). Kept until the repair succeeds.
        self._journal_lost_before = 0
        self._journal_lock = asyncio.Lock()
        self._accumulator = RoomUsageAccumulator(
            pricing=self._pricing,
            baseline_burn_rate_per_min=baseline_burn_rate_per_min,
        )
        self._allow_auto_topup = allow_auto_topup
        self._auto_topup_enabled = auto_topup_enabled
        self._auto_topup_threshold = auto_topup_threshold_credits
        self._allow_auto_degrade_tts = allow_auto_degrade_tts
        self._auto_degrade_tts = auto_degrade_tts
        self._max_duration_seconds = max_duration_seconds
        self._prior_duration_seconds = max(0, prior_duration_seconds)
        self._session_started_mono = time.monotonic()
        self._tts_degraded = False
        self._exhausted_reason: str | None = None
        self._flush_lock = asyncio.Lock()
        self._auto_topup_inflight = False
        self._auto_topup_task: asyncio.Task[None] | None = None
        self._auto_topup_retry_cooldown_seconds = auto_topup_retry_cooldown_seconds
        self._auto_topup_next_attempt_mono = float("-inf")
        self._room_released = False

    @property
    def is_tts_degraded(self) -> bool:
        """True while the room is in GRACEFUL_DEGRADATION (TTS suppressed)."""
        return self._tts_degraded

    @property
    def exhausted_reason(self) -> str | None:
        """Reason the session hit QUOTA_EXHAUSTED ('ZERO_CREDITS' or 'DURATION_LIMIT')."""
        return self._exhausted_reason

    async def _hydrate_tts_degraded_state(self) -> None:
        # Hydrate prior degradation state on reconnect/handover/resume so a Host who topped
        # up while disconnected still triggers tts_count rebuild and clears ttsDegraded.
        try:
            raw = await self._redis.hget(f"room:{{{self.room_id}}}:state", "ttsDegraded")
            self._tts_degraded = raw in ("1", b"1")
        except RedisError as exc:
            logger.warning("Failed to read ttsDegraded flag for room %s: %s", self.room_id, exc)

    async def initialize(
        self,
        *,
        promo_credits: Decimal,
        plan_credits: Decimal,
        topup_credits: Decimal,
        version: int,
    ) -> None:
        """Ensure live Redis wallet cache is initialized for this Host and room.

        The balances are the wallet as read at row `version`; if a newer change missed the
        live wallet meanwhile, the cache is seeded from a fresh PostgreSQL read instead. Usage
        a crashed session journaled for this room is flushed first; the given balances predate
        that flush, so the cache is then seeded from PostgreSQL too.
        """
        await self._hydrate_tts_degraded_state()
        if await self._recover_usage_journal():
            await self._seed_redis_wallet_from_db()
            return
        if await self._ledger.ensure_initialized(
            host_id=self.host_id,
            room_id=self.room_id,
            promo=promo_credits,
            plan=plan_credits,
            topup=topup_credits,
            version=version,
        ):
            return
        await self._seed_redis_wallet_from_db()

    async def _recover_usage_journal(self) -> bool:
        """Flush usage an earlier session journaled but never flushed; True if any was found.

        Any claim found means the caller's balances may predate its deduction in PostgreSQL,
        even when another task committed it first, so the wallet is reseeded from PG.
        """
        try:
            result = await flush_usage_journal(
                self._journal,
                self._session_factory,
                host_id=self.host_id,
                room_id=self.room_id,
                pricing=self._pricing,
                cap_to_balance=True,
            )
        except Exception as exc:
            # Never block the room from starting; the journal stays for the next attempt.
            logger.warning(
                "Recovering journaled usage failed for room %s (host %s): %s",
                self.room_id,
                self.host_id,
                exc,
            )
            return False
        if result.claims:
            logger.warning(
                "Recovered unflushed usage of room %s (host %s): %s Cr",
                self.room_id,
                self.host_id,
                sum((claim.credits for claim in result.claims), ZERO_CREDITS),
            )
        return bool(result.claims)

    def _unflushed_credits(self) -> Decimal:
        """Credits this session deducted in Redis that PostgreSQL has not received yet."""
        batches = [*self._unflushed_batches]
        if self._unsent_batch is not None:
            batches.append(self._unsent_batch)
        journaled = sum((batch.credits for batch in batches), ZERO_CREDITS)
        return journaled + self._accumulator.unjournaled_credits

    async def _reseed_redis_wallet_from_db(self) -> None:
        """Rebuild a lost Redis wallet cache from PostgreSQL minus this room's unflushed usage.

        Unflushed deductions of other concurrent rooms of the same Host are not visible here; they
        still reach PostgreSQL on their next flush, so the cache can only over-state the balance by
        at most one flush window per other room until then.
        """
        logger.warning(
            "Redis wallet cache missing for host %s (room %s); reseeding from PostgreSQL",
            self.host_id,
            self.room_id,
        )
        await self._seed_redis_wallet_from_db()

    async def _seed_redis_wallet_from_db(self) -> None:
        async def load_wallet() -> Wallet | None:
            async with self._session_factory() as db:
                return await WalletRepository(session=db).get_by_host_id(self.host_id)

        await seed_live_wallet_from_postgres(
            self._ledger,
            host_id=self.host_id,
            room_id=self.room_id,
            load_wallet=load_wallet,
            unflushed=self._unflushed_credits(),
        )

    def record_audio_seconds(self, seconds: float | Decimal) -> None:
        """Record speech audio duration after STT send succeeds."""
        self._accumulator.record_audio_seconds(seconds)

    def record_mt_chars(self, chars: int) -> None:
        """Record translated character count after MT succeeds."""
        self._accumulator.record_mt_chars(chars)

    def record_mt_partial_chars(self, chars: int) -> None:
        """Record unbilled partial re-translation characters (COGS only) after MT succeeds."""
        self._accumulator.record_mt_partial_chars(chars)

    def record_tts_chars(self, chars: int) -> None:
        """Record synthesized TTS character count after TTS + S3 upload succeeds."""
        self._accumulator.record_tts_chars(chars)

    async def _snapshot_active_listeners(self) -> tuple[int, dict[str, int]]:
        # Prune expired listeners on every tick so tts_count drops to 0 even after all
        # listeners stop sending heartbeats.
        return await prune_and_snapshot_listeners(
            self._redis,
            self.room_id,
            ttl_seconds=LISTENER_TTL_SECONDS,
        )

    async def tick_once(self) -> dict[str, object]:
        """Run one 1-second metering + Redis deduction cycle and build BILLING_TICK payload."""
        active_listeners, language_counts = await self._snapshot_active_listeners()
        _, burn_rate = self._accumulator.consume_tick_delta(
            active_listeners=active_listeners,
            language_counts=language_counts,
        )
        try:
            wallet_state = await self._journal_usage()
            if wallet_state is None:
                # A missing wallet usually means Redis lost data; the journal may be gone too.
                await self._restore_lost_journal()
                # The reseed already subtracts this tick's deductible (it is in the journal), so
                # only read the balance back instead of deducting it a second time.
                await self._reseed_redis_wallet_from_db()
                wallet_state = await self._ledger.deduct_atomic(self.host_id, ZERO_CREDITS)
        except Exception:
            get_metrics_emitter().emit_count(
                METRIC_BILLING_ERRORS,
                1,
                properties={"roomId": self.room_id, "stage": "tick"},
            )
            raise
        if wallet_state is None:
            wallet_state = RedisWalletState(
                promo=ZERO_CREDITS, plan=ZERO_CREDITS, topup=ZERO_CREDITS
            )
        total = wallet_state.total

        if burn_rate > ZERO_CREDITS:
            warning_rem = float(
                (total / burn_rate).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
            )
            rem_min: float | None = warning_rem
        else:
            rem_min = None
            warning_rem = float("inf")

        warning_level = compute_warning_level(
            total_credits=total,
            estimated_remaining_minutes=warning_rem,
            allow_auto_degrade_tts=self._allow_auto_degrade_tts,
            auto_degrade_tts=self._auto_degrade_tts,
            currently_degraded=self._tts_degraded,
        )

        elapsed_total = self._prior_duration_seconds + int(
            time.monotonic() - self._session_started_mono
        )
        if self._max_duration_seconds is not None and elapsed_total >= self._max_duration_seconds:
            warning_level = "QUOTA_EXHAUSTED"
            self._exhausted_reason = "DURATION_LIMIT"
        elif warning_level == "QUOTA_EXHAUSTED":
            self._exhausted_reason = "ZERO_CREDITS"

        await self._sync_tts_degradation_state(warning_level)
        self._maybe_schedule_auto_topup(total)

        return {
            "event": "BILLING_TICK",
            "totalCredits": float(total),
            "buckets": {
                "promo": float(wallet_state.promo),
                "plan": float(wallet_state.plan),
                "topup": float(wallet_state.topup),
            },
            "sessionCreditsUsed": float(self._accumulator.session_credits_used),
            "burnRatePerMinCredits": float(burn_rate),
            "estimatedRemainingMinutes": rem_min,
            "warningLevel": warning_level,
        }

    async def _journal_usage(self, *, final: bool = False) -> RedisWalletState | None:
        """Deduct and journal the usage metered since the last batch; returns the live wallet.

        A batch whose reply was lost (Redis error, cancel) is resent first with the same `seq`,
        which the script skips if it was applied. The lock keeps batches in `seq` order.
        """
        async with self._journal_lock:
            return await self._journal_usage_locked(final=final)

    async def _journal_usage_locked(self, *, final: bool = False) -> RedisWalletState | None:
        await self._repair_lost_journal()
        if self._unsent_batch is not None:
            await self._send_batch(self._unsent_batch)
        self._journal_seq += 1
        batch = self._accumulator.take_journal_batch(seq=self._journal_seq, final=final)
        if batch is None:
            return await self._ledger.deduct_atomic(self.host_id, ZERO_CREDITS)
        return await self._send_batch(batch)

    async def _send_batch(self, batch: JournalBatch) -> RedisWalletState | None:
        self._unsent_batch = batch
        write = await self._ledger.deduct_and_journal(
            self.host_id, self.room_id, self._session_id, batch
        )
        self._unsent_batch = None
        self._unflushed_batches = [*self._unflushed_batches, batch]
        self._note_claimed(write.claimed_seq)
        if write.seq_missing:
            # The seq hash is gone, so Redis lost every batch journaled before this one.
            self._journal_lost_before = max(self._journal_lost_before, batch.seq)
            await self._repair_lost_journal()
        return write.state

    def _note_claimed(self, claimed_seq: int) -> None:
        """Drop batches a claim has taken; whoever holds that claim bills them."""
        if claimed_seq > self._claimed_seq:
            self._claimed_seq = claimed_seq
            self._unflushed_batches = [b for b in self._unflushed_batches if b.seq > claimed_seq]

    async def _restore_lost_journal(self) -> None:
        """Rewrite the journal if Redis lost it while no batch was sent (e.g. a silent tick).

        The per-session seq hash only disappears with the journal it guards (its TTL is
        refreshed on every batch), so its absence means the journal is gone as well.
        """
        async with self._journal_lock:
            if self._unflushed_batches and not await self._redis.hexists(
                usage_journal_seq_key(self.host_id, self.room_id), self._session_id
            ):
                self._journal_lost_before = self._journal_seq + 1
                await self._repair_lost_journal()

    async def _repair_lost_journal(self) -> None:
        """Rewrite the batches Redis lost, minus those a committed flush already billed.

        The `claimed:` markers that would have dropped claimed batches were lost with the
        journal, so PostgreSQL (`usage_ledger.journal_seqs`) decides instead. Only claims made
        before the loss count: they hold seqs below the boundary, later claims hold newer ones.
        A failed check keeps the repair pending for the next batch.
        """
        boundary = self._journal_lost_before
        if not any(batch.seq < boundary for batch in self._unflushed_batches):
            self._journal_lost_before = 0
            return
        try:
            async with self._session_factory() as db:
                committed = await RoomRepository(session=db).max_flushed_journal_seq(
                    self.room_id, self._session_id, below=boundary
                )
        except Exception as exc:
            logger.warning(
                "Checking flushed usage of room %s failed; journal repair retries: %s",
                self.room_id,
                exc,
            )
            return
        self._note_claimed(committed)
        lost = [batch for batch in self._unflushed_batches if batch.seq < boundary]
        if lost:
            await self._rewrite_lost_batches(lost)
        self._journal_lost_before = 0

    async def _rewrite_lost_batches(self, lost: list[JournalBatch]) -> None:
        """Journal batches Redis lost again, without deducting the wallet a second time."""
        logger.error(
            "Usage journal of room %s (host %s) was lost in Redis; rewriting %s Cr",
            self.room_id,
            self.host_id,
            sum((batch.credits for batch in lost), ZERO_CREDITS),
        )
        for old in lost:
            self._journal_seq += 1
            batch = dataclasses.replace(old, seq=self._journal_seq)
            await self._ledger.deduct_and_journal(
                self.host_id, self.room_id, self._session_id, batch, deduct=False
            )
            # Swapped one at a time so a Redis error mid-way never rewrites a batch twice.
            self._unflushed_batches = [
                batch if pending is old else pending for pending in self._unflushed_batches
            ]

    async def _sync_tts_degradation_state(self, warning_level: WarningLevel) -> None:
        state_key = f"room:{{{self.room_id}}}:state"
        try:
            if warning_level == "GRACEFUL_DEGRADATION" and not self._tts_degraded:
                async with self._redis.pipeline(transaction=True) as pipe:
                    pipe.hset(state_key, mapping={"ttsDegraded": "1"})
                    pipe.delete(tts_count_key(self.room_id))
                    await pipe.execute()
                self._tts_degraded = True
            elif self._tts_degraded and warning_level in ("NONE", "LOW_BALANCE_WARNING"):
                # Rebuild tts_count before clearing ttsDegraded so the first Final segment
                # after recovery immediately sees active TTS listeners.
                rebuilt = await rebuild_tts_count_from_listeners(
                    self._redis,
                    self.room_id,
                    ttl_seconds=LISTENER_TTL_SECONDS,
                )
                if rebuilt is None:
                    return
                await self._redis.hset(state_key, mapping={"ttsDegraded": "0"})
                self._tts_degraded = False
        except RedisError as exc:
            logger.warning("Failed to sync ttsDegraded flag for room %s: %s", self.room_id, exc)

    def _maybe_schedule_auto_topup(self, live_total: Decimal) -> None:
        if (
            not self._allow_auto_topup
            or not self._auto_topup_enabled
            or self._auto_topup_threshold is None
            or live_total >= self._auto_topup_threshold
            or self._auto_topup_inflight
        ):
            return
        now = time.monotonic()
        if now < self._auto_topup_next_attempt_mono:
            return

        self._auto_topup_next_attempt_mono = now + self._auto_topup_retry_cooldown_seconds
        self._auto_topup_inflight = True
        self._auto_topup_task = asyncio.create_task(self._run_auto_topup_with_preflush())

    async def _run_auto_topup_with_preflush(self) -> None:
        """Flush pending usage to PG first so AutoTopupWorker sees live balance."""
        try:
            await self.flush_to_db(cap_to_balance=True)
            from app.workers.auto_topup_worker import AutoTopupWorker

            worker = AutoTopupWorker(
                session_factory=self._session_factory,
                redis_client=self._redis,
            )
            await worker.trigger_if_needed(self.host_id)
            if worker.auto_topup_disabled:
                self._auto_topup_enabled = False
        except Exception as exc:  # noqa: BLE001
            logger.warning("In-session Auto Top-up check failed for host %s: %s", self.host_id, exc)
        finally:
            self._auto_topup_inflight = False

    async def flush_to_db(
        self,
        *,
        cap_to_balance: bool = False,
        final: bool = False,
    ) -> UsageLedger | None:
        """Journal the remaining usage, then flush the room's journal to PostgreSQL.

        Returns the last `usage_ledger` row written. A flush that fails or is cancelled leaves
        its window in the Redis journal, and the next flush (of this or any later session of
        the room) writes it exactly once thanks to the claim's unique `flush_token`.
        """
        async with self._flush_lock:
            await self._journal_usage(final=final)
            result = await flush_usage_journal(
                self._journal,
                self._session_factory,
                host_id=self.host_id,
                room_id=self.room_id,
                pricing=self._pricing,
                cap_to_balance=cap_to_balance,
            )
            async with self._journal_lock:
                for claim in result.claims:
                    self._note_claimed(claim.session_seqs.get(self._session_id, 0))
            return result.last_row

    async def release(
        self,
        *,
        check_room_lifecycle: bool = True,
        force_release_room: bool = False,
    ) -> None:
        """Flush remaining usage, await any inflight auto top-up, and release room if ended."""
        if self._auto_topup_task is not None and not self._auto_topup_task.done():
            await self._auto_topup_task
        flush_error: Exception | None = None
        try:
            await self.flush_to_db(cap_to_balance=True, final=True)
        except Exception as exc:
            get_metrics_emitter().emit_count(
                METRIC_BILLING_ERRORS,
                1,
                properties={"roomId": self.room_id, "stage": "final_flush"},
            )
            # The usage stays journaled in Redis until the room's next ingest session or
            # REST END_ROOM recovers it; leave a trail in case neither ever happens.
            unflushed = self._unflushed_credits()
            logger.error(
                "Final billing flush failed for room %s (host %s): %s Cr deducted in Redis "
                "stay in the usage journal until the room is recovered",
                self.room_id,
                self.host_id,
                unflushed,
            )
            flush_error = exc

        if flush_error is not None:
            await self._release_redis_on_flush_error(
                check_room_lifecycle=check_room_lifecycle,
                force_release_room=force_release_room,
            )
            raise flush_error

        if not check_room_lifecycle:
            if force_release_room:
                await self._release_room_ledger()
            return

        room_status = await self._finalize_ended_room_ledger()
        if force_release_room or room_status in _INACTIVE_ROOM_STATUSES:
            await self._release_room_ledger()

    async def _release_room_ledger(self) -> None:
        """Remove this room from Redis active_rooms and mark it released for this session."""
        await self._ledger.release_room(self.host_id, self.room_id)
        self._room_released = True

    async def _release_redis_on_flush_error(
        self,
        *,
        check_room_lifecycle: bool,
        force_release_room: bool,
    ) -> None:
        """Best-effort Redis cleanup using cached status when PG final flush failed."""
        should_release = force_release_room
        if not should_release and check_room_lifecycle:
            with contextlib.suppress(Exception):
                redis_status = await self._read_cached_room_status()
                should_release = redis_status in _INACTIVE_ROOM_STATUSES
        if should_release:
            with contextlib.suppress(Exception):
                await self._release_room_ledger()

    async def _finalize_ended_room_ledger(self) -> str | None:
        """Resolve room lifecycle status and write the ROOM_USAGE credit ledger if ended."""
        room_status: str | None = None
        async with self._session_factory() as db:
            room = await RoomRepository(session=db).get_by_id(self.room_id)
            room_status = room.status if room is not None else None
            if room_status not in _INACTIVE_ROOM_STATUSES:
                # Fall back to Redis state if PG still shows ACTIVE (e.g. in-flight or test mock).
                redis_status = await self._read_cached_room_status()
                if redis_status in _INACTIVE_ROOM_STATUSES:
                    room_status = redis_status
            if room_status in ("ENDED", "CLOSED"):
                await write_room_usage_credit_ledger(
                    db,
                    room_id=self.room_id,
                    host_id=self.host_id,
                )
                await db.commit()
        return room_status

    async def release_redis_if_inactive(self) -> None:
        """Clean up Redis room registration if PG or cache now shows the room inactive.

        Called after ingest_owner_lock is released so a concurrent REST END_ROOM that
        committed ENDED while the lock was still held cannot leave active_rooms leaked.
        """
        if self._room_released:
            return
        room_status: str | None = None
        try:
            async with self._session_factory() as db:
                room = await RoomRepository(session=db).get_by_id(self.room_id)
                room_status = room.status if room is not None else None
        except Exception:
            room_status = None
        if room_status not in _INACTIVE_ROOM_STATUSES:
            redis_status = await self._read_cached_room_status()
            if redis_status in _INACTIVE_ROOM_STATUSES:
                room_status = redis_status
        if room_status in _INACTIVE_ROOM_STATUSES:
            await self._release_room_ledger()

    async def _read_cached_room_status(self) -> str | None:
        try:
            raw_status = await self._redis.hget(f"room:{{{self.room_id}}}:state", "status")
        except RedisError:
            return None
        if isinstance(raw_status, bytes):
            return raw_status.decode("utf-8", errors="ignore")
        return str(raw_status) if raw_status is not None else None
