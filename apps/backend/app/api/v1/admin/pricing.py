"""Admin Plans, Credit Packs & Dynamic Pricing Config routes (ADM-03 / FR-606)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from app.api.client_ip import extract_client_ip
from app.api.deps import get_admin_pricing_service, require_admin
from app.models.user import User
from app.schemas.requests.admin_pricing import (
    AdminUpdateCreditPackRequest,
    AdminUpdatePlanRequest,
    AdminUpdatePricingConfigRequest,
)
from app.schemas.responses.admin_pricing import (
    AdminCreditPackItem,
    AdminCreditPackListResponse,
    AdminPlanItem,
    AdminPlanListResponse,
    AdminPricingResponse,
)
from app.services.admin_pricing_service import AdminPricingService

router = APIRouter()


@router.get(
    "/plans",
    response_model=AdminPlanListResponse,
    summary="List All Subscription Plans for Admin (ADM-03 / FR-606)",
)
async def list_admin_plans(
    service: Annotated[AdminPricingService, Depends(get_admin_pricing_service)],
) -> AdminPlanListResponse:
    """Return all fixed plans including inactive plans."""
    return await service.list_plans()


@router.put(
    "/plans/{code}",
    response_model=AdminPlanItem,
    summary="Update Fixed Plan Pricing & Entitlements (ADM-03 / FR-606)",
)
async def update_admin_plan(
    code: str,
    payload: AdminUpdatePlanRequest,
    request: Request,
    admin: Annotated[User, Depends(require_admin)],
    service: Annotated[AdminPricingService, Depends(get_admin_pricing_service)],
) -> AdminPlanItem:
    """Update a plan and invalidate host entitlement caches in Redis."""
    return await service.update_plan(
        admin=admin,
        code=code,
        payload=payload,
        ip_address=extract_client_ip(request),
    )


@router.get(
    "/credit-packs",
    response_model=AdminCreditPackListResponse,
    summary="List All Top-Up Credit Packs for Admin (ADM-03 / FR-606)",
)
async def list_admin_credit_packs(
    service: Annotated[AdminPricingService, Depends(get_admin_pricing_service)],
) -> AdminCreditPackListResponse:
    """Return all fixed credit packs including inactive packs."""
    return await service.list_credit_packs()


@router.put(
    "/credit-packs/{code}",
    response_model=AdminCreditPackItem,
    summary="Update Fixed Credit Pack (ADM-03 / FR-606)",
)
async def update_admin_credit_pack(
    code: str,
    payload: AdminUpdateCreditPackRequest,
    request: Request,
    admin: Annotated[User, Depends(require_admin)],
    service: Annotated[AdminPricingService, Depends(get_admin_pricing_service)],
) -> AdminCreditPackItem:
    """Update a top-up credit pack with audit trail."""
    return await service.update_credit_pack(
        admin=admin,
        code=code,
        payload=payload,
        ip_address=extract_client_ip(request),
    )


@router.get(
    "/pricing",
    response_model=AdminPricingResponse,
    summary="Get Active Dynamic Pricing Config & Version History (ADM-03 / FR-606)",
)
async def get_admin_pricing(
    service: Annotated[AdminPricingService, Depends(get_admin_pricing_service)],
    history_limit: Annotated[int, Query(alias="historyLimit", ge=1, le=100)] = 20,
) -> AdminPricingResponse:
    """Return active dynamic credit pricing, COGS rates, VND rate, and version history."""
    return await service.get_pricing(history_limit=history_limit)


@router.put(
    "/pricing",
    response_model=AdminPricingResponse,
    summary="Publish New Versioned Dynamic Pricing Config (ADM-03 / FR-606)",
)
async def update_admin_pricing(
    payload: AdminUpdatePricingConfigRequest,
    request: Request,
    admin: Annotated[User, Depends(require_admin)],
    service: Annotated[AdminPricingService, Depends(get_admin_pricing_service)],
) -> AdminPricingResponse:
    """Deactivate current pricing version, insert v+1, record audit log, and sync Redis."""
    return await service.update_pricing(
        admin=admin,
        payload=payload,
        ip_address=extract_client_ip(request),
    )
