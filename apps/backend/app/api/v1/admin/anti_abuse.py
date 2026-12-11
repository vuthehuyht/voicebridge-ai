"""Admin Anti-Abuse endpoints (Disposable Domains, IP Rate Limits & Deleted Cooldowns)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, status

from app.api.client_ip import extract_client_ip
from app.api.deps import get_admin_anti_abuse_service, require_admin
from app.models.user import User
from app.schemas.requests.admin_hosts import AdminAntiAbuseDomainsRequest
from app.schemas.responses.admin_hosts import (
    AdminAntiAbuseDomainsResponse,
    AdminDeletedCooldownListResponse,
    AdminRateLimitListResponse,
)
from app.services.admin_anti_abuse_service import AdminAntiAbuseService

router = APIRouter(prefix="/anti-abuse")


@router.get(
    "/domains",
    response_model=AdminAntiAbuseDomainsResponse,
    summary="Get Disposable Email Domain Blocklists (ADM-02 / FR-605)",
)
async def get_admin_anti_abuse_domains(
    service: Annotated[AdminAntiAbuseService, Depends(get_admin_anti_abuse_service)],
) -> AdminAntiAbuseDomainsResponse:
    """Return built-in immutable and Redis-managed custom disposable email domains."""
    return await service.get_domains()


@router.put(
    "/domains",
    response_model=AdminAntiAbuseDomainsResponse,
    summary="Update Custom Disposable Email Domains (ADM-02 / FR-605)",
)
async def update_admin_anti_abuse_domains(
    payload: AdminAntiAbuseDomainsRequest,
    request: Request,
    admin: Annotated[User, Depends(require_admin)],
    service: Annotated[AdminAntiAbuseService, Depends(get_admin_anti_abuse_service)],
) -> AdminAntiAbuseDomainsResponse:
    """Add or remove custom disposable email domains in Redis with audit trail."""
    return await service.update_domains(
        admin=admin,
        payload=payload,
        ip_address=extract_client_ip(request),
    )


@router.get(
    "/rate-limits",
    response_model=AdminRateLimitListResponse,
    summary="List Active FREE Registration IP Rate Limits (ADM-02 / FR-605)",
)
async def list_admin_rate_limits(
    service: Annotated[AdminAntiAbuseService, Depends(get_admin_anti_abuse_service)],
) -> AdminRateLimitListResponse:
    """Return active registration IP rate-limit buckets stored in Redis."""
    return await service.list_rate_limited_ips()


@router.delete(
    "/rate-limits/{target_ip:path}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Clear FREE Registration IP Rate Limit (ADM-02 / FR-605)",
)
async def clear_admin_rate_limit(
    target_ip: str,
    request: Request,
    admin: Annotated[User, Depends(require_admin)],
    service: Annotated[AdminAntiAbuseService, Depends(get_admin_anti_abuse_service)],
    reason: Annotated[str, Query(min_length=3, max_length=1000)],
) -> None:
    """Unblock a rate-limited registration IP with mandatory audit reason."""
    await service.clear_rate_limited_ip(
        admin=admin,
        target_ip=target_ip,
        reason=reason,
        ip_address=extract_client_ip(request),
    )


@router.get(
    "/deleted-cooldowns",
    response_model=AdminDeletedCooldownListResponse,
    summary="List Deleted Account Re-Registration Cooldowns (ADM-02 / FR-605)",
)
async def list_admin_deleted_cooldowns(
    service: Annotated[AdminAntiAbuseService, Depends(get_admin_anti_abuse_service)],
    email: Annotated[str | None, Query()] = None,
    active_only: Annotated[bool, Query(alias="activeOnly")] = True,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(alias="pageSize", ge=1, le=100)] = 20,
) -> AdminDeletedCooldownListResponse:
    """List deleted account cooldowns, optionally filtered by exact email hash."""
    return await service.list_deleted_cooldowns(
        email=email,
        active_only=active_only,
        page=page,
        page_size=page_size,
    )


@router.delete(
    "/deleted-cooldowns/{record_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Clear Deleted Account Re-Registration Cooldown Early (ADM-02 / FR-605)",
)
async def clear_admin_deleted_cooldown(
    record_id: str,
    request: Request,
    admin: Annotated[User, Depends(require_admin)],
    service: Annotated[AdminAntiAbuseService, Depends(get_admin_anti_abuse_service)],
    reason: Annotated[str, Query(min_length=3, max_length=1000)],
) -> None:
    """Expire a deleted-account cooldown early while preserving welcome-bonus anti-abuse."""
    await service.clear_deleted_cooldown(
        admin=admin,
        record_id=record_id,
        reason=reason,
        ip_address=extract_client_ip(request),
    )
