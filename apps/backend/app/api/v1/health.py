"""Health and Liveness Check REST API Endpoint."""

import asyncio
import contextlib
import inspect
import logging
from typing import Any

from fastapi import APIRouter, Request, Response, status
from sqlalchemy import text

from app.api.deps import get_redis
from app.core.config import get_settings
from app.core.db import get_db
from app.core.lifecycle import get_drain_coordinator
from app.schemas.responses.health import HealthResponse

router = APIRouter(tags=["health"])
logger = logging.getLogger(__name__)
_HEALTH_PROBE_TIMEOUT_SECONDS = 2.0


async def _probe_database(request: Request) -> str:
    provider: Any = request.app.dependency_overrides.get(get_db, get_db)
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
    except Exception as exc:
        logger.warning("Health check database probe failed: %s", exc)
        return "error"
    return "ok"


async def _probe_redis(request: Request) -> str:
    provider: Any = request.app.dependency_overrides.get(get_redis, get_redis)
    try:
        client = provider() if callable(provider) else provider
        if inspect.isawaitable(client):
            client = await asyncio.wait_for(client, timeout=_HEALTH_PROBE_TIMEOUT_SECONDS)
        if not await asyncio.wait_for(client.ping(), timeout=_HEALTH_PROBE_TIMEOUT_SECONDS):
            return "error"
    except Exception as exc:
        logger.warning("Health check Redis probe failed: %s", exc)
        return "error"
    return "ok"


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
    db_status, redis_status = await asyncio.gather(
        _probe_database(request),
        _probe_redis(request),
    )
    checks = {"database": db_status, "redis": redis_status}
    healthy = db_status == "ok" and redis_status == "ok"
    if not healthy:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return HealthResponse(
        status="ok" if healthy else "degraded",
        service=settings.app_name,
        env=settings.env,
        checks=checks,
    )
