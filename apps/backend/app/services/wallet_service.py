"""Wallet and Billing Business Service.

Handles 3-bucket credit balance queries (with Redis live sync), wallet settings,
top-up & usage history, per-session usage breakdown (+ CSV), PDF VAT receipts,
promo redemptions (PROMO bucket), and priority-ordered deductions (Promo -> Plan -> Top-up).
"""

from __future__ import annotations

import asyncio
import csv
import io
import logging
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from uuid import UUID

import redis.asyncio as aioredis
from redis.exceptions import RedisError, ResponseError, WatchError
from sqlalchemy.exc import IntegrityError

from app.core.config import get_settings
from app.core.exceptions import (
    DuplicateTransactionException,
    InvalidOrExpiredPromoCodeException,
    InvalidTopupAmountException,
    NegativeUsageCostException,
    PaymentTransactionNotFoundException,
    PromoCodeAlreadyRedeemedException,
    PromoCodeRedemptionLimitReachedException,
    ReceiptNotAvailableException,
    RoomNotFoundException,
    WalletNotFoundException,
)
from app.models.plan import CreditLedger
from app.models.wallet import PaymentTransaction, PromoRedemption, Wallet
from app.repositories.plan_repository import PlanRepository
from app.repositories.user_repository import UserRepository
from app.repositories.wallet_repository import CreditBucket, WalletRepository
from app.schemas.responses.wallet import (
    PromoRedeemResponse,
    SessionBreakdownResponse,
    SessionIntervalItem,
    TopupHistoryResponse,
    TopupTransactionItem,
    UsageHistoryItem,
    UsageHistoryResponse,
    WalletDetailResponse,
)
from app.services.entitlement_guard import EntitlementGuard
from app.services.receipt_service import ReceiptContext, ReceiptService
from app.utils.credits import TWO_DP, ZERO_CREDITS, ledger_bucket_breakdown
from app.utils.time import ensure_utc

logger = logging.getLogger(__name__)

DEFAULT_PROMO_EXPIRY_DAYS = 30
CREDITS_PER_USD = Decimal("100")


# Mirrors a committed PostgreSQL wallet change onto a live wallet hash without dropping the
# per-second usage it holds that is not flushed yet. ARGV[1] = total PG change, ARGV[2..4] =
# PG promo/plan/topup after the change. The new live total is the old one plus the change;
# the gap to the PG total is the unflushed usage, deducted from the new PG buckets in flush
# order (promo -> plan -> topup) exactly as the next flush will. A surplus (live above PG)
# can only come from a grant committed after the caller's PG snapshot: it goes to topup,
# keeping the total exact until the next seed.
# ARGV[5] = wallet row version of the change. The hash keeps the version it was seeded from:
# a seed at that version or later already contains the change, so it is skipped. With no
# live wallet the key is never created (the next room seeds it from PostgreSQL with its
# TTL); instead the version is kept as a seed floor (KEYS[2], ARGV[6] = TTL) so a room
# whose PG snapshot predates this change re-reads PostgreSQL instead of losing it. An
# applied change also raises the hash's 'applied' field, so `release_room` can carry it into
# the floor when the last room deletes the hash.
_LUA_APPLY_WALLET_CHANGE_IF_EXISTS = """
local version = tonumber(ARGV[5])
if redis.call('EXISTS', KEYS[1]) == 0 then
  local floor = tonumber(redis.call('GET', KEYS[2]) or '-1')
  redis.call('SET', KEYS[2], tostring(math.max(floor, version)), 'EX', tonumber(ARGV[6]))
  return 0
end
if tonumber(redis.call('HGET', KEYS[1], 'version') or '-1') >= version then
  return 0
end
local fields = {'promo', 'plan', 'topup'}
local live = 0
for _, field in ipairs(fields) do
  live = live + tonumber(redis.call('HGET', KEYS[1], field) or '0')
end
local total = math.max(0, live + tonumber(ARGV[1]))
local pg = {tonumber(ARGV[2]), tonumber(ARGV[3]), tonumber(ARGV[4])}
local unflushed = pg[1] + pg[2] + pg[3] - total
local values = {}
for i = 1, 3 do
  local take = math.min(pg[i], math.max(0, unflushed))
  values[i] = pg[i] - take
  unflushed = unflushed - take
end
if unflushed < 0 then
  values[3] = values[3] - unflushed
end
redis.call('HSET', KEYS[1],
  'promo', string.format('%.2f', values[1]),
  'plan', string.format('%.2f', values[2]),
  'topup', string.format('%.2f', values[3]),
  'total', string.format('%.2f', values[1] + values[2] + values[3]),
  'applied', tostring(math.max(version, tonumber(redis.call('HGET', KEYS[1], 'applied') or '-1')))
)
return 1
"""

