"""System Admin Portal REST API Router (`/api/v1/admin/*`)."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.deps import get_admin_stats_service, require_admin
from app.schemas.responses.admin import AdminOverviewResponse
from app.services.admin_stats_service import AdminPeriod, AdminStatsService

router = APIRouter(
    prefix="/admin",
    tags=["admin"],
    dependencies=[Depends(require_admin)],
)


@router.get(
    "/stats/overview",
    response_model=AdminOverviewResponse,
    summary="Executive Business & Operations Overview (ADM-01 / FR-604)",
)
async def get_admin_stats_overview(
    stats_service: Annotated[AdminStatsService, Depends(get_admin_stats_service)],
    period: Annotated[AdminPeriod, Query()] = "month",
    start_date: Annotated[datetime | None, Query(alias="startDate")] = None,
    end_date: Annotated[datetime | None, Query(alias="endDate")] = None,
) -> AdminOverviewResponse:
    """Return platform revenue, credit breakage, AI COGS, gross margin %, and live ops KPIs."""
    return await stats_service.get_overview(
        period=period,
        start_date=start_date,
        end_date=end_date,
    )
