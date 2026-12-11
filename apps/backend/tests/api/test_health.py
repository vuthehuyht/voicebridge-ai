"""API integration tests for Health & Liveness Endpoints."""

from unittest.mock import AsyncMock

from httpx import AsyncClient

from app.api.deps import get_redis
from app.core.db import get_db
from app.core.lifecycle import get_drain_coordinator, reset_drain_coordinator
from app.main import app


async def test_health_endpoint_returns_ok(async_client: AsyncClient) -> None:
    response = await async_client.get("/api/v1/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["service"] == "voicebridgeai-backend"
    assert payload["checks"] == {"database": "ok", "redis": "ok"}
    assert isinstance(payload["latenciesMs"]["database"], (int, float))
    assert isinstance(payload["latenciesMs"]["redis"], (int, float))
    assert payload["latenciesMs"]["database"] >= 0
    assert payload["latenciesMs"]["redis"] >= 0


async def test_health_endpoint_returns_503_when_redis_or_db_unavailable(
    async_client: AsyncClient,
) -> None:
    original_redis = app.dependency_overrides.get(get_redis)
    original_db = app.dependency_overrides.get(get_db)
    try:
        broken_redis = AsyncMock()
        broken_redis.ping.side_effect = RuntimeError("Redis down")
        app.dependency_overrides[get_redis] = lambda: broken_redis

        redis_down = await async_client.get("/api/v1/health")
        assert redis_down.status_code == 503
        assert redis_down.json()["status"] == "degraded"
        assert redis_down.json()["checks"] == {"database": "ok", "redis": "error"}
        assert redis_down.json()["latenciesMs"]["database"] >= 0
        assert redis_down.json()["latenciesMs"]["redis"] >= 0

        if original_redis is not None:
            app.dependency_overrides[get_redis] = original_redis

        async def _broken_db() -> object:
            raise RuntimeError("DB down")
            yield  # pragma: no cover

        app.dependency_overrides[get_db] = _broken_db
        db_down = await async_client.get("/api/v1/health")
        assert db_down.status_code == 503
        assert db_down.json()["status"] == "degraded"
        assert db_down.json()["checks"] == {"database": "error", "redis": "ok"}
        assert db_down.json()["latenciesMs"]["database"] >= 0
        assert db_down.json()["latenciesMs"]["redis"] >= 0
    finally:
        if original_redis is not None:
            app.dependency_overrides[get_redis] = original_redis
        if original_db is not None:
            app.dependency_overrides[get_db] = original_db


async def test_health_endpoint_returns_503_when_draining(async_client: AsyncClient) -> None:
    reset_drain_coordinator()
    try:
        get_drain_coordinator().begin_drain("TASK_DRAINING")
        response = await async_client.get("/api/v1/health")
        assert response.status_code == 503
        payload = response.json()
        assert payload["status"] == "draining"
        assert payload["checks"] == {"drain": "draining"}
        assert payload["latenciesMs"] == {}
    finally:
        reset_drain_coordinator()


async def test_health_banner_active_expired_and_redis_error(async_client: AsyncClient) -> None:
    import json
    from datetime import UTC, datetime, timedelta

    import fakeredis.aioredis
    from redis.exceptions import RedisError

    original_redis = app.dependency_overrides.get(get_redis)
    fake_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    app.dependency_overrides[get_redis] = lambda: fake_redis
    try:
        # Active banner
        await fake_redis.set(
            "system:banner",
            json.dumps(
                {
                    "enabled": True,
                    "severity": "warning",
                    "messageVi": "Bao tri",
                    "messageEn": "Maintenance",
                    "expiresAt": (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
                }
            ),
        )
        res_active = await async_client.get("/api/v1/health/banner")
        assert res_active.status_code == 200
        assert res_active.json()["enabled"] is True
        assert res_active.json()["messageEn"] == "Maintenance"

        # Expired banner returns enabled=False
        await fake_redis.set(
            "system:banner",
            json.dumps(
                {
                    "enabled": True,
                    "severity": "warning",
                    "messageVi": "Bao tri",
                    "messageEn": "Maintenance",
                    "expiresAt": (datetime.now(UTC) - timedelta(minutes=5)).isoformat(),
                }
            ),
        )
        res_expired = await async_client.get("/api/v1/health/banner")
        assert res_expired.status_code == 200
        assert res_expired.json()["enabled"] is False

        # Redis down fails closed to enabled=False
        broken = AsyncMock()
        broken.get.side_effect = RedisError("Redis unavailable")
        app.dependency_overrides[get_redis] = lambda: broken
        res_err = await async_client.get("/api/v1/health/banner")
        assert res_err.status_code == 200
        assert res_err.json()["enabled"] is False
    finally:
        if original_redis is not None:
            app.dependency_overrides[get_redis] = original_redis
        else:
            app.dependency_overrides.pop(get_redis, None)
