"""Integration tests for `/api/v1/admin/promos*` (ADM-05 / FR-608)."""

from __future__ import annotations

from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.admin import AdminAuditLog
from app.models.user import User


async def _register_and_login(async_client: AsyncClient, email: str) -> tuple[str, str]:
    reg = await async_client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "Password123!",
            "confirmPassword": "Password123!",
            "fullName": "Admin Promo User",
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


async def test_admin_promos_endpoints_end_to_end(
    async_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    admin_token, admin_id = await _register_and_login(async_client, "admin-promos@example.com")
    host_token, _host_id = await _register_and_login(async_client, "host-promos@example.com")

    admin_user = await db_session.get(User, admin_id)
    assert admin_user is not None
    admin_user.role = "ADMIN"
    await db_session.commit()

    headers = {"Authorization": f"Bearer {admin_token}"}

    forbidden = await async_client.get(
        "/api/v1/admin/promos",
        headers={"Authorization": f"Bearer {host_token}"},
    )
    assert forbidden.status_code == 403

    create_resp = await async_client.post(
        "/api/v1/admin/promos",
        headers=headers,
        json={
            "code": "welcome_vip",
            "creditAmount": 250.0,
            "maxRedemptions": 50,
            "isActive": True,
            "reason": "VIP onboarding campaign",
        },
    )
    assert create_resp.status_code == 201
    created = create_resp.json()
    assert created["code"] == "WELCOME_VIP"
    assert isinstance(created["creditAmount"], (int, float))

    list_resp = await async_client.get("/api/v1/admin/promos?q=WELCOME", headers=headers)
    assert list_resp.status_code == 200
    assert list_resp.json()["total"] == 1

    patch_resp = await async_client.patch(
        f"/api/v1/admin/promos/{created['id']}",
        headers=headers,
        json={"isActive": False, "reason": "Campaign ended early"},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["isActive"] is False

    audits = (await db_session.execute(select(AdminAuditLog))).scalars().all()
    assert {"PROMO_CREATE", "PROMO_UPDATE"}.issubset({a.action for a in audits})


async def test_admin_promos_create_stripe_discount_end_to_end(
    async_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    admin_token, admin_id = await _register_and_login(
        async_client, "admin_stripe_promo@example.com"
    )
    admin_user = await db_session.get(User, admin_id)
    assert admin_user is not None
    admin_user.role = "ADMIN"
    await db_session.commit()
    headers = {"Authorization": f"Bearer {admin_token}"}

    create_resp = await async_client.post(
        "/api/v1/admin/promos",
        headers=headers,
        json={
            "code": "STRIPE_ADM_30",
            "promoType": "STRIPE_DISCOUNT",
            "discountType": "PERCENT",
            "discountValue": 30,
            "appliesTo": "BOTH",
            "maxRedemptions": 20,
            "isActive": True,
            "reason": "API E2E Stripe promo test",
        },
    )
    assert create_resp.status_code == 201
    created = create_resp.json()
    assert created["code"] == "STRIPE_ADM_30"
    assert created["promoType"] == "STRIPE_DISCOUNT"
    assert created["discountValue"] == 30.0
    assert created["stripePromotionCodeId"].startswith("promo_mock_")
