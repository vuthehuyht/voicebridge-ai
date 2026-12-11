"""Integration tests for `/api/v1/admin/transactions*` (ADM-04 / FR-607)."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import fakeredis.aioredis
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_redis
from app.main import app
from app.models.admin import AdminAuditLog
from app.models.user import User, UserProfile
from app.models.wallet import PaymentTransaction


async def _register_and_login(async_client: AsyncClient, email: str) -> tuple[str, str]:
    reg = await async_client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "Password123!",
            "confirmPassword": "Password123!",
            "fullName": "Admin Payments User",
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


async def test_admin_payments_endpoints_end_to_end(
    async_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    admin_token, admin_id = await _register_and_login(async_client, "admin-payments@example.com")
    host_token, host_id = await _register_and_login(async_client, "host-payments@example.com")

    admin_user = await db_session.get(User, admin_id)
    assert admin_user is not None
    admin_user.role = "ADMIN"

    host_profile = (
        await db_session.execute(select(UserProfile).where(UserProfile.user_id == host_id))
    ).scalar_one()
    host_profile.company_name = "VoiceBridge Partner JSC"
    host_profile.tax_code = "0109998888"

    vietqr_tx = PaymentTransaction(
        host_id=host_id,
        transaction_id="TR778899",
        type="TOP_UP",
        provider="VIETQR",
        amount=Decimal("1000.00"),
        credits_granted=Decimal("1000.00"),
        bonus_credits=Decimal("0.00"),
        bucket="TOPUP",
        status="PENDING",
        metadata_json={"amountUsd": "10.00"},
    )
    stripe_tx = PaymentTransaction(
        host_id=host_id,
        transaction_id="chk_stripe_77",
        type="TOP_UP",
        provider="STRIPE",
        amount=Decimal("500.00"),
        credits_granted=Decimal("500.00"),
        bonus_credits=Decimal("0.00"),
        bucket="TOPUP",
        status="SUCCEEDED",
        metadata_json={"amountUsd": "5.00", "stripePaymentIntentId": "pi_api_77"},
        completed_at=datetime.now(UTC),
    )
    db_session.add_all([vietqr_tx, stripe_tx])
    await db_session.commit()

    fake_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    app.dependency_overrides[get_redis] = lambda: fake_redis
    headers = {"Authorization": f"Bearer {admin_token}"}
    try:
        # Non-admin blocked
        forbidden = await async_client.get(
            "/api/v1/admin/transactions",
            headers={"Authorization": f"Bearer {host_token}"},
        )
        assert forbidden.status_code == 403

        # List transactions
        list_resp = await async_client.get(
            "/api/v1/admin/transactions?provider=VIETQR",
            headers=headers,
        )
        assert list_resp.status_code == 200
        body = list_resp.json()
        assert body["total"] == 1
        assert body["items"][0]["transactionId"] == "TR778899"
        assert isinstance(body["items"][0]["amountUsd"], (int, float))
        assert isinstance(body["items"][0]["creditsGranted"], (int, float))
        assert body["items"][0]["vatInfo"]["taxCode"] == "0109998888"

        # Reconcile VietQR
        rec_resp = await async_client.post(
            f"/api/v1/admin/transactions/{vietqr_tx.id}/reconcile",
            headers=headers,
            json={"bankRefCode": "FT26990011", "reason": "Confirmed bank statement"},
        )
        assert rec_resp.status_code == 200
        assert rec_resp.json()["transaction"]["status"] == "SUCCEEDED"
        assert rec_resp.json()["transaction"]["bankRefCode"] == "FT26990011"

        # Refund Stripe
        ref_resp = await async_client.post(
            f"/api/v1/admin/transactions/{stripe_tx.id}/refund",
            headers=headers,
            json={"deductCredits": True, "reason": "Customer requested refund"},
        )
        assert ref_resp.status_code == 200
        assert ref_resp.json()["transaction"]["status"] == "REFUNDED"
        assert ref_resp.json()["transaction"]["refundId"].startswith("re_mock_")

        # Export CSV
        csv_resp = await async_client.get("/api/v1/admin/transactions/export", headers=headers)
        assert csv_resp.status_code == 200
        assert csv_resp.headers["content-type"].startswith("text/csv")
        assert "VoiceBridge Partner JSC" in csv_resp.text
        assert "0109998888" in csv_resp.text

        audits = (await db_session.execute(select(AdminAuditLog))).scalars().all()
        actions = {a.action for a in audits}
        assert {"PAYMENT_RECONCILE", "PAYMENT_REFUND"}.issubset(actions)
    finally:
        app.dependency_overrides.pop(get_redis, None)
