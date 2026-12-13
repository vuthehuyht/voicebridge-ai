"""Wallet and PaymentTransaction Async Repository.

Provides 3-bucket atomic credit operations (Promo -> Plan -> Top-up),
payment transaction persistence, promo code claiming, and expiry queries.
"""

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal
from uuid import UUID

from sqlalchemy import ColumnElement, and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import (
    AdminInsufficientBucketBalanceException,
    InsufficientWalletBalanceException,
    WalletNotFoundException,
)
from app.models.room import Room, UsageLedger
from app.models.wallet import (
    PaymentTransaction,
    PromoCode,
    PromoRedemption,
    Wallet,
    WalletPromoGrant,
)
from app.repositories.base import BaseRepository
from app.utils.credits import TWO_DP, ZERO_CREDITS
from app.utils.time import ensure_utc

CreditBucket = Literal["PROMO", "PLAN", "TOPUP"]

_BUCKET_ATTR_MAP: dict[str, str] = {
    "PROMO": "promo_credits",
    "PLAN": "plan_credits",
    "TOPUP": "topup_credits",
}

# Stripe Checkout Sessions expire after 32 min; keep a 5-min buffer before releasing
# an abandoned PENDING promo lock if `checkout.session.expired` is delayed or lost.
PENDING_PROMO_LOCK_TTL_SECONDS = 37 * 60