_BUCKET_FIELDS: tuple[str, str, str] = ("promo", "plan", "topup")


def rebalance_live_wallet(
    live_total: Decimal, total_delta: Decimal, pg_buckets: tuple[Decimal, Decimal, Decimal]
) -> dict[str, str]:
    """Python twin of `_LUA_APPLY_WALLET_CHANGE_IF_EXISTS` for the WATCH/MULTI fallback."""
    total = max(ZERO_CREDITS, live_total + total_delta)
    unflushed = sum(pg_buckets, ZERO_CREDITS) - total
    values: list[Decimal] = []
    for pg_value in pg_buckets:
        take = min(pg_value, max(ZERO_CREDITS, unflushed))
        values.append(pg_value - take)
        unflushed -= take
    if unflushed < ZERO_CREDITS:
        values[-1] -= unflushed
    values = [value.quantize(TWO_DP, rounding=ROUND_HALF_UP) for value in values]
    mapping = {field: f"{value:.2f}" for field, value in zip(_BUCKET_FIELDS, values, strict=True)}
    mapping["total"] = f"{sum(values, ZERO_CREDITS):.2f}"
    return mapping


@dataclass(frozen=True)
class _WalletChange:
    """A committed PostgreSQL wallet change to mirror onto the live Redis wallet."""

    total_delta: Decimal
    pg_buckets: tuple[Decimal, Decimal, Decimal]
    version: int


def wallet_redis_key(host_id: str) -> str:
    """Return Redis Hash key storing live per-second 3-bucket credit balances."""
    return f"wallet:{{{host_id}}}:credits"


def wallet_seed_floor_key(host_id: str) -> str:
    """Return Redis key holding the lowest wallet version a new live wallet may be seeded from."""
    return f"wallet:{{{host_id}}}:seed_floor"


# Must outlive the gap between a room reading its PG snapshot and seeding Redis from it.
WALLET_SEED_FLOOR_TTL_SECONDS = 300


def wallet_active_rooms_key(host_id: str) -> str:
    """Return Redis Set key tracking active room IDs sharing the host's live wallet."""
    return f"wallet:{{{host_id}}}:active_rooms"


def build_wallet_detail_response(
    wallet: Wallet,
    *,
    promo_override: Decimal | None = None,
    plan_override: Decimal | None = None,
    topup_override: Decimal | None = None,
) -> WalletDetailResponse:
    """Map Wallet ORM model (with optional live Redis bucket overrides) to API schema."""
    promo = promo_override if promo_override is not None else Decimal(wallet.promo_credits)
    plan = plan_override if plan_override is not None else Decimal(wallet.plan_credits)
    topup = topup_override if topup_override is not None else Decimal(wallet.topup_credits)
    total = (promo + plan + topup).quantize(TWO_DP, rounding=ROUND_HALF_UP)
    pack_code = wallet.auto_topup_pack.code if wallet.auto_topup_pack is not None else None
    return WalletDetailResponse(
        promo_credits=promo.quantize(TWO_DP, rounding=ROUND_HALF_UP),
        promo_expires_at=wallet.promo_expires_at,
        plan_credits=plan.quantize(TWO_DP, rounding=ROUND_HALF_UP),
        plan_credits_expires_at=wallet.plan_credits_expires_at,
        topup_credits=topup.quantize(TWO_DP, rounding=ROUND_HALF_UP),
        total_credits=total,
        auto_degrade_tts=wallet.auto_degrade_tts,
        auto_topup_enabled=wallet.auto_topup_enabled,
        auto_topup_threshold_credits=wallet.auto_topup_threshold_credits,
        auto_topup_pack_code=pack_code,
        default_payment_method_id=wallet.default_payment_method_id,
    )


