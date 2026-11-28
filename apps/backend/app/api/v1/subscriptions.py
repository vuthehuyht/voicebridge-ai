"""Host Subscription Management REST API Endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends, status

from app.api.deps import get_current_user, get_payment_service, get_plan_service
from app.models.user import User
from app.schemas.requests.wallet import SubscriptionCheckoutRequest
from app.schemas.responses.plan import SubscriptionResponse
from app.schemas.responses.wallet import CheckoutSessionResponse
from app.services.payment_service import PaymentService
from app.services.plan_service import PlanService

router = APIRouter(prefix="/subscriptions", tags=["subscriptions"])


@router.get(
    "/me",
    response_model=SubscriptionResponse,
    status_code=status.HTTP_200_OK,
    summary="Get the authenticated host's current subscription and entitlements",
)
async def get_my_subscription(
    current_user: Annotated[User, Depends(get_current_user)],
    plan_service: Annotated[PlanService, Depends(get_plan_service)],
) -> SubscriptionResponse:
    """Return active plan, billing period dates, cancel flag, and full entitlements."""
    return await plan_service.get_my_subscription(current_user.id)


@router.post(
    "/checkout",
    response_model=CheckoutSessionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a Stripe Checkout Session for upgrading/subscribing to a fixed plan",
)
async def create_subscription_checkout(
    payload: SubscriptionCheckoutRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    payment_service: Annotated[PaymentService, Depends(get_payment_service)],
) -> CheckoutSessionResponse:
    """Create a recurring Stripe Checkout Session for PRO, BUSINESS, or ENTERPRISE."""
    return await payment_service.create_subscription_checkout(current_user, payload)


@router.post(
    "/cancel",
    response_model=SubscriptionResponse,
    status_code=status.HTTP_200_OK,
    summary="Cancel subscription renewal at end of current billing period",
)
async def cancel_my_subscription(
    current_user: Annotated[User, Depends(get_current_user)],
    plan_service: Annotated[PlanService, Depends(get_plan_service)],
) -> SubscriptionResponse:
    """Set cancel_at_period_end=True and schedule downgrade to FREE when the cycle ends."""
    return await plan_service.cancel_subscription(current_user.id)
