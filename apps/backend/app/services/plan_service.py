"""Plans, Credit Packs, and Subscription Lifecycle Business Service."""


from app.core.exceptions import (
    DefaultPlanNotConfiguredException,
    FreePlanCancellationNotAllowedException,
    PlanDowngradeNotAvailableException,
    PlanNotFoundException,
    PlanStripePriceNotConfiguredException,
    SubscriptionAlreadyCancelledException,
)
from app.integrations.stripe import BaseStripeClient, get_stripe_client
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
from app.services.topup_pricing import compute_topup_bonus


class PlanService:
    """Service serving public plan catalog, host credit packs (+bonus), and subscriptions."""

    def __init__(
        self,
        plan_repo: PlanRepository,
        stripe_client: BaseStripeClient | None = None,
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
            raise DefaultPlanNotConfiguredException()
        # Return None for subscription when falling back from CANCELLED so FREE payload stays clean.
        return None, free_plan

    async def list_credit_packs(self, host_id: str) -> CreditPackListResponse:
        """Return fixed credit packs with bonus credits calculated for the host's current plan."""
        _, plan = await self._resolve_host_plan(host_id)
        packs = await self.plan_repo.list_active_credit_packs()
        bonus_pct = plan.topup_bonus_pct

        items: list[CreditPackResponse] = []
        for pack in packs:
            bonus_credits, total_credits = compute_topup_bonus(pack.base_credits, bonus_pct)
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

    async def schedule_downgrade(self, host_id: str, plan_code: str) -> SubscriptionResponse:
        """Schedule a lower paid plan from the next renewal; the current plan runs to period end.

        Stripe bills the new price from the next invoice (no proration), whose invoice.paid
        activates the scheduled plan. Spec 01 §5.1: downgrades keep the paid benefits until the
        cycle ends.
        """
        target = await self.plan_repo.get_plan_by_code(plan_code)
        if target is None or not target.is_active:
            raise PlanNotFoundException(f"Plan '{plan_code}' not found")
        # Read without FOR UPDATE before calling Stripe so DB row locks are never held across HTTP.
        await self.plan_repo.lock_subscription_changes(host_id)
        snapshot = await self.plan_repo.get_subscription_by_host_id(host_id, include_plan=True)
        checked, _, external_sub_id = self._ensure_downgradable(snapshot, target)
        if not target.stripe_price_id:
            raise PlanStripePriceNotConfiguredException(target.code)
        if checked.scheduled_plan_id != target.id or checked.cancel_at_period_end:
            stripe = self._stripe_override or get_stripe_client()
            await stripe.schedule_subscription_price_change(external_sub_id, target.stripe_price_id)

        subscription, current, _ = self._ensure_downgradable(
            await self.plan_repo.get_subscription_by_host_id(
                host_id, include_plan=True, for_update=True
            ),
            target,
        )
        subscription.scheduled_plan_id = target.id
        subscription.scheduled_plan = target
        subscription.cancel_at_period_end = False
        return await self._commit_subscription(subscription, current)

    async def cancel_scheduled_downgrade(self, host_id: str) -> SubscriptionResponse:
        """Keep the current plan: swap the Stripe price back and drop the scheduled downgrade."""
        await self.plan_repo.lock_subscription_changes(host_id)
        snapshot = await self.plan_repo.get_subscription_by_host_id(host_id, include_plan=True)
        _, current, external_sub_id = self._ensure_downgrade_scheduled(snapshot)
        if not current.stripe_price_id:
            raise PlanStripePriceNotConfiguredException(current.code)
        stripe = self._stripe_override or get_stripe_client()
        await stripe.schedule_subscription_price_change(external_sub_id, current.stripe_price_id)

        subscription, current, _ = self._ensure_downgrade_scheduled(
            await self.plan_repo.get_subscription_by_host_id(
                host_id, include_plan=True, for_update=True
            )
        )
        subscription.scheduled_plan_id = None
        subscription.scheduled_plan = None
        return await self._commit_subscription(subscription, current)

    async def _commit_subscription(
        self, subscription: Subscription, current: Plan
    ) -> SubscriptionResponse:
        await self.plan_repo.session.flush()
        await self.plan_repo.session.commit()
        return self._build_subscription_response(subscription, current)

    @staticmethod
    def _ensure_stripe_paid_subscription(
        subscription: Subscription | None,
    ) -> tuple[Subscription, Plan, str]:
        """Return (subscription, current plan, Stripe id) for an active paid Stripe plan."""
        current = subscription.plan if subscription is not None else None
        if subscription is None or current is None or current.code == "FREE":
            raise PlanDowngradeNotAvailableException("Only a paid plan can be downgraded")
        if subscription.status != "ACTIVE":
            raise PlanDowngradeNotAvailableException(
                "Only an active subscription can schedule a downgrade"
            )
        if subscription.payment_provider != "STRIPE" or not subscription.external_subscription_id:
            raise PlanDowngradeNotAvailableException(
                "Scheduled downgrades are only available for Stripe subscriptions"
            )
        return subscription, current, subscription.external_subscription_id

    @classmethod
    def _ensure_downgradable(
        cls, subscription: Subscription | None, target: Plan
    ) -> tuple[Subscription, Plan, str]:
        """Validate that `target` is a valid scheduled downgrade from the current plan."""
        checked = cls._ensure_stripe_paid_subscription(subscription)
        if target.code == "FREE":
            raise PlanDowngradeNotAvailableException(
                "Use POST /api/v1/subscriptions/cancel to move to the FREE plan"
            )
        if target.sort_order >= checked[1].sort_order:
            raise PlanDowngradeNotAvailableException(
                "planCode must be a paid plan below the current plan"
            )
        return checked

    @classmethod
    def _ensure_downgrade_scheduled(
        cls, subscription: Subscription | None
    ) -> tuple[Subscription, Plan, str]:
        """Validate that a paid-plan downgrade is scheduled and can still be withdrawn."""
        checked = cls._ensure_stripe_paid_subscription(subscription)
        scheduled = checked[0].scheduled_plan
        if checked[0].cancel_at_period_end or scheduled is None or scheduled.code == "FREE":
            raise PlanDowngradeNotAvailableException("No scheduled downgrade to cancel")
        return checked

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
        await self.plan_repo.lock_subscription_changes(host_id)
        snapshot = await self.plan_repo.get_subscription_by_host_id(host_id, include_plan=True)
        if snapshot is None or snapshot.plan is None or snapshot.plan.code == "FREE":
            raise FreePlanCancellationNotAllowedException()
        if snapshot.status not in ("ACTIVE", "PAST_DUE"):
            raise SubscriptionAlreadyCancelledException()

        free_plan = await self.plan_repo.get_plan_by_code("FREE")
        if free_plan is None:
            raise DefaultPlanNotConfiguredException()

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
            raise FreePlanCancellationNotAllowedException()
        if subscription.status not in ("ACTIVE", "PAST_DUE"):
            raise SubscriptionAlreadyCancelledException()

        if not subscription.cancel_at_period_end or subscription.scheduled_plan_id != free_plan.id:
            subscription.cancel_at_period_end = True
            subscription.scheduled_plan_id = free_plan.id
            subscription.scheduled_plan = free_plan
            await self.plan_repo.session.flush()
            await self.plan_repo.session.commit()

        return self._build_subscription_response(subscription, subscription.plan)