def extract_amount_usd(tx: PaymentTransaction) -> Decimal:
    """Derive USD monetary amount from metadata_json or credit-denominated amount."""
    raw = tx.metadata_json.get("amountUsd") if isinstance(tx.metadata_json, dict) else None
    if raw is not None:
        try:
            return Decimal(str(raw)).quantize(TWO_DP, rounding=ROUND_HALF_UP)
        except (ValueError, ArithmeticError):
            logger.debug("Invalid metadata amountUsd value %r on tx %s", raw, tx.transaction_id)
    if tx.type == "PROMO_CREDIT":
        return ZERO_CREDITS
    return (abs(Decimal(tx.amount)) / CREDITS_PER_USD).quantize(TWO_DP, rounding=ROUND_HALF_UP)


class WalletService:
    """Service encapsulating 3-bucket credit management, history, receipts, and deductions."""

    def __init__(
        self,
        wallet_repo: WalletRepository,
        plan_repo: PlanRepository | None = None,
        entitlement_guard: EntitlementGuard | None = None,
        redis_client: aioredis.Redis | None = None,
    ) -> None:
        self.wallet_repo = wallet_repo
        self.plan_repo = plan_repo or PlanRepository(session=wallet_repo.session)
        self.entitlement_guard = entitlement_guard
        self.redis = redis_client

    async def get_wallet(self, host_id: str) -> Wallet:
        """Fetch host wallet or raise WalletNotFoundException."""
        wallet = await self.wallet_repo.get_by_host_id(host_id)
        if not wallet:
            raise WalletNotFoundException(f"Wallet for host '{host_id}' not found")
        return wallet

    async def apply_bucket_deltas_to_redis(
        self,
        wallet: Wallet,
        *,
        promo: Decimal = ZERO_CREDITS,
        plan: Decimal = ZERO_CREDITS,
        topup: Decimal = ZERO_CREDITS,
    ) -> None:
        """Mirror a committed PostgreSQL bucket change onto an active Redis wallet.

        `wallet` holds the balances and row version just committed (call after commit, so
        the version is final); each keyword is that bucket's change (new PG value - old PG
        value). The live hash is ahead of PostgreSQL by up to 15s of unflushed room usage, so
        it is never overwritten with PG balances: that would silently refund the usage. A
        live wallet seeded at this version or later already holds the change and is left
        alone; with no live wallet only a seed floor is recorded.
        """
        if self.redis is None:
            return
        total_delta = sum(
            (d.quantize(TWO_DP, rounding=ROUND_HALF_UP) for d in (promo, plan, topup)),
            ZERO_CREDITS,
        )
        pg_buckets = (
            Decimal(wallet.promo_credits),
            Decimal(wallet.plan_credits),
            Decimal(wallet.topup_credits),
        )
        change = _WalletChange(total_delta, pg_buckets, int(wallet.version or 0))
        key = wallet_redis_key(wallet.host_id)
        floor_key = wallet_seed_floor_key(wallet.host_id)
        try:
            try:
                await self.redis.eval(
                    _LUA_APPLY_WALLET_CHANGE_IF_EXISTS,
                    2,
                    key,
                    floor_key,
                    f"{total_delta:.2f}",
                    *(f"{value:.2f}" for value in pg_buckets),
                    str(change.version),
                    str(WALLET_SEED_FLOOR_TTL_SECONDS),
                )
                return
            except ResponseError as exc:
                if "unknown command" not in str(exc).lower():
                    raise
            await self._apply_wallet_change_with_watch(key, floor_key, change)
        except RedisError as exc:
            logger.warning(
                "Failed to apply Redis wallet delta for host %s: %s", wallet.host_id, exc
            )

    async def _apply_wallet_change_with_watch(
        self, key: str, floor_key: str, change: _WalletChange
    ) -> None:
        """WATCH/MULTI/EXEC fallback when Lua EVAL is unavailable."""
        assert self.redis is not None
        async with self.redis.pipeline(transaction=True) as pipe:
            while True:
                try:
                    await pipe.watch(key, floor_key)
                    if not await pipe.exists(key):
                        floor = await pipe.get(floor_key)
                        pipe.multi()  # type: ignore[no-untyped-call]
                        pipe.set(
                            floor_key,
                            str(max(int(floor or -1), change.version)),
                            ex=WALLET_SEED_FLOOR_TTL_SECONDS,
                        )
                        await pipe.execute()
                        return
                    raw = await pipe.hgetall(key)
                    if int(raw.get("version", -1)) >= change.version:
                        await pipe.unwatch()  # type: ignore[no-untyped-call]
                        return
                    live_total = sum(
                        (Decimal(str(raw.get(field, "0.00"))) for field in _BUCKET_FIELDS),
                        ZERO_CREDITS,
                    )
                    pipe.multi()  # type: ignore[no-untyped-call]
                    next_values: dict[Any, str] = rebalance_live_wallet(
                        live_total, change.total_delta, change.pg_buckets
                    )
                    next_values["applied"] = str(max(change.version, int(raw.get("applied", -1))))
                    pipe.hset(key, mapping=next_values)
                    await pipe.execute()
                    return
                except WatchError:
                    continue

    async def credit_redis_wallet_delta_if_active(
        self,
        wallet: Wallet,
        bucket: CreditBucket,
        delta: Decimal,
    ) -> None:
        """Mirror a positive credit grant to one bucket onto an active Redis wallet."""
        if delta.quantize(TWO_DP, rounding=ROUND_HALF_UP) <= ZERO_CREDITS:
            return
        await self.apply_bucket_deltas_to_redis(
            wallet,
            promo=delta if bucket == "PROMO" else ZERO_CREDITS,
            plan=delta if bucket == "PLAN" else ZERO_CREDITS,
            topup=delta if bucket == "TOPUP" else ZERO_CREDITS,
        )

    async def get_wallet_detail(self, host_id: str) -> WalletDetailResponse:
        """Return 3-bucket wallet balances, merged with live Redis session counters if active."""
        wallet = await self.get_wallet(host_id)
        promo_ov: Decimal | None = None
        plan_ov: Decimal | None = None
        topup_ov: Decimal | None = None

        if self.redis is not None:
            try:
                live_hash = await self.redis.hgetall(wallet_redis_key(host_id))
                if live_hash:
                    if "promo" in live_hash:
                        promo_ov = Decimal(str(live_hash["promo"]))
                    if "plan" in live_hash:
                        plan_ov = Decimal(str(live_hash["plan"]))
                    if "topup" in live_hash:
                        topup_ov = Decimal(str(live_hash["topup"]))
            except (RedisError, ValueError, ArithmeticError) as exc:
                logger.warning("Redis live wallet read failed for host %s: %s", host_id, exc)

        return build_wallet_detail_response(
            wallet,
            promo_override=promo_ov,
            plan_override=plan_ov,
            topup_override=topup_ov,
        )

    async def update_settings(
        self,
        host_id: str,
        *,
        auto_degrade_tts: bool,
    ) -> WalletDetailResponse:
        """Update cost-protection setting auto_degrade_tts (requires PRO+ plan)."""
        if self.entitlement_guard is not None:
            await self.entitlement_guard.require_feature(host_id, "allowAutoDegradeTts")

        wallet = await self.wallet_repo.get_by_host_id(host_id, for_update=True)
        if wallet is None:
            raise WalletNotFoundException(f"Wallet for host '{host_id}' not found")

        wallet.auto_degrade_tts = auto_degrade_tts
        await self.wallet_repo.session.flush()
        await self.wallet_repo.session.commit()
        await self.wallet_repo.session.refresh(wallet)
        return build_wallet_detail_response(wallet)

    async def grant_bucket_credits(
        self,
        *,
        host_id: str,
        bucket: CreditBucket,
        amount: Decimal,
        event_type: str,
        reference_id: str,
        description: str,
        expires_at: datetime | None = None,
    ) -> Wallet:
        """Credit one wallet bucket and record the matching credit_ledger row (no commit).

        Callers own the transaction boundary and the Redis cache update, because some commit
        before syncing Redis (payment webhooks) while others let the request commit later.
        """
        wallet = await self.wallet_repo.credit_bucket_atomic(
            host_id=host_id,
            bucket=bucket,
            amount=amount,
            expires_at=expires_at,
        )
        bucket_delta = {bucket.lower(): amount}
        await self.plan_repo.record_credit_ledger(
            CreditLedger(
                host_id=host_id,
                event_type=event_type,
                reference_id=reference_id,
                description=description,
                credits_delta=amount,
                bucket_breakdown=ledger_bucket_breakdown(**bucket_delta),
                balance_after=wallet.total_credits,
            )
        )
        return wallet

    async def top_up(
        self,
        host_id: str,
        amount: Decimal,
        provider: str,
        transaction_id: str,
        metadata: dict[str, Any] | None = None,
    ) -> Wallet:
        """Credit host wallet TOPUP bucket atomically from Stripe or VietQR payment webhook."""
        credit_amount = amount.quantize(TWO_DP, rounding=ROUND_HALF_UP)
        if credit_amount <= ZERO_CREDITS:
            raise InvalidTopupAmountException()

        # Idempotency check: prevent double-crediting
        existing_tx = await self.wallet_repo.get_transaction_by_provider_id(transaction_id)
        if existing_tx:
            raise DuplicateTransactionException(
                f"Transaction '{transaction_id}' has already been processed"
            )

        wallet = await self.grant_bucket_credits(
            host_id=host_id,
            bucket="TOPUP",
            amount=credit_amount,
            event_type="GRANT_TOPUP",
            reference_id=transaction_id,
            description=f"Top-up via {provider}",
        )

        tx = PaymentTransaction(
            host_id=host_id,
            transaction_id=transaction_id,
            type="TOP_UP",
            provider=provider,
            amount=credit_amount,
            credits_granted=credit_amount,
            bonus_credits=ZERO_CREDITS,
            bucket="TOPUP",
            status="SUCCEEDED",
            metadata_json=metadata or {},
            completed_at=datetime.now(UTC),
        )
        await self.wallet_repo.create_transaction(tx)
        await self.credit_redis_wallet_delta_if_active(wallet, "TOPUP", credit_amount)
        return wallet

    async def deduct_usage(
        self,
        host_id: str,
        cost: Decimal,
        room_id: str,
        interval_index: int,
    ) -> Wallet:
        """Atomically deduct session usage cost in strict bucket order (Promo -> Plan -> Top-up)."""
        if cost < ZERO_CREDITS:
            raise NegativeUsageCostException()

        credit_cost = cost.quantize(TWO_DP, rounding=ROUND_HALF_UP)
        if credit_cost == ZERO_CREDITS:
            return await self.get_wallet(host_id)

        wallet, breakdown = await self.wallet_repo.deduct_credits_atomic(
            host_id=host_id,
            amount=credit_cost,
        )

        tx_id = f"micro_{room_id}_{interval_index}"
        tx = PaymentTransaction(
            host_id=host_id,
            transaction_id=tx_id,
            type="USAGE_DEDUCTION",
            provider="INTERNAL",
            amount=-credit_cost,
            credits_granted=-credit_cost,
            bonus_credits=ZERO_CREDITS,
            status="SUCCEEDED",
            metadata_json={
                "roomId": room_id,
                "intervalIndex": interval_index,
                "deductedBreakdown": {k: f"{v:.2f}" for k, v in breakdown.items()},
            },
            completed_at=datetime.now(UTC),
        )
        await self.wallet_repo.create_transaction(tx)

        return wallet

    async def redeem_promo(self, host_id: str, code: str) -> Decimal:
        """Atomically redeem a promotional credit code into the host's PROMO bucket."""
        credit_amount, _ = await self._redeem_promo(host_id, code)
        return credit_amount

    async def _redeem_promo(self, host_id: str, code: str) -> tuple[Decimal, Wallet]:
        """Redeem a promo code (no commit); returns the credit and the wallet it wrote."""
        now = datetime.now(UTC)
        # Claim quota inside a savepoint so duplicate-user IntegrityError rolls back
        # both the redemption insert and the incremented redemptions_count cleanly.
        try:
            async with self.wallet_repo.session.begin_nested():
                promo = await self.wallet_repo.claim_promo_code_atomic(code=code, now=now)
                if promo is None:
                    existing = await self.wallet_repo.get_promo_code_by_code(
                        code, active_only=False
                    )
                    if (
                        not existing
                        or not existing.is_active
                        or (
                            existing.expires_at is not None
                            and ensure_utc(existing.expires_at) <= now
                        )
                    ):
                        raise InvalidOrExpiredPromoCodeException()
                    raise PromoCodeRedemptionLimitReachedException()

                redemption = PromoRedemption(
                    promo_code_id=promo.id,
                    user_id=host_id,
                    credit_amount=promo.credit_amount,
                )
                await self.wallet_repo.record_promo_redemption(redemption)
        except IntegrityError as exc:
            raise PromoCodeAlreadyRedeemedException() from exc

        credit_amount = promo.credit_amount.quantize(TWO_DP, rounding=ROUND_HALF_UP)
        promo_expires_at = promo.expires_at or (now + timedelta(days=DEFAULT_PROMO_EXPIRY_DAYS))
        ref_id = f"promo_{promo.code}_{host_id}"
        wallet = await self.grant_bucket_credits(
            host_id=host_id,
            bucket="PROMO",
            amount=credit_amount,
            event_type="GRANT_PROMO",
            reference_id=ref_id,
            description=f"Promo code redeemed: {promo.code}",
            expires_at=promo_expires_at,
        )
        await self.wallet_repo.create_transaction(
            PaymentTransaction(
                host_id=host_id,
                transaction_id=ref_id,
                type="PROMO_CREDIT",
                provider="SYSTEM",
                amount=credit_amount,
                credits_granted=credit_amount,
                bonus_credits=ZERO_CREDITS,
                bucket="PROMO",
                status="SUCCEEDED",
                metadata_json={"promoCode": promo.code, "amountUsd": "0.00"},
                completed_at=now,
            )
        )
        return credit_amount, wallet

    async def redeem_promo_endpoint(self, host_id: str, code: str) -> PromoRedeemResponse:
        """Redeem promo code, commit transaction, and return structured API payload."""
        normalized_code = code.strip().upper()
        credits_granted, wallet = await self._redeem_promo(host_id, normalized_code)
        await self.wallet_repo.session.commit()
        # Only after commit: a failed commit must not leave the credit on the live wallet.
        # Uses the wallet this redemption wrote (its version), never a post-commit re-read.
        await self.credit_redis_wallet_delta_if_active(wallet, "PROMO", credits_granted)
        return PromoRedeemResponse(
            code=normalized_code,
            credits_granted=credits_granted,
            promo_expires_at=wallet.promo_expires_at,
            wallet=build_wallet_detail_response(wallet),
        )

    async def list_topup_history(
        self,
        host_id: str,
        *,
        tx_type: str | None = None,
        provider: str | None = None,
        status: str | None = None,
        start_date: datetime | None = None,
        end_date: datetime | None = None,
        page: int = 1,
        limit: int = 20,
    ) -> TopupHistoryResponse:
        """Return paginated top-up, subscription, and promo credit transactions."""
        skip = (page - 1) * limit
        rows, total = await self.wallet_repo.list_topup_transactions(
            host_id,
            tx_type=tx_type,
            provider=provider,
            status=status,
            start_date=start_date,
            end_date=end_date,
            skip=skip,
            limit=limit,
        )
        items: list[TopupTransactionItem] = []
        for tx in rows:
            plan_code = tx.plan.code if tx.plan is not None else tx.metadata_json.get("planCode")
            pack_code = (
                tx.credit_pack.code
                if tx.credit_pack is not None
                else tx.metadata_json.get("packCode")
            )
            receipt_url = (
                f"/api/v1/wallets/transactions/{tx.id}/receipt"
                if tx.status == "SUCCEEDED"
                else None
            )
            items.append(
                TopupTransactionItem(
                    id=str(tx.id),
                    transaction_id=tx.transaction_id,
                    type=tx.type,
                    provider=tx.provider,
                    status=tx.status,
                    amount_usd=extract_amount_usd(tx),
                    credits_granted=Decimal(tx.credits_granted).quantize(TWO_DP),
                    bonus_credits=Decimal(tx.bonus_credits).quantize(TWO_DP),
                    bucket=tx.bucket,
                    plan_code=str(plan_code) if plan_code else None,
                    pack_code=str(pack_code) if pack_code else None,
                    receipt_url=receipt_url,
                    created_at=tx.created_at,
                    completed_at=tx.completed_at,
                )
            )
        return TopupHistoryResponse(items=items, total=total, page=page, limit=limit)

    async def list_usage_history(
        self,
        host_id: str,
        *,
        event_type: str | None = None,
        start_date: datetime | None = None,
        end_date: datetime | None = None,
        page: int = 1,
        limit: int = 20,
    ) -> UsageHistoryResponse:
        """Return paginated immutable credit_ledger rows for the authenticated host."""
        skip = (page - 1) * limit
        rows, total = await self.plan_repo.list_credit_ledger_paginated(
            host_id,
            event_type=event_type,
            start_date=start_date,
            end_date=end_date,
            skip=skip,
            limit=limit,
        )
        items = [
            UsageHistoryItem(
                id=str(entry.id),
                event_type=entry.event_type,
                reference_id=entry.reference_id,
                description=entry.description,
                credits_delta=Decimal(entry.credits_delta).quantize(TWO_DP),
                bucket_breakdown=dict(entry.bucket_breakdown or {}),
                balance_after=Decimal(entry.balance_after).quantize(TWO_DP),
                created_at=entry.created_at,
            )
            for entry in rows
        ]
        return UsageHistoryResponse(items=items, total=total, page=page, limit=limit)

    async def get_session_breakdown(
        self,
        host_id: str,
        room_id: str,
    ) -> SessionBreakdownResponse:
        """Aggregate per-second UsageLedger rows for a host-owned translation room."""
        room = await self.wallet_repo.get_room_for_host(room_id, host_id)
        if room is None:
            raise RoomNotFoundException(f"Room '{room_id}' not found")

        ledgers = await self.wallet_repo.list_usage_ledgers_for_room(room_id)

        total_audio_sec = Decimal("0.00")
        total_listener_sec = 0
        total_mt_chars = 0
        total_tts_chars = 0
        total_credits = Decimal("0.00")
        bucket_totals = {
            "promo": Decimal("0.00"),
            "plan": Decimal("0.00"),
            "topup": Decimal("0.00"),
        }

        intervals: list[SessionIntervalItem] = []
        for row in ledgers:
            total_audio_sec += Decimal(row.audio_seconds)
            total_listener_sec += int(row.listener_seconds)
            total_mt_chars += int(row.mt_character_count)
            total_tts_chars += int(row.tts_character_count)
            total_credits += Decimal(row.credits_deducted)

            bd = row.deducted_breakdown or {}
            for key in ("promo", "plan", "topup"):
                if key in bd:
                    bucket_totals[key] += Decimal(str(bd[key]))

            intervals.append(
                SessionIntervalItem(
                    interval_index=row.interval_index,
                    start_time=row.start_time,
                    end_time=row.end_time,
                    duration_seconds=Decimal(row.duration_seconds).quantize(TWO_DP),
                    audio_seconds=Decimal(row.audio_seconds).quantize(TWO_DP),
                    listener_seconds=row.listener_seconds,
                    mt_character_count=row.mt_character_count,
                    tts_character_count=row.tts_character_count,
                    credits_deducted=Decimal(row.credits_deducted).quantize(TWO_DP),
                    deducted_breakdown=dict(bd),
                )
            )

        pricing = get_settings().billing
        stt_credits = ((total_audio_sec / Decimal("60")) * pricing.stt_credits_per_min).quantize(
            TWO_DP, rounding=ROUND_HALF_UP
        )
        mt_credits = (
            (Decimal(total_mt_chars) / Decimal("1000")) * pricing.mt_credits_per_1k_chars
        ).quantize(TWO_DP, rounding=ROUND_HALF_UP)
        tts_credits = (
            (Decimal(total_tts_chars) / Decimal("1000")) * pricing.tts_credits_per_1k_chars
        ).quantize(TWO_DP, rounding=ROUND_HALF_UP)
        listener_credits = (
            (Decimal(total_listener_sec) / Decimal("6000")) * pricing.listener_credits_per_100_min
        ).quantize(TWO_DP, rounding=ROUND_HALF_UP)

        return SessionBreakdownResponse(
            room_id=room.id,
            room_title=room.title,
            total_audio_seconds=total_audio_sec.quantize(TWO_DP, rounding=ROUND_HALF_UP),
            total_listener_seconds=total_listener_sec,
            total_translated_chars=total_mt_chars,
            total_tts_chars=total_tts_chars,
            stt_credits=stt_credits,
            mt_credits=mt_credits,
            tts_credits=tts_credits,
            listener_credits=listener_credits,
            total_credits=total_credits.quantize(TWO_DP, rounding=ROUND_HALF_UP),
            bucket_breakdown={k: f"{v:.2f}" for k, v in bucket_totals.items()},
            intervals=intervals,
        )

    @staticmethod
    def render_session_breakdown_csv(breakdown: SessionBreakdownResponse) -> str:
        """Render a SessionBreakdownResponse into UTF-8 BOM CSV for Excel compatibility."""
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(
            [
                "interval_index",
                "start_time",
                "end_time",
                "duration_seconds",
                "audio_seconds",
                "listener_seconds",
                "mt_characters",
                "tts_characters",
                "credits_deducted",
                "promo_deducted",
                "plan_deducted",
                "topup_deducted",
            ]
        )
        for item in breakdown.intervals:
            bd = item.deducted_breakdown or {}
            writer.writerow(
                [
                    item.interval_index,
                    item.start_time.isoformat(),
                    item.end_time.isoformat(),
                    f"{item.duration_seconds:.2f}",
                    f"{item.audio_seconds:.2f}",
                    item.listener_seconds,
                    item.mt_character_count,
                    item.tts_character_count,
                    f"{item.credits_deducted:.2f}",
                    str(bd.get("promo", "0.00")),
                    str(bd.get("plan", "0.00")),
                    str(bd.get("topup", "0.00")),
                ]
            )
        return "\ufeff" + buf.getvalue()

    async def generate_receipt_pdf(
        self,
        host_id: str,
        tx_id: UUID,
        *,
        user_repo: UserRepository,
        receipt_service: ReceiptService,
        require_vat: bool = False,
    ) -> tuple[bytes, str]:
        """Generate a downloadable PDF receipt (and VAT info when entitled on BUSINESS+)."""
        tx = await self.wallet_repo.get_transaction_by_id(tx_id, host_id)
        if tx is None:
            raise PaymentTransactionNotFoundException()
        if tx.status != "SUCCEEDED":
            raise ReceiptNotAvailableException()

        include_vat = False
        if self.entitlement_guard is not None:
            if require_vat:
                await self.entitlement_guard.require_feature(host_id, "allowVatInvoice")
                include_vat = True
            else:
                resolved = await self.entitlement_guard.get_entitlements(host_id)
                include_vat = bool(resolved.entitlements.allow_vat_invoice)

        user = await user_repo.get_by_id(host_id, include_profile=True, include_wallet=True)
        customer_email = user.email if user is not None else host_id
        profile = user.profile if user is not None else None
        customer_name = profile.full_name if profile is not None else customer_email

        item_note: str | None = None
        if tx.plan is not None:
            item_desc = f"Gói {tx.plan.name} ({tx.plan.code})"
            item_note = "Chu kỳ 30 ngày · credit của gói được cấp mỗi kỳ"
        elif tx.credit_pack is not None:
            item_desc = f"Gói credit {tx.credit_pack.name} ({tx.credit_pack.code})"
            item_note = "Credit nạp thêm không hết hạn"
        else:
            item_desc = f"{tx.type} ({tx.provider})"

        ctx = ReceiptContext(
            transaction_id=tx.transaction_id,
            transaction_type=tx.type,
            provider=tx.provider,
            status=tx.status,
            created_at=tx.created_at,
            completed_at=tx.completed_at,
            amount_usd=extract_amount_usd(tx),
            credits_granted=Decimal(tx.credits_granted).quantize(TWO_DP),
            bonus_credits=Decimal(tx.bonus_credits).quantize(TWO_DP),
            bucket=tx.bucket,
            item_description=item_desc,
            customer_name=customer_name,
            customer_email=customer_email,
            include_vat_info=include_vat,
            company_name=profile.company_name if profile is not None else None,
            tax_code=profile.tax_code if profile is not None else None,
            company_address=profile.company_address if profile is not None else None,
            item_note=item_note,
        )
        pdf_bytes = await asyncio.to_thread(receipt_service.render_pdf, ctx)
        safe_tx_id = re.sub(r"[^A-Za-z0-9._-]", "_", tx.transaction_id)
        filename = f"receipt-{safe_tx_id}.pdf"
        return pdf_bytes, filename
