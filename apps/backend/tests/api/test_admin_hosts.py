"""Integration tests for `/api/v1/admin/hosts*`, `/wallets/*`, and room rescue routes."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import fakeredis.aioredis
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_redis
from app.main import app
from app.models.admin import AdminAuditLog
from app.models.plan import Plan
from app.models.room import Room, RoomTranscript, TranscriptShareLink
from app.models.user import User


async def _register_and_login(async_client: AsyncClient, email: str) -> tuple[str, str]:
    reg = await async_client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "Password123!",
            "confirmPassword": "Password123!",
            "fullName": "Admin Host Test",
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


async def test_admin_hosts_360_status_subscription_wallet_and_rescue_flow(
    async_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    admin_token, admin_id = await _register_and_login(async_client, "admin-hosts@example.com")
    _host_token, host_id = await _register_and_login(async_client, "target-host@example.com")

    admin_user = await db_session.get(User, admin_id)
    assert admin_user is not None
    admin_user.role = "ADMIN"

    pro_plan = (
        await db_session.execute(select(Plan).where(Plan.code == "PRO"))
    ).scalar_one_or_none()
    if pro_plan is None:
        pro_plan = Plan(
            code="PRO",
            name="Pro",
            price_usd=Decimal("29.00"),
            monthly_credits=Decimal("1000.00"),
            topup_bonus_pct=5,
            entitlements={"maxConcurrentListeners": 100},
            is_active=True,
            sort_order=2,
        )
        db_session.add(pro_plan)
    await db_session.flush()

    now = datetime.now(UTC)
    room = Room(
        id="rm-adm02-1",
        host_id=host_id,
        room_code="RMADM2",
        title="Customer Townhall",
        mode="BROADCAST",
        source_language="en-US",
        target_languages=["vi-VN"],
        status="ENDED",
        host_token_hash="tok-adm02-1",
    )
    db_session.add(room)
    await db_session.flush()

    db_session.add(
        RoomTranscript(
            room_id=room.id,
            export_status="FAILED",
            export_attempts=3,
            export_error="Mock S3 outage",
        )
    )
    link = TranscriptShareLink(
        room_id=room.id,
        created_by=host_id,
        token_hash="c" * 64,
        token_hint="adm02tst",
        expires_at=now + timedelta(days=7),
    )
    db_session.add(link)
    await db_session.commit()

    fake_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    app.dependency_overrides[get_redis] = lambda: fake_redis
    headers = {"Authorization": f"Bearer {admin_token}"}
    try:
        # Non-admin rejected
        host_forbidden = await async_client.get(
            "/api/v1/admin/hosts",
            headers={"Authorization": f"Bearer {_host_token}"},
        )
        assert host_forbidden.status_code == 403

        # List hosts
        list_resp = await async_client.get(
            "/api/v1/admin/hosts?search=target-host@example.com",
            headers=headers,
        )
        assert list_resp.status_code == 200
        assert list_resp.json()["total"] == 1
        assert list_resp.json()["items"][0]["id"] == host_id

        # 360 detail
        detail_resp = await async_client.get(f"/api/v1/admin/hosts/{host_id}", headers=headers)
        assert detail_resp.status_code == 200
        detail = detail_resp.json()
        assert detail["email"] == "target-host@example.com"
        assert len(detail["recentRooms"]) == 1
        assert detail["recentRooms"][0]["exportStatus"] == "FAILED"

        # Assign B2B subscription
        sub_resp = await async_client.post(
            f"/api/v1/admin/hosts/{host_id}/subscription",
            headers=headers,
            json={
                "planCode": "PRO",
                "durationDays": 30,
                "grantMonthlyCredits": True,
                "reason": "Manual B2B invoice paid",
            },
        )
        assert sub_resp.status_code == 200
        assert sub_resp.json()["planCode"] == "PRO"
        assert sub_resp.json()["paymentProvider"] == "MANUAL_B2B"

        # Adjust wallet (+TOPUP then -PLAN, reject overdraft)
        credit_resp = await async_client.post(
            f"/api/v1/admin/wallets/{host_id}/adjust",
            headers=headers,
            json={
                "bucket": "TOPUP",
                "creditsDelta": 250,
                "reason": "Compensation for audio glitch",
            },
        )
        assert credit_resp.status_code == 200
        assert credit_resp.json()["topupCredits"] == 250.0

        overdraft_resp = await async_client.post(
            f"/api/v1/admin/wallets/{host_id}/adjust",
            headers=headers,
            json={
                "bucket": "TOPUP",
                "creditsDelta": -9999,
                "reason": "Overdraft test",
            },
        )
        assert overdraft_resp.status_code == 400
        assert overdraft_resp.json()["error"]["code"] == "ADMIN_INSUFFICIENT_BUCKET_BALANCE"

        # Retry export (200 -> 409 on second attempt)
        retry_resp = await async_client.post(
            f"/api/v1/admin/rooms/{room.id}/retry-export",
            headers=headers,
            json={"reason": "Retry after S3 recovery"},
        )
        assert retry_resp.status_code == 200
        assert retry_resp.json()["exportStatus"] == "PENDING"

        retry_again = await async_client.post(
            f"/api/v1/admin/rooms/{room.id}/retry-export",
            headers=headers,
            json={"reason": "Retry again"},
        )
        assert retry_again.status_code == 409
        assert retry_again.json()["error"]["code"] == "ADMIN_TRANSCRIPT_NOT_FAILED"

        # Revoke share link
        revoke_resp = await async_client.delete(
            f"/api/v1/admin/share-links/{link.id}?reason=Emergency+takedown",
            headers=headers,
        )
        assert revoke_resp.status_code == 200
        assert revoke_resp.json()["revokedAt"] is not None

        # Self-suspend rejected, target suspend succeeds
        self_sus = await async_client.post(
            f"/api/v1/admin/hosts/{admin_id}/status",
            headers=headers,
            json={"status": "SUSPENDED", "reason": "Self suspend attempt"},
        )
        assert self_sus.status_code == 400
        assert self_sus.json()["error"]["code"] == "ADMIN_SELF_ACTION_FORBIDDEN"

        sus_resp = await async_client.post(
            f"/api/v1/admin/hosts/{host_id}/status",
            headers=headers,
            json={"status": "SUSPENDED", "reason": "Terms violation"},
        )
        assert sus_resp.status_code == 200
        assert sus_resp.json()["status"] == "SUSPENDED"

        # Audit logs persisted for all 5 mutating actions
        logs = (await db_session.execute(select(AdminAuditLog))).scalars().all()
        assert len(logs) == 5
    finally:
        app.dependency_overrides.pop(get_redis, None)
