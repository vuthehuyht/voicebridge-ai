"""System Admin Live Operations, AI Kill-switch, Banner, Workers & Audit Logs Router (ADM-06)."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response

from app.api.client_ip import extract_client_ip
from app.api.deps import get_admin_operations_service, require_admin
from app.models.user import User
from app.schemas.requests.admin_operations import (
    AdminForceEndRoomRequest,
    AdminUpdateKillswitchRequest,
    AdminUpdateSystemBannerRequest,
)
from app.schemas.responses.admin_operations import (
    AdminAuditLogListResponse,
    AdminForceEndRoomResponse,
    AdminKillswitchStateResponse,
    AdminLiveRoomListResponse,
    AdminWorkerHealthResponse,
    SystemBannerResponse,
)
from app.services.admin_operations_service import AdminOperationsService

router = APIRouter(tags=["admin"])


@router.get("/rooms/live", response_model=AdminLiveRoomListResponse)
async def list_live_rooms(
    service: Annotated[AdminOperationsService, Depends(get_admin_operations_service)],
    q: Annotated[str | None, Query()] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(alias="pageSize", ge=1, le=100)] = 20,
) -> AdminLiveRoomListResponse:
    """List currently ACTIVE rooms enriched with live Redis listener & TTS counts."""
    return await service.list_live_rooms(q=q, page=page, page_size=page_size)


@router.post("/rooms/{room_id}/force-end", response_model=AdminForceEndRoomResponse)
async def force_end_room(
    room_id: str,
    payload: AdminForceEndRoomRequest,
    request: Request,
    admin: Annotated[User, Depends(require_admin)],
    service: Annotated[AdminOperationsService, Depends(get_admin_operations_service)],
) -> AdminForceEndRoomResponse:
    """Emergency-close a live room, flush final usage, and record an audit entry."""
    return await service.force_end_room(
        admin=admin,
        room_id=room_id,
        payload=payload,
        ip_address=extract_client_ip(request),
    )


@router.get("/ai-providers/killswitch", response_model=AdminKillswitchStateResponse)
async def get_ai_killswitch(
    service: Annotated[AdminOperationsService, Depends(get_admin_operations_service)],
) -> AdminKillswitchStateResponse:
    """Inspect current Redis AI provider kill-switch and 5xx error counts."""
    return await service.get_killswitch()


@router.put("/ai-providers/killswitch", response_model=AdminKillswitchStateResponse)
async def update_ai_killswitch(
    payload: AdminUpdateKillswitchRequest,
    request: Request,
    admin: Annotated[User, Depends(require_admin)],
    service: Annotated[AdminOperationsService, Depends(get_admin_operations_service)],
) -> AdminKillswitchStateResponse:
    """Toggle Text-only fallback globally or per AI provider / language."""
    return await service.update_killswitch(
        admin=admin,
        payload=payload,
        ip_address=extract_client_ip(request),
    )


@router.get("/system/banner", response_model=SystemBannerResponse)
async def get_system_banner(
    service: Annotated[AdminOperationsService, Depends(get_admin_operations_service)],
) -> SystemBannerResponse:
    """Read current System Banner configuration."""
    return await service.get_system_banner()


@router.put("/system/banner", response_model=SystemBannerResponse)
async def update_system_banner(
    payload: AdminUpdateSystemBannerRequest,
    request: Request,
    admin: Annotated[User, Depends(require_admin)],
    service: Annotated[AdminOperationsService, Depends(get_admin_operations_service)],
) -> SystemBannerResponse:
    """Update platform maintenance/incident banner in Redis."""
    return await service.update_system_banner(
        admin=admin,
        payload=payload,
        ip_address=extract_client_ip(request),
    )


@router.get("/system/workers", response_model=AdminWorkerHealthResponse)
async def get_worker_health(
    service: Annotated[AdminOperationsService, Depends(get_admin_operations_service)],
) -> AdminWorkerHealthResponse:
    """Return failed transcript export count and pending Redis billing journal count."""
    return await service.get_worker_health()


@router.get("/audit-logs", response_model=AdminAuditLogListResponse)
async def list_audit_logs(
    service: Annotated[AdminOperationsService, Depends(get_admin_operations_service)],
    admin_id: Annotated[str | None, Query(alias="adminId")] = None,
    action: Annotated[str | None, Query()] = None,
    target_type: Annotated[str | None, Query(alias="targetType")] = None,
    q: Annotated[str | None, Query()] = None,
    date_from: Annotated[datetime | None, Query(alias="dateFrom")] = None,
    date_to: Annotated[datetime | None, Query(alias="dateTo")] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(alias="pageSize", ge=1, le=100)] = 20,
) -> AdminAuditLogListResponse:
    """List immutable admin audit logs with filters and pagination."""
    return await service.list_audit_logs(
        admin_id=admin_id,
        action=action,
        target_type=target_type,
        q=q,
        date_from=date_from,
        date_to=date_to,
        page=page,
        page_size=page_size,
    )


@router.get("/audit-logs/export")
async def export_audit_logs_csv(
    service: Annotated[AdminOperationsService, Depends(get_admin_operations_service)],
    admin_id: Annotated[str | None, Query(alias="adminId")] = None,
    action: Annotated[str | None, Query()] = None,
    target_type: Annotated[str | None, Query(alias="targetType")] = None,
    q: Annotated[str | None, Query()] = None,
    date_from: Annotated[datetime | None, Query(alias="dateFrom")] = None,
    date_to: Annotated[datetime | None, Query(alias="dateTo")] = None,
) -> Response:
    """Export filtered immutable audit logs as UTF-8 BOM CSV."""
    csv_body = await service.export_audit_logs_csv(
        admin_id=admin_id,
        action=action,
        target_type=target_type,
        q=q,
        date_from=date_from,
        date_to=date_to,
    )
    return Response(
        content=csv_body,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="voicebridge-admin-audit-logs.csv"'
        },
    )
