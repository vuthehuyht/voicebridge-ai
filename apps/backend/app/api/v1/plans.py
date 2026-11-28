"""Public Plans Catalog and Host Credit Packs REST API Endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends, status

from app.api.deps import get_current_user, get_plan_service
from app.models.user import User
from app.schemas.responses.plan import CreditPackListResponse, PlanListResponse
from app.services.plan_service import PlanService

router = APIRouter(tags=["plans"])


@router.get(
    "/plans",
    response_model=PlanListResponse,
    status_code=status.HTTP_200_OK,
    summary="List all active subscription plans and their entitlements",
)
async def list_plans(
    plan_service: Annotated[PlanService, Depends(get_plan_service)],
) -> PlanListResponse:
    """Public endpoint returning the 4 fixed subscription plans and feature matrix."""
    return await plan_service.list_plans()


@router.get(
    "/credit-packs",
    response_model=CreditPackListResponse,
    status_code=status.HTTP_200_OK,
    summary="List fixed top-up credit packs with host tier bonus credits",
)
async def list_credit_packs(
    current_user: Annotated[User, Depends(get_current_user)],
    plan_service: Annotated[PlanService, Depends(get_plan_service)],
) -> CreditPackListResponse:
    """Return PACK_S/M/L with bonus credits pre-computed for the host's current plan."""
    return await plan_service.list_credit_packs(current_user.id)
