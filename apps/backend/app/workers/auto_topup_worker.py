"""Background Off-Session Stripe Auto Top-up Worker (TASK-PAY-05).

Triggers an off-session Stripe PaymentIntent when a BUSINESS+ host's total credits
fall below `auto_topup_threshold_credits`, protected by a 5-minute Redis distributed
lock (`lock:auto_topup:{hostId}`) to prevent duplicate charges across concurrent ticks.

Every charge is first recorded as a PENDING `payment_transactions` row whose
`transaction_id` is the Stripe idempotency key. When Stripe's answer is lost (timeout,
5xx) or the intent is still `processing`, the row stays PENDING: the next trigger replays
the same request with the same key (Stripe returns the original outcome instead of
charging again), and the `payment_intent.*` webhooks settle it otherwise.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import redis.asyncio as aioredis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.exceptions import AppException, ServiceUnavailableException
from app.integrations.stripe import BaseStripeClient, get_stripe_client
from app.models.plan import CreditPack
from app.models.wallet import PaymentTransaction
from app.repositories.plan_repository import PlanRepository
from app.repositories.user_repository import UserRepository
from app.repositories.wallet_repository import WalletRepository
from app.services.entitlement_guard import EntitlementGuard
from app.services.notification_service import NotificationService
from app.services.payment_service import PaymentService
from app.services.topup_pricing import active_topup_bonus_pct, compute_topup_bonus
from app.services.wallet_service import WalletService
from app.utils.credits import usd_to_cents

logger = logging.getLogger(__name__)

AUTO_TOPUP_LOCK_TTL_SECONDS = 300  # 5 minutes
# Stripe keeps idempotency keys for 24h; only replay an unsettled charge well inside that.
PENDING_CHARGE_REPLAY_WINDOW = timedelta(hours=23)


def auto_topup_lock_key(host_id: str) -> str:
    """Return Redis distributed lock key preventing duplicate Auto Top-up charges."""
    return f"lock:auto_topup:{host_id}"


@dataclass(frozen=True, slots=True)
class _AutoTopupCandidate:
    """An eligible host and the pack/price to charge, resolved before any Stripe call."""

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
        self._auto_topup_disabled = False

    @property
    def auto_topup_disabled(self) -> bool:
        """True when auto top-up is disabled in PG or was just disabled by a failed charge."""
        return self._auto_topup_disabled

    async def trigger_if_needed(self, host_id: str) -> bool:
        """Check threshold and charge the host's default card off-session if eligible.

        Returns True when this call credited the wallet; False otherwise, including when the
        charge is left PENDING or a payment_intent.* webhook settled it first.
        """
        self._auto_topup_disabled = False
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
                payments = self._payment_service(session)
                candidate = await self._load_candidate(
                    session, payments.entitlement_guard, payments.wallet_service, host_id
                )
                if candidate is None:
                    return False
                tx = await self._pending_charge(payments.wallet_repo, candidate, host_id)
                charge_attempted = True
                return await self._charge(payments, tx)
        finally:
            if not charge_attempted:
                await self._redis.delete(lock_key)

    def _payment_service(self, session: AsyncSession) -> PaymentService:
        plan_repo = PlanRepository(session=session)
        wallet_repo = WalletRepository(session=session)
        guard = EntitlementGuard(plan_repo=plan_repo, redis_client=self._redis)
        return PaymentService(
            wallet_repo=wallet_repo,
            plan_repo=plan_repo,
            user_repo=UserRepository(session=session),
            entitlement_guard=guard,
            wallet_service=WalletService(
                wallet_repo=wallet_repo,
                plan_repo=plan_repo,
                entitlement_guard=guard,
                redis_client=self._redis,
            ),
            notification_service=NotificationService(redis_client=self._redis),
            stripe_client=self._stripe,
            redis_client=self._redis,
        )

    async def _load_candidate(
        self,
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
        if wallet is None or not wallet.auto_topup_enabled:
            self._auto_topup_disabled = True
            return None
        if (
            not wallet.default_payment_method_id
            or wallet.auto_topup_pack is None
            or wallet.auto_topup_threshold_credits is None
            or wallet.total_credits >= wallet.auto_topup_threshold_credits
        ):
            return None

        user = await UserRepository(session=session).get_by_id(host_id, include_profile=True)
        if user is None or user.profile is None or not user.profile.stripe_customer_id:
            return None

        pack = wallet.auto_topup_pack
        subscription = await wallet_svc.plan_repo.get_subscription_by_host_id(
            host_id, include_plan=True
        )
        bonus_pct = active_topup_bonus_pct(subscription)
        bonus_credits, total_credits = compute_topup_bonus(pack.base_credits, bonus_pct)
        return _AutoTopupCandidate(
            customer_id=user.profile.stripe_customer_id,
            payment_method_id=wallet.default_payment_method_id,
            pack=pack,
            bonus_pct=bonus_pct,
            bonus_credits=bonus_credits,
            total_credits=total_credits,
        )

    @staticmethod
    async def _pending_charge(
        wallet_repo: WalletRepository, candidate: _AutoTopupCandidate, host_id: str
    ) -> PaymentTransaction:
        """Reuse an unsettled charge (same idempotency key) or record a new PENDING one.

        A replay is skipped when the card changed: if the first request never reached Stripe,
        replaying it would charge the card the host just replaced. That row is left for the
        payment_intent.* webhooks. A changed pack still replays, so one top-up is one charge.
        """
        existing = await wallet_repo.get_latest_pending_auto_topup(
            host_id, created_after=datetime.now(UTC) - PENDING_CHARGE_REPLAY_WINDOW
        )
        if existing is not None and (
            existing.metadata_json.get("stripeCustomerId") == candidate.customer_id
            and existing.metadata_json.get("stripePaymentMethodId") == candidate.payment_method_id
        ):
            return existing

        pack = candidate.pack
        tx = await wallet_repo.create_transaction(
            PaymentTransaction(
                host_id=host_id,
                transaction_id=f"autotopup_{uuid.uuid4().hex[:16]}",
                type="AUTO_TOP_UP",
                provider="STRIPE",
                amount=candidate.total_credits,
                credits_granted=candidate.total_credits,
                bonus_credits=candidate.bonus_credits,
                bucket="TOPUP",
                credit_pack_id=pack.id,
                status="PENDING",
                # Everything Stripe receives is stored so a replay sends identical
                # parameters, which a reused idempotency key requires.
                metadata_json={
                    "amountUsd": f"{pack.price_usd:.2f}",
                    "amountCents": usd_to_cents(pack.price_usd),
                    "packCode": pack.code,
                    "bonusPct": candidate.bonus_pct,
                    "stripeCustomerId": candidate.customer_id,
                    "stripePaymentMethodId": candidate.payment_method_id,
                },
            )
        )
        await wallet_repo.session.commit()
        return tx

    async def _charge(self, payments: PaymentService, tx: PaymentTransaction) -> bool:
        """Charge (or replay) the PENDING row and settle it when Stripe's answer is final."""
        meta = tx.metadata_json
        try:
            intent = await self._stripe.create_off_session_payment_intent(
                customer_id=str(meta["stripeCustomerId"]),
                payment_method_id=str(meta["stripePaymentMethodId"]),
                amount_cents=int(meta["amountCents"]),
                currency="usd",
                metadata={
                    "host_id": tx.host_id,
                    "pack_code": str(meta["packCode"]),
                    "transaction_id": tx.transaction_id,
                },
                idempotency_key=tx.transaction_id,
            )
        except ServiceUnavailableException as exc:
            # The card may have been charged: keep PENDING and replay the same key later.
            logger.warning(
                "Auto Top-up charge %s for host %s has an unknown outcome: %s",
                tx.transaction_id,
                tx.host_id,
                exc,
            )
            return False
        except AppException as exc:
            logger.warning("Auto Top-up off-session charge failed for host %s: %s", tx.host_id, exc)
            if await payments.settle_auto_topup_failed(tx.transaction_id, reason=str(exc.message)):
                self._auto_topup_disabled = True
            return False

        if intent.status == "succeeded":
            return await payments.settle_auto_topup_succeeded(
                tx.transaction_id, payment_intent_id=intent.id
            )
        if intent.status == "processing":
            await self._note_processing_intent(payments.wallet_repo, tx.transaction_id, intent.id)
            return False
        if await payments.settle_auto_topup_failed(
            tx.transaction_id, reason=f"PaymentIntent status {intent.status}"
        ):
            self._auto_topup_disabled = True
        return False

    @staticmethod
    async def _note_processing_intent(
        wallet_repo: WalletRepository, transaction_id: str, payment_intent_id: str
    ) -> None:
        """Remember the intent id; a webhook may have settled the row meanwhile, so re-lock it.

        Stripe replays the stored `processing` answer for this key, so the row stays PENDING
        (blocking new Auto Top-ups for up to 23h) until a payment_intent.* webhook settles it.
        """
        tx = await wallet_repo.get_transaction_by_provider_id(transaction_id, for_update=True)
        if tx is None or tx.status != "PENDING":
            return
        tx.metadata_json = {**tx.metadata_json, "stripePaymentIntentId": payment_intent_id}
        await wallet_repo.session.commit()
