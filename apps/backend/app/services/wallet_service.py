"""Wallet and Billing Business Service.

Handles 3-bucket credit balance queries, top-ups (TOPUP bucket),
promo redemptions (PROMO bucket), and priority-ordered deductions (Promo -> Plan -> Top-up).
"""

from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy.exc import IntegrityError

from app.core.exceptions import (
    ConflictException,
    NotFoundException,
    ValidationException,
)
from app.models.plan import CreditLedger
from app.models.wallet import PaymentTransaction, PromoRedemption, Wallet
from app.repositories.plan_repository import PlanRepository
from app.repositories.wallet_repository import ZERO_CREDITS, WalletRepository

DEFAULT_PROMO_EXPIRY_DAYS = 30


class WalletService:
    """Service encapsulating 3-bucket credit management, top-ups, and usage deductions."""

    def __init__(
        self,
        wallet_repo: WalletRepository,
        plan_repo: PlanRepository | None = None,
    ) -> None:
        self.wallet_repo = wallet_repo
        self.plan_repo = plan_repo or PlanRepository(session=wallet_repo.session)

    async def get_wallet(self, host_id: str) -> Wallet:
        """Fetch host wallet or raise NotFoundException."""
        wallet = await self.wallet_repo.get_by_host_id(host_id)
        if not wallet:
            raise NotFoundException(f"Wallet for host '{host_id}' not found")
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
        credit_amount = amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if credit_amount <= ZERO_CREDITS:
            raise ValidationException("Top-up amount must be strictly greater than 0")

        # Idempotency check: prevent double-crediting
        existing_tx = await self.wallet_repo.get_transaction_by_provider_id(transaction_id)
        if existing_tx:
            raise ConflictException(f"Transaction '{transaction_id}' has already been processed")

        wallet = await self.wallet_repo.credit_bucket_atomic(
            host_id=host_id,
            bucket="TOPUP",
            amount=credit_amount,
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

        await self.plan_repo.record_credit_ledger(
            CreditLedger(
                host_id=host_id,
                event_type="GRANT_TOPUP",
                reference_id=transaction_id,
                description=f"Top-up via {provider}",
                credits_delta=credit_amount,
                bucket_breakdown={
                    "promo": "0.00",
                    "plan": "0.00",
                    "topup": f"{credit_amount:.2f}",
                },
                balance_after=wallet.total_credits,
            )
        )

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
            raise ValidationException("Usage cost cannot be negative")

        credit_cost = cost.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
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
                            and (
                                existing.expires_at.replace(tzinfo=UTC)
                                if existing.expires_at.tzinfo is None
                                else existing.expires_at
                            )
                            <= now
                        )
                    ):
                        raise NotFoundException("Promo code is invalid or expired")
                    raise ValidationException(
                        "Promo code has reached its maximum redemptions limit"
                    )

                redemption = PromoRedemption(
                    promo_code_id=promo.id,
                    user_id=host_id,
                    credit_amount=promo.credit_amount,
                )
                await self.wallet_repo.record_promo_redemption(redemption)
        except IntegrityError as exc:
            raise ConflictException("Promo code has already been redeemed") from exc

        credit_amount = promo.credit_amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        promo_expires_at = promo.expires_at or (now + timedelta(days=DEFAULT_PROMO_EXPIRY_DAYS))
        wallet = await self.wallet_repo.credit_bucket_atomic(
            host_id=host_id,
            bucket="PROMO",
            amount=credit_amount,
            expires_at=promo_expires_at,
        )

        await self.plan_repo.record_credit_ledger(
            CreditLedger(
                host_id=host_id,
                event_type="GRANT_PROMO",
                reference_id=f"promo_{promo.code}_{host_id}",
                description=f"Promo code redeemed: {promo.code}",
                credits_delta=credit_amount,
                bucket_breakdown={
                    "promo": f"{credit_amount:.2f}",
                    "plan": "0.00",
                    "topup": "0.00",
                },
                balance_after=wallet.total_credits,
            )
        )
        return credit_amount