class WalletRepository(BaseRepository[Wallet]):
    """Repository handling 3-bucket Wallet, Transaction, and Promo Code database queries."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session=session, model_cls=Wallet)

    async def get_by_host_id(
        self,
        host_id: str,
        *,
        for_update: bool = False,
    ) -> Wallet | None:
        """Fetch host wallet record by host user ID."""
        stmt = select(Wallet).where(Wallet.host_id == host_id)
        if for_update:
            # populate_existing ensures SQLAlchemy refreshes stale identity-map values after lock.
            stmt = stmt.with_for_update().execution_options(populate_existing=True)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def _deduct_wallet_buckets(
        self,
        wallet: Wallet,
        normalized_amount: Decimal,
        preferred_bucket: CreditBucket | None,
    ) -> dict[str, Decimal]:
        """Deduct `normalized_amount` across buckets, prioritizing `preferred_bucket` if set."""
        order: list[CreditBucket] = ["PROMO", "PLAN", "TOPUP"]
        if preferred_bucket is not None and preferred_bucket in order:
            order = [preferred_bucket, *[b for b in order if b != preferred_bucket]]

        remaining = normalized_amount
        deducted: dict[str, Decimal] = {
            "promo": ZERO_CREDITS,
            "plan": ZERO_CREDITS,
            "topup": ZERO_CREDITS,
        }
        for bucket_name in order:
            if remaining <= ZERO_CREDITS:
                break
            attr = _BUCKET_ATTR_MAP[bucket_name]
            available = Decimal(getattr(wallet, attr))
            take = min(available, remaining)
            if take <= ZERO_CREDITS:
                continue
            setattr(wallet, attr, available - take)
            deducted[bucket_name.lower()] = take
            remaining -= take
            if bucket_name == "PROMO":
                await self._consume_promo_grants_fefo(wallet, take)
                if wallet.promo_credits == ZERO_CREDITS:
                    wallet.promo_expires_at = None
        return deducted

    async def deduct_credits_atomic(
        self,
        host_id: str,
        amount: Decimal,
        *,
        cap_to_balance: bool = False,
        preferred_bucket: CreditBucket | None = None,
    ) -> tuple[Wallet, dict[str, Decimal]]:
        """Atomically deduct credits (Promo -> Plan -> Top-up, or `preferred_bucket` first).

        Uses SELECT ... FOR UPDATE to serialize concurrent deductions across multiple rooms.
        When `cap_to_balance` is True (used during room-end / quota-exhausted flushes),
        deducts up to the remaining wallet balance so minor rounding drift never fails
        final settlement.
        """
        if amount < ZERO_CREDITS:
            raise ValueError("Deduction amount must be non-negative")

        normalized_amount = amount.quantize(TWO_DP, rounding=ROUND_HALF_UP)
        wallet = await self.get_by_host_id(host_id, for_update=True)
        if wallet is None:
            raise WalletNotFoundException()

        if normalized_amount == ZERO_CREDITS:
            return wallet, {"promo": ZERO_CREDITS, "plan": ZERO_CREDITS, "topup": ZERO_CREDITS}

        if wallet.total_credits < normalized_amount:
            if not cap_to_balance:
                raise InsufficientWalletBalanceException(
                    f"Insufficient credits: current balance is {wallet.total_credits} Cr, "
                    f"required {normalized_amount} Cr"
                )
            normalized_amount = wallet.total_credits
            if normalized_amount == ZERO_CREDITS:
                return wallet, {
                    "promo": ZERO_CREDITS,
                    "plan": ZERO_CREDITS,
                    "topup": ZERO_CREDITS,
                }

        breakdown = await self._deduct_wallet_buckets(wallet, normalized_amount, preferred_bucket)
        await self.session.flush()
        await self.session.refresh(wallet)
        return wallet, breakdown

    async def credit_bucket_atomic(
        self,
        host_id: str,
        bucket: CreditBucket,
        amount: Decimal,
        *,
        expires_at: datetime | None = None,
        source_reference: str | None = None,
    ) -> Wallet:
        """Atomically credit a specific bucket (PROMO, PLAN, or TOPUP)."""
        normalized_amount = amount.quantize(TWO_DP, rounding=ROUND_HALF_UP)
        if normalized_amount <= ZERO_CREDITS:
            raise ValueError("Credit amount must be strictly positive")

        wallet = await self.get_by_host_id(host_id, for_update=True)
        if wallet is None:
            raise WalletNotFoundException()

        normalized_expires = ensure_utc(expires_at) if expires_at is not None else None

        if bucket == "PROMO":
            await self._credit_promo_bucket(
                wallet, normalized_amount, normalized_expires, source_reference=source_reference
            )
        elif bucket == "PLAN":
            wallet.plan_credits = wallet.plan_credits + normalized_amount
            if normalized_expires is not None:
                wallet.plan_credits_expires_at = normalized_expires
        elif bucket == "TOPUP":
            wallet.topup_credits = wallet.topup_credits + normalized_amount
        else:
            raise ValueError(f"Unsupported credit bucket: {bucket}")

        await self.session.flush()
        await self.session.refresh(wallet)
        return wallet

    async def debit_bucket_atomic(
        self,
        host_id: str,
        bucket: CreditBucket,
        amount: Decimal,
    ) -> Wallet:
        """Atomically debit a specific bucket (PROMO, PLAN, or TOPUP) with row lock."""
        normalized_amount = amount.quantize(TWO_DP, rounding=ROUND_HALF_UP)
        if normalized_amount <= ZERO_CREDITS:
            raise ValueError("Debit amount must be strictly positive")

        bucket_attr = _BUCKET_ATTR_MAP.get(bucket)
        if bucket_attr is None:
            raise ValueError(f"Unsupported credit bucket: {bucket}")

        wallet = await self.get_by_host_id(host_id, for_update=True)
        if wallet is None:
            raise WalletNotFoundException()

        current_balance = Decimal(getattr(wallet, bucket_attr))
        if current_balance < normalized_amount:
            raise AdminInsufficientBucketBalanceException(
                f"Insufficient {bucket} credits: {current_balance} < {normalized_amount}"
            )
        setattr(wallet, bucket_attr, current_balance - normalized_amount)

        if bucket == "PROMO":
            await self._consume_promo_grants_fefo(wallet, normalized_amount)
            if wallet.promo_credits == ZERO_CREDITS:
                wallet.promo_expires_at = None

        await self.session.flush()
        await self.session.refresh(wallet)
        return wallet

    async def list_active_promo_grants(
        self, host_id: str, *, for_update: bool = False
    ) -> list[WalletPromoGrant]:
        """Return non-empty promo grants ordered earliest-expiry-first (FEFO)."""
        stmt = (
            select(WalletPromoGrant)
            .where(
                WalletPromoGrant.host_id == host_id,
                WalletPromoGrant.remaining_credits > ZERO_CREDITS,
            )
            .order_by(WalletPromoGrant.expires_at.asc(), WalletPromoGrant.created_at.asc())
        )
        if for_update:
            stmt = stmt.with_for_update().execution_options(populate_existing=True)
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def _credit_promo_bucket(
        self,
        wallet: Wallet,
        amount: Decimal,
        expires_at: datetime | None,
        *,
        source_reference: str | None = None,
    ) -> None:
        existing_balance = Decimal(wallet.promo_credits)
        wallet.promo_credits = existing_balance + amount
        if expires_at is None:
            return

        active_grants = await self.list_active_promo_grants(wallet.host_id, for_update=True)
        # Preserve any legacy/ORM-seeded promo balance as its own tranche before stacking.
        if not active_grants and existing_balance > ZERO_CREDITS and wallet.promo_expires_at:
            legacy_grant = WalletPromoGrant(
                host_id=wallet.host_id,
                initial_credits=existing_balance,
                remaining_credits=existing_balance,
                expires_at=ensure_utc(wallet.promo_expires_at),
                source_reference="legacy_balance",
            )
            self.session.add(legacy_grant)
            active_grants.append(legacy_grant)

        new_grant = WalletPromoGrant(
            host_id=wallet.host_id,
            initial_credits=amount,
            remaining_credits=amount,
            expires_at=expires_at,
            source_reference=source_reference,
        )
        self.session.add(new_grant)
        active_grants.append(new_grant)
        wallet.promo_expires_at = min(ensure_utc(g.expires_at) for g in active_grants)

    async def _consume_promo_grants_fefo(self, wallet: Wallet, deducted: Decimal) -> None:
        active_grants = await self.list_active_promo_grants(wallet.host_id, for_update=True)
        if not active_grants:
            return

        to_consume = deducted
        remaining_expiries: list[datetime] = []
        for grant in active_grants:
            if to_consume > ZERO_CREDITS:
                take = min(Decimal(grant.remaining_credits), to_consume)
                grant.remaining_credits = Decimal(grant.remaining_credits) - take
                to_consume -= take
            if Decimal(grant.remaining_credits) > ZERO_CREDITS:
                remaining_expiries.append(ensure_utc(grant.expires_at))

        wallet.promo_expires_at = min(remaining_expiries) if remaining_expiries else None

    async def expire_due_promo_grants(self, wallet: Wallet, now: datetime) -> Decimal:
        """Expire only promo tranches due at `now`; keep newer grants & update earliest expiry."""
        current_promo = Decimal(wallet.promo_credits)
        if current_promo <= ZERO_CREDITS:
            return ZERO_CREDITS

        active_grants = await self.list_active_promo_grants(wallet.host_id, for_update=True)
        if not active_grants:
            if wallet.promo_expires_at is None or ensure_utc(wallet.promo_expires_at) > now:
                return ZERO_CREDITS
            wallet.promo_credits = ZERO_CREDITS
            wallet.promo_expires_at = None
            return current_promo

        expired_sum = ZERO_CREDITS
        surviving_expiries: list[datetime] = []
        for grant in active_grants:
            grant_exp = ensure_utc(grant.expires_at)
            if grant_exp <= now:
                due_amount = Decimal(grant.remaining_credits)
                expired_sum += due_amount
                grant.expired_credits = Decimal(grant.expired_credits or 0) + due_amount
                grant.remaining_credits = ZERO_CREDITS
            else:
                surviving_expiries.append(grant_exp)

        if expired_sum <= ZERO_CREDITS:
            return ZERO_CREDITS

        actual_expired = min(current_promo, expired_sum)
        wallet.promo_credits = current_promo - actual_expired
        wallet.promo_expires_at = (
            min(surviving_expiries)
            if surviving_expiries and wallet.promo_credits > ZERO_CREDITS
            else None
        )
        return actual_expired

    async def sum_expiring_promo_credits(self, wallet: Wallet, *, cutoff: datetime) -> Decimal:
        """Sum promotional credits expiring on or before `cutoff` (for T-3 reminders)."""
        active_grants = await self.list_active_promo_grants(wallet.host_id)
        if not active_grants:
            return Decimal(wallet.promo_credits)
        expiring = sum(
            (
                Decimal(g.remaining_credits)
                for g in active_grants
                if ensure_utc(g.expires_at) <= cutoff
            ),
            ZERO_CREDITS,
        )
        return min(Decimal(wallet.promo_credits), expiring)

    async def list_wallets_with_expired_promo(self, now: datetime) -> Sequence[Wallet]:
        """Find wallets holding non-zero promo_credits whose promo_expires_at has passed."""
        stmt = select(Wallet).where(
            and_(
                Wallet.promo_credits > ZERO_CREDITS,
                Wallet.promo_expires_at.is_not(None),
                Wallet.promo_expires_at <= now,
            )
        )
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def list_host_ids_with_expired_promo(self, now: datetime) -> list[str]:
        """Return host IDs with expired promo_credits without populating the ORM identity map."""
        stmt = select(Wallet.host_id).where(
            and_(
                Wallet.promo_credits > ZERO_CREDITS,
                Wallet.promo_expires_at.is_not(None),
                Wallet.promo_expires_at <= now,
            )
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def list_wallets_with_expiring_promo(
        self,
        now: datetime,
        *,
        within_days: int = 3,
    ) -> Sequence[Wallet]:
        """Find wallets with promo_credits expiring within within_days for T-3 reminders."""
        upper_bound = now + timedelta(days=within_days)
        stmt = (
            select(Wallet)
            .where(
                and_(
                    Wallet.promo_credits > ZERO_CREDITS,
                    Wallet.promo_expires_at.is_not(None),
                    Wallet.promo_expires_at > now,
                    Wallet.promo_expires_at <= upper_bound,
                )
            )
            .options(selectinload(Wallet.host))
        )
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def create_transaction(self, tx: PaymentTransaction) -> PaymentTransaction:
        """Persist a payment or micro-billing transaction record."""
        self.session.add(tx)
        await self.session.flush()
        await self.session.refresh(tx)
        return tx

    async def get_transaction_by_provider_id(
        self,
        transaction_id: str,
        *,
        for_update: bool = False,
    ) -> PaymentTransaction | None:
        """Find an external payment transaction by provider transaction reference ID."""
        stmt = select(PaymentTransaction).where(PaymentTransaction.transaction_id == transaction_id)
        if for_update:
            stmt = stmt.with_for_update().execution_options(populate_existing=True)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_vietqr_transactions_pending_stripe_cancel(
        self, marker_key: str, *, limit: int = 50
    ) -> list[PaymentTransaction]:
        """Settled VietQR subscription payments whose replaced Stripe subscription is live."""
        stmt = (
            select(PaymentTransaction)
            .where(
                PaymentTransaction.provider == "VIETQR",
                PaymentTransaction.type == "SUBSCRIPTION",
                PaymentTransaction.metadata_json[marker_key].as_string().is_not(None),
            )
            .order_by(PaymentTransaction.created_at.asc())
            .with_for_update(skip_locked=True)
            .limit(limit)
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def get_latest_pending_auto_topup(
        self,
        host_id: str,
        *,
        created_after: datetime,
    ) -> PaymentTransaction | None:
        """Newest unsettled Auto Top-up charge of a host created after `created_after`."""
        stmt = (
            select(PaymentTransaction)
            .where(
                PaymentTransaction.host_id == host_id,
                PaymentTransaction.type == "AUTO_TOP_UP",
                PaymentTransaction.status == "PENDING",
                PaymentTransaction.created_at > created_after,
            )
            .order_by(PaymentTransaction.created_at.desc())
            .limit(1)
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_transaction_by_id(
        self,
        tx_id: UUID,
        host_id: str,
    ) -> PaymentTransaction | None:
        """Fetch a host-owned payment transaction by primary key UUID with plan/pack loaded."""
        stmt = (
            select(PaymentTransaction)
            .where(
                PaymentTransaction.id == tx_id,
                PaymentTransaction.host_id == host_id,
            )
            .options(
                selectinload(PaymentTransaction.plan),
                selectinload(PaymentTransaction.credit_pack),
            )
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_transactions(
        self,
        host_id: str,
        skip: int = 0,
        limit: int = 50,
    ) -> Sequence[PaymentTransaction]:
        """Fetch paginated transaction history for a host."""
        stmt = (
            select(PaymentTransaction)
            .where(PaymentTransaction.host_id == host_id)
            .order_by(PaymentTransaction.created_at.desc())
            .offset(skip)
            .limit(limit)
        )
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def list_topup_transactions(
        self,
        host_id: str,
        *,
        tx_type: str | None = None,
        provider: str | None = None,
        status: str | None = None,
        start_date: datetime | None = None,
        end_date: datetime | None = None,
        skip: int = 0,
        limit: int = 20,
    ) -> tuple[Sequence[PaymentTransaction], int]:
        """Fetch filtered, paginated top-up / subscription / promo payment transactions."""
        conditions = [
            PaymentTransaction.host_id == host_id,
            PaymentTransaction.type != "USAGE_DEDUCTION",
        ]
        if tx_type:
            conditions.append(PaymentTransaction.type == tx_type.strip().upper())
        if provider:
            conditions.append(PaymentTransaction.provider == provider.strip().upper())
        if status:
            conditions.append(PaymentTransaction.status == status.strip().upper())
        if start_date is not None:
            conditions.append(PaymentTransaction.created_at >= ensure_utc(start_date))
        if end_date is not None:
            conditions.append(PaymentTransaction.created_at <= ensure_utc(end_date))

        count_stmt = select(func.count(PaymentTransaction.id)).where(*conditions)
        total = int((await self.session.execute(count_stmt)).scalar_one() or 0)

        stmt = (
            select(PaymentTransaction)
            .where(*conditions)
            .options(
                selectinload(PaymentTransaction.plan),
                selectinload(PaymentTransaction.credit_pack),
            )
            .order_by(PaymentTransaction.created_at.desc())
            .offset(skip)
            .limit(limit)
        )
        result = await self.session.execute(stmt)
        return result.scalars().all(), total

    async def get_room_for_host(self, room_id: str, host_id: str) -> Room | None:
        """Fetch a room owned by host_id (used for session usage breakdown authorization)."""
        stmt = select(Room).where(Room.id == room_id, Room.host_id == host_id)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_usage_ledgers_for_room(self, room_id: str) -> Sequence[UsageLedger]:
        """Fetch all ordered per-interval UsageLedger records for a room."""
        stmt = (
            select(UsageLedger)
            .where(UsageLedger.room_id == room_id)
            .order_by(UsageLedger.interval_index.asc())
        )
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def get_next_usage_interval_index(self, room_id: str) -> int:
        """Return the next sequential interval_index for a room's UsageLedger rows."""
        stmt = select(func.coalesce(func.max(UsageLedger.interval_index), 0)).where(
            UsageLedger.room_id == room_id
        )
        current_max = int((await self.session.execute(stmt)).scalar_one() or 0)
        return current_max + 1

    async def sum_usage_ledgers_for_room(
        self, room_id: str
    ) -> tuple[Decimal, dict[str, Decimal]]:
        """Aggregate total credits_deducted and 3-bucket breakdown from usage_ledger."""
        ledgers = await self.list_usage_ledgers_for_room(room_id)
        total = ZERO_CREDITS
        breakdown: dict[str, Decimal] = {
            "promo": ZERO_CREDITS,
            "plan": ZERO_CREDITS,
            "topup": ZERO_CREDITS,
        }
        for row in ledgers:
            total += Decimal(row.credits_deducted)
            raw_bd = row.deducted_breakdown if isinstance(row.deducted_breakdown, dict) else {}
            for bucket_key in ("promo", "plan", "topup"):
                breakdown[bucket_key] += Decimal(str(raw_bd.get(bucket_key, "0.00")))
        return (
            total.quantize(TWO_DP, rounding=ROUND_HALF_UP),
            {
                key: value.quantize(TWO_DP, rounding=ROUND_HALF_UP)
                for key, value in breakdown.items()
            },
        )

    async def get_promo_code_by_code(
        self, code: str, *, active_only: bool = True, for_update: bool = False
    ) -> PromoCode | None:
        """Look up a promo code by its normalized code identifier."""
        stmt = select(PromoCode).where(PromoCode.code == code.strip().upper())
        if active_only:
            stmt = stmt.where(PromoCode.is_active.is_(True))
        if for_update:
            stmt = stmt.with_for_update().execution_options(populate_existing=True)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def claim_promo_code_atomic(self, code: str, now: datetime) -> PromoCode | None:
        """Atomically increment promo redemptions_count only for active CREDIT_GRANT codes."""
        normalized_code = code.strip().upper()
        stmt = (
            update(PromoCode)
            .where(
                PromoCode.code == normalized_code,
                PromoCode.promo_type == "CREDIT_GRANT",
                PromoCode.is_active.is_(True),
                PromoCode.redemptions_count < PromoCode.max_redemptions,
                or_(PromoCode.expires_at.is_(None), PromoCode.expires_at > now),
            )
            .values(redemptions_count=PromoCode.redemptions_count + 1)
            .returning(PromoCode)
        )
        result = await self.session.execute(stmt)
        claimed = result.scalar_one_or_none()
        if claimed is not None:
            await self.session.flush()
        return claimed

    async def get_promo_code_by_id(self, promo_id: UUID) -> PromoCode | None:
        """Fetch a PromoCode by primary key."""
        stmt = select(PromoCode).where(PromoCode.id == promo_id)
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def has_user_redeemed_promo(
        self, promo_code_id: UUID, user_id: str
    ) -> bool:
        """True when this user already has a recorded redemption for `promo_code_id`."""
        stmt = select(PromoRedemption.id).where(
            PromoRedemption.promo_code_id == promo_code_id,
            PromoRedemption.user_id == user_id,
        )
        return (await self.session.execute(stmt)).scalar_one_or_none() is not None

    @staticmethod
    def _pending_promo_checkout_filters(
        promo_code_id: UUID, now: datetime | None
    ) -> list[ColumnElement[bool]]:
        """Unexpired PENDING Stripe checkouts whose metadata reserves `promo_code_id`."""
        cutoff = (now or datetime.now(UTC)) - timedelta(seconds=PENDING_PROMO_LOCK_TTL_SECONDS)
        return [
            PaymentTransaction.provider == "STRIPE",
            PaymentTransaction.status == "PENDING",
            PaymentTransaction.created_at > cutoff,
            # Filter in SQL: these run while the promo row is locked, so they must not load
            # every recent pending checkout's metadata into Python.
            PaymentTransaction.metadata_json["promoCodeId"].as_string() == str(promo_code_id),
        ]

    async def list_host_pending_stripe_promo_checkouts(
        self,
        host_id: str,
        promo_code_id: UUID,
        *,
        now: datetime | None = None,
    ) -> list[PaymentTransaction]:
        """Unexpired PENDING Stripe checkouts of `host_id` that reserve `promo_code_id`."""
        stmt = select(PaymentTransaction).where(
            PaymentTransaction.host_id == host_id,
            *self._pending_promo_checkout_filters(promo_code_id, now),
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def has_pending_stripe_promo_checkout(
        self,
        host_id: str,
        promo_code_id: UUID,
        *,
        now: datetime | None = None,
    ) -> bool:
        """True when the host has an unexpired PENDING Stripe checkout reserving `promo_code_id`."""
        pending = await self.list_host_pending_stripe_promo_checkouts(
            host_id, promo_code_id, now=now
        )
        return bool(pending)

    async def count_pending_stripe_promo_checkouts(
        self,
        promo_code_id: UUID,
        *,
        now: datetime | None = None,
    ) -> int:
        """Count unexpired PENDING Stripe checkouts holding `promo_code_id` across all hosts."""
        stmt = select(func.count(PaymentTransaction.id)).where(
            *self._pending_promo_checkout_filters(promo_code_id, now)
        )
        return int((await self.session.execute(stmt)).scalar_one())

    async def increment_promo_redemption_count(self, promo_id: UUID) -> None:
        """Atomically increment redemptions_count by 1 for a completed Stripe discount."""
        stmt = (
            update(PromoCode)
            .where(PromoCode.id == promo_id)
            .values(redemptions_count=PromoCode.redemptions_count + 1)
        )
        await self.session.execute(stmt)
        await self.session.flush()

    async def record_promo_redemption(self, redemption: PromoRedemption) -> PromoRedemption:
        """Record promo code redemption."""
        self.session.add(redemption)
        await self.session.flush()
        await self.session.refresh(redemption)
        return redemption
