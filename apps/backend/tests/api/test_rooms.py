"""Integration API tests for Rooms Router (/api/v1/rooms* — EP04-S2..S4)."""

from decimal import Decimal

from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import create_access_token
from app.models.plan import Subscription
from app.models.user import User
from app.models.wallet import Wallet
from app.repositories.plan_repository import PlanRepository


async def _create_authed_host(
    db_session: AsyncSession,
    *,
    host_id: str,
    plan_code: str = "PRO",
    credits: Decimal = Decimal("1000.00"),
) -> dict[str, str]:
    plan_repo = PlanRepository(db_session)
    await plan_repo.seed_default_catalog()
    plan = await plan_repo.get_plan_by_code(plan_code)
    assert plan is not None

    db_session.add(User(id=host_id, email=f"{host_id}@example.com", role="HOST", status="ACTIVE"))
    await db_session.flush()
    db_session.add(
        Subscription(
            host_id=host_id,
            plan_id=plan.id,
            status="ACTIVE",
            payment_provider="SYSTEM",
            cancel_at_period_end=False,
        )
    )
    db_session.add(
        Wallet(
            host_id=host_id,
            promo_credits=credits,
            plan_credits=Decimal("0.00"),
            topup_credits=Decimal("0.00"),
        )
    )
    await db_session.commit()

    token = create_access_token(subject=host_id, claims={"role": "HOST"})
    return {"Authorization": f"Bearer {token}"}


async def test_rooms_full_e2e_lifecycle_api(
    async_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    headers = await _create_authed_host(db_session, host_id="api-room-host-1", plan_code="BUSINESS")

    # 1. Create room (IDLE Mic Check Lobby)
    create_res = await async_client.post(
        "/api/v1/rooms",
        json={
            "title": "Global Townhall",
            "mode": "BROADCAST",
            "sourceLang": "vi-VN",
            "targetLangs": ["en-US", "ja-JP"],
            "passcode": "4321",
            "allowListenerDownload": True,
        },
        headers=headers,
    )
    assert create_res.status_code == 201
    room = create_res.json()
    room_id = room["roomId"]
    room_code = room["roomCode"]
    assert room["status"] == "IDLE"
    assert room["hasPasscode"] is True
    assert room["allowListenerDownload"] is True

    # 2. List host rooms
    list_res = await async_client.get("/api/v1/rooms?status=IDLE", headers=headers)
    assert list_res.status_code == 200
    assert list_res.json()["total"] == 1
    assert list_res.json()["items"][0]["roomId"] == room_id

    # 3. Generate QR code SVG
    qr_res = await async_client.get(f"/api/v1/rooms/{room_id}/qr?format=svg", headers=headers)
    assert qr_res.status_code == 200
    assert "image/svg+xml" in qr_res.headers["content-type"]
    assert b"<svg" in qr_res.content

    # 4. Public check room code
    check_res = await async_client.get(f"/api/v1/rooms/check/{room_code}")
    assert check_res.status_code == 200
    assert check_res.json()["requiresPasscode"] is True

    # 5. Guest join with passcode -> receives Ephemeral JWT
    join_res = await async_client.post(
        "/api/v1/rooms/join",
        json={
            "roomCode": room_code,
            "passcode": "4321",
            "displayName": "Guest Linh",
            "preferredLang": "ja-JP",
        },
    )
    assert join_res.status_code == 200
    join_data = join_res.json()
    listener_headers = {"Authorization": f"Bearer {join_data['ephemeralToken']}"}

    # 6. Listener inspects room detail and sends heartbeat
    detail_listener = await async_client.get(f"/api/v1/rooms/{room_id}", headers=listener_headers)
    assert detail_listener.status_code == 200
    assert detail_listener.json()["activeListeners"] == 1

    hb_res = await async_client.post(
        f"/api/v1/rooms/{room_id}/heartbeat",
        json={"preferredLang": "ja-JP", "ttsEnabled": True},
        headers=listener_headers,
    )
    assert hb_res.status_code == 200
    assert hb_res.json()["activeListeners"] == 1

    # 7. Hot-config languages & permissions
    lang_res = await async_client.patch(
        f"/api/v1/rooms/{room_id}/languages",
        json={"targetLangs": ["en-US", "ja-JP", "ko-KR"]},
        headers=headers,
    )
    assert lang_res.status_code == 200
    assert lang_res.json()["targetLangs"] == ["en-US", "ja-JP", "ko-KR"]

    perm_res = await async_client.patch(
        f"/api/v1/rooms/{room_id}/permissions",
        json={"allowListenerDownload": False},
        headers=headers,
    )
    assert perm_res.status_code == 200
    assert perm_res.json()["allowListenerDownload"] is False

    # 8. State transitions: START -> PAUSE -> RESUME -> END_ROOM
    for action, expected in [
        ("START", "ACTIVE"),
        ("PAUSE", "PAUSED"),
        ("RESUME", "ACTIVE"),
        ("END_ROOM", "ENDED"),
    ]:
        st_res = await async_client.post(
            f"/api/v1/rooms/{room_id}/state",
            json={"action": action},
            headers=headers,
        )
        assert st_res.status_code == 200
        assert st_res.json()["status"] == expected


async def test_rooms_api_entitlement_and_balance_guards(
    async_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    free_headers = await _create_authed_host(
        db_session, host_id="api-room-free", plan_code="FREE", credits=Decimal("200.00")
    )
    # FREE cannot create BROADCAST -> 403 UPGRADE_REQUIRED
    res_403 = await async_client.post(
        "/api/v1/rooms",
        json={
            "title": "Blocked",
            "mode": "BROADCAST",
            "sourceLang": "vi-VN",
            "targetLangs": ["en-US"],
        },
        headers=free_headers,
    )
    assert res_403.status_code == 403
    assert res_403.json()["error"]["code"] == "UPGRADE_REQUIRED"

    # Low balance host -> 402 INSUFFICIENT_FUNDS
    low_headers = await _create_authed_host(
        db_session, host_id="api-room-low", plan_code="PRO", credits=Decimal("5.00")
    )
    res_402 = await async_client.post(
        "/api/v1/rooms",
        json={
            "title": "Broke Room",
            "mode": "BROADCAST",
            "sourceLang": "vi-VN",
            "targetLangs": ["en-US"],
        },
        headers=low_headers,
    )
    assert res_402.status_code == 402
    assert res_402.json()["error"]["code"] == "INSUFFICIENT_FUNDS"
