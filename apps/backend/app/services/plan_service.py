"""Plans, Credit Packs, and Subscription Lifecycle Business Service."""

from decimal import ROUND_HALF_UP, Decimal

from app.core.exceptions import BadRequestException, NotFoundException
from app.integrations.stripe import StripeClientProtocol, get_stripe_client
from app.models.plan import Plan, Subscription
from app.repositories.plan_repository import PlanRepository
from app.schemas.entitlements import PlanEntitlements
from app.schemas.responses.plan import (
    CreditPackListResponse,
    CreditPackResponse,
    PlanListResponse,
    PlanResponse,
    SubscriptionResponse,
)

HUNDRED = Decimal("100")
TWO_DP = Decimal("0.01")


class PlanService:
    """Service serving public plan catalog, host credit packs (+bonus), and subscriptions."""

    def __init__(
        self,
        plan_repo: PlanRepository,
        stripe_client: StripeClientProtocol | None = None,
    ) -> None:
        self.plan_repo = plan_repo
        self._stripe_override = stripe_client

    async def list_plans(self) -> PlanListResponse:
        """Return all active subscription plans with parsed entitlements."""
        plans = await self.plan_repo.list_active_plans()
        return PlanListResponse(
            plans=[
                PlanResponse(
                    code=p.code,
                    name=p.name,
                    price_usd=p.price_usd,
                    monthly_credits=p.monthly_credits,
                    topup_bonus_pct=p.topup_bonus_pct,
                    entitlements=PlanEntitlements.model_validate(p.entitlements),
                    sort_order=p.sort_order,
                )
                for p in plans
            ]
        )

    async def _resolve_host_plan(self, host_id: str) -> tuple[Subscription | None, Plan]:
        subscription = await self.plan_repo.get_subscription_by_host_id(
            host_id, include_plan=True
        )
        if (
            subscription is not None
            and subscription.plan is not None
            and subscription.status in ("ACTIVE", "PAST_DUE")
        ):
            return subscription, subscription.plan

        free_plan = await self.plan_repo.get_plan_by_code("FREE")
        if free_plan is None:
            raise NotFoundException("Default FREE plan is not configured")
        # Return None for subscription when falling back from CANCELLED so FREE payload stays clean.
        return None, free_plan

    async def list_credit_packs(self, host_id: str) -> CreditPackListResponse:
        """Return fixed credit packs with bonus credits calculated for the host's current plan."""
        _, plan = await self._resolve_host_plan(host_id)
        packs = await self.plan_repo.list_active_credit_packs()
        bonus_pct = plan.topup_bonus_pct

        items: list[CreditPackResponse] = []
        for pack in packs:
            bonus_credits = (
                (pack.base_credits * Decimal(bonus_pct)) / HUNDRED
            ).quantize(TWO_DP, rounding=ROUND_HALF_UP)
            total_credits = (pack.base_credits + bonus_credits).quantize(TWO_DP)
            items.append(
                CreditPackResponse(
                    code=pack.code,
                    name=pack.name,
                    price_usd=pack.price_usd,
                    base_credits=pack.base_credits,
                    bonus_pct=bonus_pct,
                    bonus_credits=bonus_credits,
                    total_credits=total_credits,
                    sort_order=pack.sort_order,
                )
            )

        return CreditPackListResponse(
            plan_code=plan.code,
            topup_bonus_pct=bonus_pct,
            packs=items,
        )

    @staticmethod
    def _build_subscription_response(
        subscription: Subscription | None,
        plan: Plan,
    ) -> SubscriptionResponse:
        scheduled_code: str | None = None
        if subscription is not None and subscription.scheduled_plan is not None:
            scheduled_code = subscription.scheduled_plan.code

        return SubscriptionResponse(
            plan_code=plan.code,
            plan_name=plan.name,
            status=subscription.status if subscription is not None else "ACTIVE",
            payment_provider=(
                subscription.payment_provider if subscription is not None else "SYSTEM"
            ),
            current_period_start=(
                subscription.current_period_start if subscription is not None else None
            ),
            current_period_end=(
                subscription.current_period_end if subscription is not None else None
            ),
            past_due_since=subscription.past_due_since if subscription is not None else None,
            cancel_at_period_end=(
                subscription.cancel_at_period_end if subscription is not None else False
            ),
            scheduled_plan_code=scheduled_code,
            entitlements=PlanEntitlements.model_validate(plan.entitlements),
        )

    async def get_my_subscription(self, host_id: str) -> SubscriptionResponse:
        """Return the authenticated host's current subscription and entitlements."""
        subscription, plan = await self._resolve_host_plan(host_id)
        return self._build_subscription_response(subscription, plan)

    async def cancel_subscription(self, host_id: str) -> SubscriptionResponse:
        """Schedule cancellation at end of current billing period (retains plan until expiry)."""
        # Read without FOR UPDATE before calling Stripe so DB row locks are never held across HTTP.
        snapshot = await self.plan_repo.get_subscription_by_host_id(host_id, include_plan=True)
        if snapshot is None or snapshot.plan is None or snapshot.plan.code == "FREE":
            raise BadRequestException("Cannot cancel the FREE plan")
        if snapshot.status not in ("ACTIVE", "PAST_DUE"):
            raise BadRequestException("Subscription is already cancelled")

        free_plan = await self.plan_repo.get_plan_by_code("FREE")
        if free_plan is None:
            raise NotFoundException("Default FREE plan is not configured")

        if (
            (not snapshot.cancel_at_period_end or snapshot.scheduled_plan_id != free_plan.id)
            and snapshot.payment_provider == "STRIPE"
            and snapshot.external_subscription_id
        ):
            # Propagate idempotent cancel_at_period_end=true to Stripe before locking DB row.
            stripe = self._stripe_override or get_stripe_client()
            await stripe.set_subscription_cancel_at_period_end(
                snapshot.external_subscription_id,
                cancel_at_period_end=True,
            )

        subscription = await self.plan_repo.get_subscription_by_host_id(
            host_id, include_plan=True, for_update=True
        )
        if subscription is None or subscription.plan is None or subscription.plan.code == "FREE":
            raise BadRequestException("Cannot cancel the FREE plan")
        if subscription.status not in ("ACTIVE", "PAST_DUE"):
            raise BadRequestException("Subscription is already cancelled")

        if not subscription.cancel_at_period_end or subscription.scheduled_plan_id != free_plan.id:
            subscription.cancel_at_period_end = True
            subscription.scheduled_plan_id = free_plan.id
            subscription.scheduled_plan = free_plan
            await self.plan_repo.session.flush()
            await self.plan_repo.session.commit()

        return self._build_subscription_response(subscription, subscription.plan)
