"""Integration tests for /api/v1/subscriptions/* endpoints."""

from datetime import UTC, datetime, timedelta

from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.integrations.stripe import MockStripeClient, get_stripe_client
from app.repositories.plan_repository import PlanRepository


async def _register_and_login(
    async_client: AsyncClient,
    *,
    email: str,
) -> tuple[str, str]:
    reg = await async_client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "Password123!",
            "confirmPassword": "Password123!",
            "fullName": "Sub Host",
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
    data = login_resp.json()
    return str(data["tokens"]["accessToken"]), str(data["user"]["id"])


async def test_subscriptions_me_and_cancel_flow(
    async_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    token, user_id = await _register_and_login(async_client, email="sub_flow@example.com")
    headers = {"Authorization": f"Bearer {token}"}

    # Newly confirmed host starts on FREE plan
    me_resp = await async_client.get("/api/v1/subscriptions/me", headers=headers)
    assert me_resp.status_code == 200
    me_body = me_resp.json()
    assert me_body["planCode"] == "FREE"
    assert me_body["status"] == "ACTIVE"
    assert me_body["entitlements"]["allowedRoomModes"] == ["1_ON_1"]

    # Cancelling FREE returns 400
    cancel_free = await async_client.post("/api/v1/subscriptions/cancel", headers=headers)
    assert cancel_free.status_code == 400

    # Switch host to PRO and cancel at period end
    plan_repo = PlanRepository(session=db_session)
    pro_plan = await plan_repo.get_plan_by_code("PRO")
    sub = await plan_repo.get_subscription_by_host_id(user_id)
    assert pro_plan is not None and sub is not None
    sub.plan_id = pro_plan.id
    sub.payment_provider = "STRIPE"
    sub.external_subscription_id = "sub_stripe_cancel_001"
    sub.current_period_start = datetime.now(UTC)
    sub.current_period_end = datetime.now(UTC) + timedelta(days=30)
    await db_session.commit()

    cancel_pro = await async_client.post("/api/v1/subscriptions/cancel", headers=headers)
    assert cancel_pro.status_code == 200
    cancel_body = cancel_pro.json()
    assert cancel_body["planCode"] == "PRO"
    assert cancel_body["cancelAtPeriodEnd"] is True
    assert cancel_body["scheduledPlanCode"] == "FREE"

    stripe_client = get_stripe_client()
    assert isinstance(stripe_client, MockStripeClient)
    assert ("sub_stripe_cancel_001", True) in stripe_client.cancel_at_period_end_updates


async def test_subscription_checkout_endpoint(async_client: AsyncClient) -> None:
    token, _ = await _register_and_login(async_client, email="sub_checkout@example.com")
    headers = {"Authorization": f"Bearer {token}"}

    free_resp = await async_client.post(
        "/api/v1/subscriptions/checkout",
        json={"planCode": "FREE", "provider": "STRIPE"},
        headers=headers,
    )
    assert free_resp.status_code == 400

    pro_resp = await async_client.post(
        "/api/v1/subscriptions/checkout",
        json={"planCode": "PRO", "provider": "STRIPE"},
        headers=headers,
    )
    assert pro_resp.status_code == 201
    body = pro_resp.json()
    assert body["provider"] == "STRIPE"
    assert body["sessionId"].startswith("cs_test_mock_")
    assert "mock_stripe=1" in body["checkoutUrl"]


async def test_subscription_downgrade_endpoint(
    async_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    token, user_id = await _register_and_login(async_client, email="sub_down@example.com")
    headers = {"Authorization": f"Bearer {token}"}
    plan_repo = PlanRepository(session=db_session)
    biz_plan = await plan_repo.get_plan_by_code("BUSINESS")
    pro_plan = await plan_repo.get_plan_by_code("PRO")
    sub = await plan_repo.get_subscription_by_host_id(user_id)
    assert biz_plan is not None and pro_plan is not None and sub is not None
    pro_plan.stripe_price_id = "price_pro_api"
    biz_plan.stripe_price_id = "price_business_api"
    sub.plan_id = biz_plan.id
    sub.payment_provider = "STRIPE"
    sub.external_subscription_id = "sub_stripe_down_001"
    sub.current_period_start = datetime.now(UTC)
    sub.current_period_end = datetime.now(UTC) + timedelta(days=30)
    await db_session.commit()

    checkout = await async_client.post(
        "/api/v1/subscriptions/checkout",
        json={"planCode": "PRO", "provider": "STRIPE"},
        headers=headers,
    )
    assert checkout.status_code == 400

    resp = await async_client.post(
        "/api/v1/subscriptions/downgrade", json={"planCode": "PRO"}, headers=headers
    )
    assert resp.status_code == 200
    body = resp.json()
    assert (body["planCode"], body["scheduledPlanCode"], body["cancelAtPeriodEnd"]) == (
        "BUSINESS",
        "PRO",
        False,
    )
    stripe_client = get_stripe_client()
    assert isinstance(stripe_client, MockStripeClient)
    assert ("sub_stripe_down_001", "price_pro_api") in stripe_client.price_changes

    not_lower = await async_client.post(
        "/api/v1/subscriptions/downgrade", json={"planCode": "ENTERPRISE"}, headers=headers
    )
    assert not_lower.status_code == 400

    undo = await async_client.delete("/api/v1/subscriptions/downgrade", headers=headers)
    assert undo.status_code == 200
    assert (undo.json()["planCode"], undo.json()["scheduledPlanCode"]) == ("BUSINESS", None)
    assert stripe_client.price_changes[-1] == ("sub_stripe_down_001", "price_business_api")
    nothing_to_undo = await async_client.delete("/api/v1/subscriptions/downgrade", headers=headers)
    assert nothing_to_undo.status_code == 400


async def test_subscription_vietqr_checkout_endpoint(async_client: AsyncClient) -> None:
    token, _ = await _register_and_login(async_client, email="sub_vietqr@example.com")
    headers = {"Authorization": f"Bearer {token}"}

    resp = await async_client.post(
        "/api/v1/subscriptions/checkout",
        json={"planCode": "PRO", "provider": "VIETQR"},
        headers=headers,
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["provider"] == "VIETQR"
    assert body["sessionId"] is None
    assert body["checkoutUrl"] is None
    assert body["txCode"].startswith("TR")
    assert body["qrCodeDataUrl"].startswith("data:image/png;base64,")
    assert body["amountVnd"] > 0

    with_promo = await async_client.post(
        "/api/v1/subscriptions/checkout",
        json={"planCode": "PRO", "provider": "VIETQR", "promoCode": "SAVE20"},
        headers=headers,
    )
    assert with_promo.status_code == 422
    assert with_promo.json()["error"]["code"] == "PROMO_CODE_NOT_APPLICABLE"
