"""Integration tests for `/api/v1/admin/*` operations & `/api/v1/health/banner` (ADM-06)."""

from __future__ import annotations

from datetime import UTC, datetime

import fakeredis.aioredis
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_redis
from app.main import app
from app.models.room import Room
from app.models.user import User


async def _register_and_login(async_client: AsyncClient, email: str) -> tuple[str, str]:
    reg = await async_client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "Password123!",
            "confirmPassword": "Password123!",
            "fullName": "Admin Ops User",
        },
    )
    assert reg.status_code == 201
    confirm = await async_client.post(
        "/api/v1/auth/confirm",
        json={"email": email, "otpCode": "123456"},
    )
    assert confirm.status_code == 200
    login_resp = await async_client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    assert login_resp.status_code == 200
    body = login_resp.json()
    return str(body["tokens"]["accessToken"]), str(body["user"]["id"])


async def test_admin_operations_endpoints_end_to_end(
    async_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    admin_token, admin_id = await _register_and_login(async_client, "admin-ops@example.com")
    host_token, host_id = await _register_and_login(async_client, "host-ops@example.com")

    admin_user = await db_session.get(User, admin_id)
    assert admin_user is not None
    admin_user.role = "ADMIN"

    room = Room(
        id="room-api-ops-1",
        host_id=host_id,
        room_code="OPSAPI1",
        title="API Ops Room",
        status="ACTIVE",
        source_language="vi-VN",
        target_languages=["en-US"],
        host_token_hash="hash_api_ops",
        started_at=datetime.now(UTC),
    )
    db_session.add(room)
    await db_session.commit()

    fake_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    app.dependency_overrides[get_redis] = lambda: fake_redis
    headers = {"Authorization": f"Bearer {admin_token}"}
    try:
        forbidden = await async_client.get(
            "/api/v1/admin/rooms/live",
            headers={"Authorization": f"Bearer {host_token}"},
        )
        assert forbidden.status_code == 403

        live_resp = await async_client.get("/api/v1/admin/rooms/live", headers=headers)
        assert live_resp.status_code == 200
        assert live_resp.json()["total"] == 1

        force_resp = await async_client.post(
            "/api/v1/admin/rooms/room-api-ops-1/force-end",
            headers=headers,
            json={"reason": "Emergency shutdown"},
        )
        assert force_resp.status_code == 200
        assert force_resp.json()["status"] == "ENDED"

        ks_resp = await async_client.put(
            "/api/v1/admin/ai-providers/killswitch",
            headers=headers,
            json={
                "textOnlyGlobal": True,
                "disabledProviders": [],
                "disabledLanguages": [],
                "reason": "AWS outage fallback",
            },
        )
        assert ks_resp.status_code == 200
        assert ks_resp.json()["textOnlyGlobal"] is True

        banner_resp = await async_client.put(
            "/api/v1/admin/system/banner",
            headers=headers,
            json={
                "enabled": True,
                "severity": "warning",
                "messageVi": "Bảo trì",
                "messageEn": "Maintenance",
                "reason": "Banner test",
            },
        )
        assert banner_resp.status_code == 200
        assert banner_resp.json()["enabled"] is True

        public_banner = await async_client.get("/api/v1/health/banner")
        assert public_banner.status_code == 200
        assert public_banner.json()["enabled"] is True

        workers_resp = await async_client.get("/api/v1/admin/system/workers", headers=headers)
        assert workers_resp.status_code == 200
        assert workers_resp.json()["redisOk"] is True

        logs_resp = await async_client.get("/api/v1/admin/audit-logs", headers=headers)
        assert logs_resp.status_code == 200
        assert logs_resp.json()["total"] >= 3

        csv_resp = await async_client.get("/api/v1/admin/audit-logs/export", headers=headers)
        assert csv_resp.status_code == 200
        assert "ROOM_FORCE_END" in csv_resp.text
    finally:
        app.dependency_overrides.pop(get_redis, None)
