"""Host Subscription Management REST API Endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends, status

from app.api.deps import (
    get_current_user,
    get_payment_service,
    get_plan_service,
    get_vietqr_payment_service,
)
from app.core.exceptions import PromoCodeNotApplicableException
from app.models.user import User
from app.schemas.requests.wallet import SubscriptionCheckoutRequest, SubscriptionDowngradeRequest
from app.schemas.responses.plan import SubscriptionResponse
from app.schemas.responses.wallet import CheckoutSessionResponse
from app.services.payment_service import PaymentService
from app.services.plan_service import PlanService
from app.services.vietqr_payment_service import VietQRPaymentService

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
    summary="Create a Stripe or VietQR Checkout Session for upgrading/subscribing to a fixed plan",
)
async def create_subscription_checkout(
    payload: SubscriptionCheckoutRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    payment_service: Annotated[PaymentService, Depends(get_payment_service)],
    vietqr_service: Annotated[VietQRPaymentService, Depends(get_vietqr_payment_service)],
) -> CheckoutSessionResponse:
    """Create a Stripe Checkout Session or dynamic VietQR code for PRO/BUSINESS/ENTERPRISE."""
    if payload.provider == "VIETQR":
        if payload.promo_code:
            raise PromoCodeNotApplicableException(
                "Stripe discount promo codes only apply to Stripe checkout"
            )
        return await vietqr_service.create_subscription_checkout(current_user, payload)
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


@router.post(
    "/downgrade",
    response_model=SubscriptionResponse,
    status_code=status.HTTP_200_OK,
    summary="Schedule a lower paid plan to start at the end of the current billing period",
)
async def schedule_subscription_downgrade(
    payload: SubscriptionDowngradeRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    plan_service: Annotated[PlanService, Depends(get_plan_service)],
) -> SubscriptionResponse:
    """Keep the current plan until period end; the next renewal bills and grants the new plan."""
    return await plan_service.schedule_downgrade(current_user.id, payload.plan_code)


@router.delete(
    "/downgrade",
    response_model=SubscriptionResponse,
    status_code=status.HTTP_200_OK,
    summary="Withdraw a scheduled downgrade and keep the current plan",
)
async def cancel_subscription_downgrade(
    current_user: Annotated[User, Depends(get_current_user)],
    plan_service: Annotated[PlanService, Depends(get_plan_service)],
) -> SubscriptionResponse:
    """Swap the Stripe price back to the current plan and clear the scheduled plan."""
    return await plan_service.cancel_scheduled_downgrade(current_user.id)
