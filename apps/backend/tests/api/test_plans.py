"""Integration tests for /api/v1/plans and /api/v1/credit-packs endpoints."""

from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.plan import Subscription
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
            "fullName": "Plan Host",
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


async def test_get_plans_public_catalog(async_client: AsyncClient) -> None:
    resp = await async_client.get("/api/v1/plans")
    assert resp.status_code == 200
    body = resp.json()
    codes = [p["code"] for p in body["plans"]]
    assert codes == ["FREE", "PRO", "BUSINESS", "ENTERPRISE"]
    assert body["plans"][0]["entitlements"]["maxRoomDurationMinutes"] == 15
    assert body["plans"][3]["entitlements"]["maxListeners"] == 1000


async def test_get_credit_packs_requires_auth_and_computes_tier_bonus(
    async_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    unauth = await async_client.get("/api/v1/credit-packs")
    assert unauth.status_code == 401

    token, user_id = await _register_and_login(async_client, email="packs_host@example.com")

    # FREE host gets +0% bonus
    free_resp = await async_client.get(
        "/api/v1/credit-packs",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert free_resp.status_code == 200
    free_body = free_resp.json()
    assert free_body["planCode"] == "FREE"
    assert free_body["topupBonusPct"] == 0
    assert free_body["packs"][0]["totalCredits"] == "1000.00"

    # Upgrade host to PRO (+5% bonus)
    plan_repo = PlanRepository(session=db_session)
    pro_plan = await plan_repo.get_plan_by_code("PRO")
    sub = await plan_repo.get_subscription_by_host_id(user_id)
    assert pro_plan is not None and sub is not None
    sub.plan_id = pro_plan.id
    await db_session.commit()

    pro_resp = await async_client.get(
        "/api/v1/credit-packs",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert pro_resp.status_code == 200
    pro_body = pro_resp.json()
    assert pro_body["planCode"] == "PRO"
    assert pro_body["topupBonusPct"] == 5
    assert pro_body["packs"][0]["bonusCredits"] == "50.00"
    assert pro_body["packs"][0]["totalCredits"] == "1050.00"
    assert isinstance(sub, Subscription)
