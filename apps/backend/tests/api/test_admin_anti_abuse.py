"""Integration tests for `/api/v1/admin/anti-abuse/*` endpoints (ADM-02 / FR-605)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import fakeredis.aioredis
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_redis
from app.main import app
from app.models.admin import AdminAuditLog
from app.models.user import DeletedAccountRecord, User
from app.repositories.user_repository import hash_email


async def _register_and_login(async_client: AsyncClient, email: str) -> tuple[str, str]:
    reg = await async_client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "Password123!",
            "confirmPassword": "Password123!",
            "fullName": "Admin AntiAbuse User",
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


async def test_admin_anti_abuse_domains_rate_limits_and_cooldowns(
    async_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    admin_token, admin_id = await _register_and_login(async_client, "admin-aa@example.com")
    admin_user = await db_session.get(User, admin_id)
    assert admin_user is not None
    admin_user.role = "ADMIN"

    now = datetime.now(UTC)
    cooldown = DeletedAccountRecord(
        email_hash=hash_email("cooldown@example.com"),
        deleted_at=now - timedelta(days=2),
        re_register_allowed_at=now + timedelta(days=5),
        deletion_count=1,
    )
    db_session.add(cooldown)
    await db_session.commit()

    fake_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    await fake_redis.zadd("anti_abuse:register_ip:198.51.100.42", {"a1": 100.0})
    await fake_redis.expire("anti_abuse:register_ip:198.51.100.42", 1800)

    app.dependency_overrides[get_redis] = lambda: fake_redis
    headers = {"Authorization": f"Bearer {admin_token}"}
    try:
        # Domains GET + PUT
        get_dom = await async_client.get("/api/v1/admin/anti-abuse/domains", headers=headers)
        assert get_dom.status_code == 200
        assert "mailinator.com" in get_dom.json()["builtinDomains"]

        put_dom = await async_client.put(
            "/api/v1/admin/anti-abuse/domains",
            headers=headers,
            json={"addDomains": ["spammer.xyz"], "reason": "Add spammer domain"},
        )
        assert put_dom.status_code == 200
        assert put_dom.json()["customDomains"] == ["spammer.xyz"]

        # Rate limits GET + DELETE
        get_rl = await async_client.get("/api/v1/admin/anti-abuse/rate-limits", headers=headers)
        assert get_rl.status_code == 200
        assert get_rl.json()["items"][0]["ip"] == "198.51.100.42"

        del_rl = await async_client.delete(
            "/api/v1/admin/anti-abuse/rate-limits/198.51.100.42?reason=False+positive",
            headers=headers,
        )
        assert del_rl.status_code == 204

        # Deleted cooldowns GET + DELETE
        get_cd = await async_client.get(
            "/api/v1/admin/anti-abuse/deleted-cooldowns?email=cooldown@example.com",
            headers=headers,
        )
        assert get_cd.status_code == 200
        assert get_cd.json()["total"] == 1

        del_cd = await async_client.delete(
            f"/api/v1/admin/anti-abuse/deleted-cooldowns/{cooldown.id}?reason=Support+ticket",
            headers=headers,
        )
        assert del_cd.status_code == 204

        logs = (await db_session.execute(select(AdminAuditLog))).scalars().all()
        assert len(logs) == 3
    finally:
        app.dependency_overrides.pop(get_redis, None)
