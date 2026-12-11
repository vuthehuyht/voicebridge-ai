"""Admin Host 360°, Wallet Adjustment, B2B Subscription & Room Rescue routes (ADM-02)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from app.api.client_ip import extract_client_ip
from app.api.deps import get_admin_host_service, require_admin
from app.models.user import User
from app.schemas.requests.admin_hosts import (
    AdminHostStatusRequest,
    AdminHostSubscriptionRequest,
    AdminReasonRequest,
    AdminWalletAdjustRequest,
)
from app.schemas.responses.admin_hosts import (
    AdminHostDetailResponse,
    AdminHostListResponse,
    AdminHostStatusResponse,
    AdminHostSubscriptionResponse,
    AdminRetryExportResponse,
    AdminRevokeShareLinkResponse,
    AdminWalletAdjustResponse,
)
from app.services.admin_host_service import AdminHostService

router = APIRouter()


@router.get(
    "/hosts",
    response_model=AdminHostListResponse,
    summary="List Host Accounts with Filters (ADM-02 / FR-605)",
)
async def list_admin_hosts(
    host_service: Annotated[AdminHostService, Depends(get_admin_host_service)],
    search: Annotated[str | None, Query()] = None,
    plan_code: Annotated[str | None, Query(alias="planCode")] = None,
    status: Annotated[str | None, Query()] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(alias="pageSize", ge=1, le=100)] = 20,
) -> AdminHostListResponse:
    """Return paginated host accounts filtered by search, planCode, and status."""
    return await host_service.list_hosts(
        search=search,
        plan_code=plan_code,
        status=status,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/hosts/{host_id}",
    response_model=AdminHostDetailResponse,
    summary="Host 360° Profile, Wallet, Subscription, Transactions & Rooms (ADM-02 / FR-605)",
)
async def get_admin_host_detail(
    host_id: str,
    host_service: Annotated[AdminHostService, Depends(get_admin_host_service)],
) -> AdminHostDetailResponse:
    """Return complete 360° profile for one host account."""
    return await host_service.get_host_360(host_id)


@router.post(
    "/hosts/{host_id}/status",
    response_model=AdminHostStatusResponse,
    summary="Suspend or Re-activate Host Account (ADM-02 / FR-605)",
)
async def update_admin_host_status(
    host_id: str,
    payload: AdminHostStatusRequest,
    request: Request,
    admin: Annotated[User, Depends(require_admin)],
    host_service: Annotated[AdminHostService, Depends(get_admin_host_service)],
) -> AdminHostStatusResponse:
    """Update host status; SUSPEND revokes sessions and safely ends active rooms."""
    return await host_service.update_host_status(
        admin=admin,
        host_id=host_id,
        payload=payload,
        ip_address=extract_client_ip(request),
    )


@router.post(
    "/hosts/{host_id}/subscription",
    response_model=AdminHostSubscriptionResponse,
    summary="Assign or Extend Manual B2B Plan (ADM-02 / FR-605)",
)
async def assign_admin_host_subscription(
    host_id: str,
    payload: AdminHostSubscriptionRequest,
    request: Request,
    admin: Annotated[User, Depends(require_admin)],
    host_service: Annotated[AdminHostService, Depends(get_admin_host_service)],
) -> AdminHostSubscriptionResponse:
    """Assign a B2B plan manually and invalidate entitlement cache."""
    return await host_service.assign_subscription(
        admin=admin,
        host_id=host_id,
        payload=payload,
        ip_address=extract_client_ip(request),
    )


@router.post(
    "/wallets/{host_id}/adjust",
    response_model=AdminWalletAdjustResponse,
    summary="Manually Credit or Debit One Wallet Bucket (ADM-02 / FR-605)",
)
async def adjust_admin_host_wallet(
    host_id: str,
    payload: AdminWalletAdjustRequest,
    request: Request,
    admin: Annotated[User, Depends(require_admin)],
    host_service: Annotated[AdminHostService, Depends(get_admin_host_service)],
) -> AdminWalletAdjustResponse:
    """Credit or debit PROMO, PLAN, or TOPUP bucket with audit log & Redis sync."""
    return await host_service.adjust_wallet(
        admin=admin,
        host_id=host_id,
        payload=payload,
        ip_address=extract_client_ip(request),
    )


@router.post(
    "/rooms/{room_id}/retry-export",
    response_model=AdminRetryExportResponse,
    summary="Retry Failed S3 Transcript Export (ADM-02 / FR-605)",
)
async def retry_admin_room_export(
    room_id: str,
    payload: AdminReasonRequest,
    request: Request,
    admin: Annotated[User, Depends(require_admin)],
    host_service: Annotated[AdminHostService, Depends(get_admin_host_service)],
) -> AdminRetryExportResponse:
    """Re-queue a FAILED room transcript export back to PENDING."""
    return await host_service.retry_room_export(
        admin=admin,
        room_id=room_id,
        reason=payload.reason,
        ip_address=extract_client_ip(request),
    )


@router.delete(
    "/share-links/{link_id}",
    response_model=AdminRevokeShareLinkResponse,
    summary="Emergency Revoke Transcript Share Link (ADM-02 / FR-605)",
)
async def revoke_admin_share_link(
    link_id: str,
    request: Request,
    admin: Annotated[User, Depends(require_admin)],
    host_service: Annotated[AdminHostService, Depends(get_admin_host_service)],
    reason: Annotated[str, Query(min_length=3, max_length=1000)],
) -> AdminRevokeShareLinkResponse:
    """Revoke an active transcript share link immediately with audit trail."""
    return await host_service.revoke_share_link(
        admin=admin,
        link_id=link_id,
        reason=reason,
        ip_address=extract_client_ip(request),
    )
