"""Health and Liveness Check REST API Endpoint."""

import asyncio
import contextlib
import inspect
import logging
import time
from typing import Any

from fastapi import APIRouter, Request, Response, status
from sqlalchemy import text

from app.api.deps import get_redis
from app.core.config import get_settings
from app.core.db import get_db
from app.core.lifecycle import get_drain_coordinator
from app.schemas.responses.admin_operations import SystemBannerResponse
from app.schemas.responses.health import HealthResponse
from app.services.admin_operations_service import read_public_system_banner

router = APIRouter(tags=["health"])
logger = logging.getLogger(__name__)
_HEALTH_PROBE_TIMEOUT_SECONDS = 2.0


async def _probe_database(request: Request) -> tuple[str, float]:
    provider: Any = request.app.dependency_overrides.get(get_db, get_db)
    start = time.perf_counter()
    try:
        gen = provider()
        if inspect.isasyncgen(gen):
            async with contextlib.aclosing(gen):
                session: Any = await asyncio.wait_for(
                    anext(gen), timeout=_HEALTH_PROBE_TIMEOUT_SECONDS
                )
                await asyncio.wait_for(
                    session.execute(text("SELECT 1")),
                    timeout=_HEALTH_PROBE_TIMEOUT_SECONDS,
                )
        elif inspect.isawaitable(gen):
            session = await asyncio.wait_for(gen, timeout=_HEALTH_PROBE_TIMEOUT_SECONDS)
            await asyncio.wait_for(
                session.execute(text("SELECT 1")),
                timeout=_HEALTH_PROBE_TIMEOUT_SECONDS,
            )
        else:
            raise TypeError(f"Unsupported DB provider return type: {type(gen).__name__}")
        status_str = "ok"
    except Exception as exc:
        logger.warning("Health check database probe failed: %s", exc)
        status_str = "error"
    return status_str, round((time.perf_counter() - start) * 1000, 2)


async def _probe_redis(request: Request) -> tuple[str, float]:
    provider: Any = request.app.dependency_overrides.get(get_redis, get_redis)
    start = time.perf_counter()
    try:
        client = provider() if callable(provider) else provider
        if inspect.isawaitable(client):
            client = await asyncio.wait_for(client, timeout=_HEALTH_PROBE_TIMEOUT_SECONDS)
        if not await asyncio.wait_for(client.ping(), timeout=_HEALTH_PROBE_TIMEOUT_SECONDS):
            status_str = "error"
        else:
            status_str = "ok"
    except Exception as exc:
        logger.warning("Health check Redis probe failed: %s", exc)
        status_str = "error"
    return status_str, round((time.perf_counter() - start) * 1000, 2)


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Application Health & Liveness Check",
)
async def health_check(request: Request, response: Response) -> HealthResponse:
    """Verify database and Redis connectivity and return runtime service health metadata."""
    settings = get_settings()
    if get_drain_coordinator().is_draining:
        # Return 503 immediately while draining so the ALB stops routing new connections.
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return HealthResponse(
            status="draining",
            service=settings.app_name,
            env=settings.env,
            checks={"drain": "draining"},
        )
    (db_status, db_ms), (redis_status, redis_ms) = await asyncio.gather(
        _probe_database(request),
        _probe_redis(request),
    )
    checks = {"database": db_status, "redis": redis_status}
    latencies_ms = {"database": db_ms, "redis": redis_ms}
    healthy = db_status == "ok" and redis_status == "ok"
    if not healthy:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return HealthResponse(
        status="ok" if healthy else "degraded",
        service=settings.app_name,
        env=settings.env,
        checks=checks,
        latencies_ms=latencies_ms,
    )


@router.get(
    "/health/banner",
    response_model=SystemBannerResponse,
    summary="Public Active Maintenance/Incident System Banner",
)
async def get_public_system_banner(request: Request) -> SystemBannerResponse:
    """Return active platform-wide system banner from Redis without requiring auth."""
    provider: Any = request.app.dependency_overrides.get(get_redis, get_redis)
    client = provider() if callable(provider) else provider
    if inspect.isawaitable(client):
        client = await client
    return await read_public_system_banner(client)
