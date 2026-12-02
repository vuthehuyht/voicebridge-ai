"""Background Off-Session Stripe Auto Top-up Worker (TASK-PAY-05).

Triggers an off-session Stripe PaymentIntent when a BUSINESS+ host's total credits
fall below `auto_topup_threshold_credits`, protected by a 5-minute Redis distributed
lock (`lock:auto_topup:{hostId}`) to prevent duplicate charges across concurrent ticks.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal

import redis.asyncio as aioredis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.exceptions import AppException
from app.integrations.stripe import BaseStripeClient, get_stripe_client
from app.models.plan import CreditPack
from app.models.user import User
from app.models.wallet import PaymentTransaction
from app.repositories.plan_repository import PlanRepository
from app.repositories.user_repository import UserRepository
from app.repositories.wallet_repository import WalletRepository
from app.services.entitlement_guard import EntitlementGuard
from app.services.notification_service import NotificationEvent, NotificationService
from app.services.payment_service import payment_email_context
from app.services.topup_pricing import active_topup_bonus_pct, compute_topup_bonus
from app.services.wallet_service import WalletService
from app.utils.credits import ZERO_CREDITS, usd_to_cents

logger = logging.getLogger(__name__)

AUTO_TOPUP_LOCK_TTL_SECONDS = 300  # 5 minutes


def auto_topup_lock_key(host_id: str) -> str:
    """Return Redis distributed lock key preventing duplicate Auto Top-up charges."""
    return f"lock:auto_topup:{host_id}"


@dataclass(frozen=True, slots=True)
class _AutoTopupCandidate:
    """An eligible host and the pack/price to charge, resolved before any Stripe call."""

    user: User
    customer_id: str
    payment_method_id: str
    pack: CreditPack
    bonus_pct: int
    bonus_credits: Decimal
    total_credits: Decimal


class AutoTopupWorker:
    """Executes idempotent off-session Stripe Auto Top-up charges for eligible hosts."""

    def __init__(
        self,
        *,
        session_factory: async_sessionmaker[AsyncSession],
        redis_client: aioredis.Redis,
        stripe_client: BaseStripeClient | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._redis = redis_client
        self._stripe = stripe_client or get_stripe_client()

    async def trigger_if_needed(self, host_id: str) -> bool:
        """Check threshold and charge the host's default card off-session if eligible.

        Returns True when an Auto Top-up charge succeeded and credited the wallet.
        """
        lock_key = auto_topup_lock_key(host_id)
        acquired = await self._redis.set(lock_key, "1", ex=AUTO_TOPUP_LOCK_TTL_SECONDS, nx=True)
        if not acquired:
            return False

        # Keep the 5-minute cooldown lock ONLY after an actual Stripe charge attempt;
        # release it immediately on eligibility early-returns so crossing the threshold
        # a few seconds later is never blocked.
        charge_attempted = False
        try:
            async with self._session_factory() as session:
                plan_repo = PlanRepository(session=session)
                guard = EntitlementGuard(plan_repo=plan_repo, redis_client=self._redis)
                wallet_svc = WalletService(
                    wallet_repo=WalletRepository(session=session),
                    plan_repo=plan_repo,
                    entitlement_guard=guard,
                    redis_client=self._redis,
                )
                candidate = await self._load_candidate(session, guard, wallet_svc, host_id)
                if candidate is None:
                    return False

                tx_ref = f"autotopup_{uuid.uuid4().hex[:16]}"
                charge_attempted = True
                try:
                    intent = await self._stripe.create_off_session_payment_intent(
                        customer_id=candidate.customer_id,
                        payment_method_id=candidate.payment_method_id,
                        amount_cents=usd_to_cents(candidate.pack.price_usd),
                        currency="usd",
                        metadata={
                            "host_id": host_id,
                            "pack_code": candidate.pack.code,
                            "transaction_id": tx_ref,
                        },
                        idempotency_key=tx_ref,
                    )
                except AppException as exc:
                    logger.warning(
                        "Auto Top-up off-session charge failed for host %s: %s", host_id, exc
                    )
                    await self._record_failed_charge(
                        session, wallet_svc, candidate, host_id, tx_ref, str(exc.message)
                    )
                    return False

                if intent.status != "succeeded":
                    await self._disable_auto_topup(wallet_svc.wallet_repo, host_id)
                    await session.commit()
                    return False

                await self._apply_successful_charge(
                    session, wallet_svc, candidate, host_id, tx_ref, intent.id
                )
                return True
        finally:
            if not charge_attempted:
                await self._redis.delete(lock_key)

    @staticmethod
    async def _load_candidate(
        session: AsyncSession,
        guard: EntitlementGuard,
        wallet_svc: WalletService,
        host_id: str,
    ) -> _AutoTopupCandidate | None:
        """Return what to charge, or None when the host is not eligible right now."""
        resolved = await guard.get_entitlements(host_id)
        if not resolved.entitlements.allow_auto_topup:
            return None

        # Read without FOR UPDATE before external Stripe HTTP call; the Redis lock +
        # Stripe idempotency_key serialize charges without holding DB row locks across I/O.
        wallet = await wallet_svc.wallet_repo.get_by_host_id(host_id, for_update=False)
        if (
            wallet is None
            or not wallet.auto_topup_enabled
            or not wallet.default_payment_method_id
            or wallet.auto_topup_pack is None
            or wallet.auto_topup_threshold_credits is None
            or wallet.total_credits >= wallet.auto_topup_threshold_credits
        ):
            return None

        user = await UserRepository(session=session).get_by_id(
            host_id, include_profile=True, include_wallet=True
        )
        if user is None or user.profile is None or not user.profile.stripe_customer_id:
            return None

        pack = wallet.auto_topup_pack
        subscription = await wallet_svc.plan_repo.get_subscription_by_host_id(
            host_id, include_plan=True
        )
        bonus_pct = active_topup_bonus_pct(subscription)
        bonus_credits, total_credits = compute_topup_bonus(pack.base_credits, bonus_pct)
        return _AutoTopupCandidate(
            user=user,
            customer_id=user.profile.stripe_customer_id,
            payment_method_id=wallet.default_payment_method_id,
            pack=pack,
            bonus_pct=bonus_pct,
            bonus_credits=bonus_credits,
            total_credits=total_credits,
        )

    @staticmethod
    async def _disable_auto_topup(wallet_repo: WalletRepository, host_id: str) -> None:
        """Pause Auto Top-up after a declined charge so the card is not retried every tick."""
        locked_wallet = await wallet_repo.get_by_host_id(host_id, for_update=True)
        if locked_wallet is not None:
            locked_wallet.auto_topup_enabled = False

    async def _record_failed_charge(
        self,
        session: AsyncSession,
        wallet_svc: WalletService,
        candidate: _AutoTopupCandidate,
        host_id: str,
        tx_ref: str,
        error_message: str,
    ) -> None:
        await self._disable_auto_topup(wallet_svc.wallet_repo, host_id)
        pack = candidate.pack
        await wallet_svc.wallet_repo.create_transaction(
            PaymentTransaction(
                host_id=host_id,
                transaction_id=tx_ref,
                type="AUTO_TOP_UP",
                provider="STRIPE",
                amount=candidate.total_credits,
                credits_granted=ZERO_CREDITS,
                bonus_credits=ZERO_CREDITS,
                bucket="TOPUP",
                credit_pack_id=pack.id,
                status="FAILED",
                metadata_json={
                    "amountUsd": f"{pack.price_usd:.2f}",
                    "packCode": pack.code,
                    "error": error_message,
                },
            )
        )
        await session.commit()
        await NotificationService(redis_client=self._redis).send(
            event=NotificationEvent.AUTO_TOPUP_FAILED,
            to_email=candidate.user.email,
            context={"packCode": pack.code, "reason": error_message},
            dedup_key=f"auto_topup_fail:{tx_ref}",
        )

    async def _apply_successful_charge(
        self,
        session: AsyncSession,
        wallet_svc: WalletService,
        candidate: _AutoTopupCandidate,
        host_id: str,
        tx_ref: str,
        payment_intent_id: str,
    ) -> None:
        pack = candidate.pack
        total_credits = candidate.total_credits
        wallet = await wallet_svc.grant_bucket_credits(
            host_id=host_id,
            bucket="TOPUP",
            amount=total_credits,
            event_type="GRANT_AUTO_TOPUP",
            reference_id=tx_ref,
            description=f"Auto Top-up {pack.name} (+{candidate.bonus_pct}% bonus)",
        )
        auto_tx = await wallet_svc.wallet_repo.create_transaction(
            PaymentTransaction(
                host_id=host_id,
                transaction_id=tx_ref,
                type="AUTO_TOP_UP",
                provider="STRIPE",
                amount=total_credits,
                credits_granted=total_credits,
                bonus_credits=candidate.bonus_credits,
                bucket="TOPUP",
                credit_pack_id=pack.id,
                status="SUCCEEDED",
                metadata_json={
                    "amountUsd": f"{pack.price_usd:.2f}",
                    "packCode": pack.code,
                    "bonusPct": candidate.bonus_pct,
                    "stripePaymentIntentId": payment_intent_id,
                },
                completed_at=datetime.now(UTC),
            )
        )
        await session.commit()
        await wallet_svc.credit_redis_wallet_delta_if_active(host_id, "TOPUP", total_credits)
        await NotificationService(redis_client=self._redis).send(
            event=NotificationEvent.PAYMENT_SUCCEEDED,
            to_email=candidate.user.email,
            context=payment_email_context(
                auto_tx,
                purchase_type="AUTO_TOPUP",
                item_name=f"Gói credit {pack.name} ({pack.code})",
                balance_after=wallet.total_credits,
            ),
            dedup_key=f"auto_topup_ok:{tx_ref}",
        )
