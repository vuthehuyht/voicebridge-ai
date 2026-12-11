"""System Admin Promo Codes CRUD & Campaign Analytics Router (ADM-05 / FR-608)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, status

from app.api.client_ip import extract_client_ip
from app.api.deps import get_admin_promo_service, require_admin
from app.models.user import User
from app.schemas.requests.admin_promos import AdminCreatePromoRequest, AdminUpdatePromoRequest
from app.schemas.responses.admin_promos import AdminPromoItem, AdminPromoListResponse
from app.services.admin_promo_service import AdminPromoService

router = APIRouter(tags=["admin"])


@router.get("/promos", response_model=AdminPromoListResponse)
async def list_admin_promos(
    service: Annotated[AdminPromoService, Depends(get_admin_promo_service)],
    q: Annotated[str | None, Query()] = None,
    is_active: Annotated[bool | None, Query(alias="isActive")] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(alias="pageSize", ge=1, le=100)] = 20,
) -> AdminPromoListResponse:
    """List promo codes with campaign redemption and credit utilization analytics."""
    return await service.list_promos(
        q=q,
        is_active=is_active,
        page=page,
        page_size=page_size,
    )


@router.post("/promos", response_model=AdminPromoItem, status_code=status.HTTP_201_CREATED)
async def create_admin_promo(
    payload: AdminCreatePromoRequest,
    request: Request,
    admin: Annotated[User, Depends(require_admin)],
    service: Annotated[AdminPromoService, Depends(get_admin_promo_service)],
) -> AdminPromoItem:
    """Create a new promotional credit code."""
    return await service.create_promo(
        admin=admin,
        payload=payload,
        ip_address=extract_client_ip(request),
    )


@router.patch("/promos/{promo_id}", response_model=AdminPromoItem)
async def update_admin_promo(
    promo_id: str,
    payload: AdminUpdatePromoRequest,
    request: Request,
    admin: Annotated[User, Depends(require_admin)],
    service: Annotated[AdminPromoService, Depends(get_admin_promo_service)],
) -> AdminPromoItem:
    """Update promo code settings or toggle active status immediately."""
    return await service.update_promo(
        admin=admin,
        promo_id=promo_id,
        payload=payload,
        ip_address=extract_client_ip(request),
    )
