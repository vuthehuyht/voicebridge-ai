"""Integration tests for `/api/v1/admin/{plans,credit-packs,pricing}` (ADM-03 / FR-606)."""

from __future__ import annotations

import fakeredis.aioredis
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_redis
from app.main import app
from app.models.admin import AdminAuditLog, PricingConfig
from app.models.user import User
from app.repositories.plan_repository import PlanRepository


async def _register_and_login(async_client: AsyncClient, email: str) -> tuple[str, str]:
    reg = await async_client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "Password123!",
            "confirmPassword": "Password123!",
            "fullName": "Admin Pricing User",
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


async def test_admin_plans_packs_and_pricing_endpoints(
    async_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    admin_token, admin_id = await _register_and_login(async_client, "admin-pricing@example.com")
    host_token, _host_id = await _register_and_login(async_client, "host-pricing@example.com")

    admin_user = await db_session.get(User, admin_id)
    assert admin_user is not None
    admin_user.role = "ADMIN"

    await PlanRepository(session=db_session).seed_default_catalog()
    db_session.add(
        PricingConfig(
            version=1,
            is_active=True,
            usd_to_vnd_rate=25500,
            reason="Initial seed",
        )
    )
    await db_session.commit()

    fake_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    app.dependency_overrides[get_redis] = lambda: fake_redis
    headers = {"Authorization": f"Bearer {admin_token}"}
    try:
        # Non-admin rejected
        forbidden = await async_client.get(
            "/api/v1/admin/plans",
            headers={"Authorization": f"Bearer {host_token}"},
        )
        assert forbidden.status_code == 403

        # List & update plan
        plans_resp = await async_client.get("/api/v1/admin/plans", headers=headers)
        assert plans_resp.status_code == 200
        assert len(plans_resp.json()["items"]) == 4

        pro_item = next(p for p in plans_resp.json()["items"] if p["code"] == "PRO")
        put_plan = await async_client.put(
            "/api/v1/admin/plans/PRO",
            headers=headers,
            json={
                "name": "Pro Plus",
                "priceUsd": 22.0,
                "monthlyCredits": 2000.0,
                "topupBonusPct": 8,
                "isActive": True,
                "entitlements": {**pro_item["entitlements"], "maxListeners": 120},
                "reason": "Increase Pro limits",
            },
        )
        assert put_plan.status_code == 200
        assert put_plan.json()["entitlements"]["maxListeners"] == 120

        # List & update credit pack
        packs_resp = await async_client.get("/api/v1/admin/credit-packs", headers=headers)
        assert packs_resp.status_code == 200
        assert len(packs_resp.json()["items"]) == 3

        put_pack = await async_client.put(
            "/api/v1/admin/credit-packs/PACK_M",
            headers=headers,
            json={
                "name": "Medium Pack",
                "priceUsd": 45.0,
                "baseCredits": 5000.0,
                "isActive": True,
                "reason": "Promo pack adjustment",
            },
        )
        assert put_pack.status_code == 200
        assert put_pack.json()["baseCredits"] == 5000.0

        # Get & publish new pricing config version
        get_pricing = await async_client.get("/api/v1/admin/pricing", headers=headers)
        assert get_pricing.status_code == 200
        assert get_pricing.json()["active"]["version"] == 1

        put_pricing = await async_client.put(
            "/api/v1/admin/pricing",
            headers=headers,
            json={
                "sttCreditsPerMin": 5.8,
                "mtCreditsPer1kChars": 3.5,
                "ttsCreditsPer1kChars": 4.0,
                "listenerCreditsPer100Min": 0.5,
                "aiSummaryProCredits": 15.0,
                "aiSummaryBusinessCredits": 25.0,
                "sttCogsUsdPerMin": 0.024,
                "mtCogsUsdPer1kChars": 0.015,
                "ttsCogsUsdPer1kChars": 0.016,
                "fanoutCogsUsdPer100Min": 0.002,
                "usdToVndRate": 26100,
                "reason": "FX rate update",
            },
        )
        assert put_pricing.status_code == 200
        assert put_pricing.json()["active"]["version"] == 2
        assert put_pricing.json()["active"]["usdToVndRate"] == 26100

        logs = (await db_session.execute(select(AdminAuditLog))).scalars().all()
        assert len(logs) == 3
    finally:
        app.dependency_overrides.pop(get_redis, None)
