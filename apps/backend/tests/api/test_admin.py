"""Integration tests for `/api/v1/admin/*` endpoints and `require_admin` guard (EP09-S3)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import fakeredis.aioredis
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_redis
from app.main import app
from app.models.room import Room, UsageLedger
from app.models.user import User
from app.models.wallet import PaymentTransaction
from app.services.listener_presence import listeners_key


async def _register_and_login(async_client: AsyncClient, email: str) -> tuple[str, str]:
    reg = await async_client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "Password123!",
            "confirmPassword": "Password123!",
            "fullName": "Admin Portal User",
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


async def test_admin_overview_enforces_auth_and_admin_role(
    async_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    unauth = await async_client.get("/api/v1/admin/stats/overview")
    assert unauth.status_code == 401

    host_token, host_id = await _register_and_login(async_client, "normal-host@example.com")
    forbidden = await async_client.get(
        "/api/v1/admin/stats/overview",
        headers={"Authorization": f"Bearer {host_token}"},
    )
    assert forbidden.status_code == 403
    assert forbidden.json()["error"]["code"] == "ADMIN_ACCESS_REQUIRED"

    # Promote to ADMIN but suspend account -> still rejected.
    user = await db_session.get(User, host_id)
    assert user is not None
    user.role = "ADMIN"
    user.status = "SUSPENDED"
    await db_session.commit()

    suspended_resp = await async_client.get(
        "/api/v1/admin/stats/overview",
        headers={"Authorization": f"Bearer {host_token}"},
    )
    assert suspended_resp.status_code == 403


async def test_admin_overview_returns_accurate_kpis_and_validates_dates(
    async_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    admin_token, admin_id = await _register_and_login(async_client, "sys-admin@example.com")
    _host_token, host_id = await _register_and_login(async_client, "active-host@example.com")

    admin_user = await db_session.get(User, admin_id)
    assert admin_user is not None
    admin_user.role = "ADMIN"
    await db_session.flush()

    now = datetime.now(UTC)
    room = Room(
        id="rm-admin-api-1",
        host_id=host_id,
        room_code="RMADM1",
        title="Admin Live Room",
        source_language="en-US",
        target_languages=["vi-VN"],
        host_token_hash="hash-admin-api-1",
        status="ACTIVE",
        created_at=now - timedelta(minutes=30),
    )
    db_session.add(room)
    await db_session.flush()

    db_session.add(
        PaymentTransaction(
            host_id=host_id,
            transaction_id="tx-adm-api-1",
            type="SUBSCRIPTION",
            provider="STRIPE",
            amount=Decimal("1900.00"),
            credits_granted=Decimal("1900.00"),
            status="SUCCEEDED",
            metadata_json={"amountUsd": "19.00"},
            completed_at=now - timedelta(minutes=15),
        )
    )
    db_session.add(
        UsageLedger(
            room_id=room.id,
            interval_index=0,
            start_time=now - timedelta(minutes=5),
            end_time=now - timedelta(minutes=4),
            duration_seconds=Decimal("60.00"),
            audio_seconds=Decimal("60.00"),
            stt_cost=Decimal("1.000000"),
            mt_cost=Decimal("0.500000"),
            tts_cost=Decimal("0.500000"),
            fanout_cost=Decimal("0.000000"),
            total_cost=Decimal("2.000000"),
            credits_deducted=Decimal("10.00"),
            created_at=now - timedelta(minutes=4),
        )
    )
    await db_session.commit()

    redis_provider = app.dependency_overrides[get_redis]
    redis_client: fakeredis.aioredis.FakeRedis = await redis_provider()
    await redis_client.zadd(listeners_key(room.id), {"lst-1": now.timestamp()})

    resp = await async_client.get(
        "/api/v1/admin/stats/overview?period=month",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["period"] == "month"
    assert payload["revenue"]["totalUsd"] == 19.0
    assert payload["cogs"]["totalUsd"] == 2.0
    assert payload["margin"]["grossProfitUsd"] == 17.0
    assert payload["margin"]["isLowMarginAlert"] is False
    assert payload["operations"]["activeRoomsCount"] == 1
    assert payload["operations"]["totalListenersOnline"] == 1

    bad_custom = await async_client.get(
        "/api/v1/admin/stats/overview?period=custom",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert bad_custom.status_code == 422
    assert bad_custom.json()["error"]["code"] == "INVALID_ADMIN_DATE_RANGE"
