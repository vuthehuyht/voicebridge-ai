"""Integration tests for /api/v1/wallets/* endpoints (EP03-S1, S2, S4, S5)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.integrations.stripe import (
    MockStripeClient,
    UnconfiguredStripeClient,
    get_stripe_client,
    set_stripe_client,
)
from app.models.room import Room, UsageLedger
from app.models.wallet import PaymentTransaction, PromoCode
from app.repositories.plan_repository import PlanRepository
from app.repositories.wallet_repository import WalletRepository


async def _register_and_login(async_client: AsyncClient, email: str) -> tuple[str, str]:
    reg = await async_client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "Password123!",
            "confirmPassword": "Password123!",
            "fullName": "Wallet Host",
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


async def _upgrade_host_plan(db_session: AsyncSession, host_id: str, plan_code: str) -> None:
    plan_repo = PlanRepository(session=db_session)
    plan = await plan_repo.get_plan_by_code(plan_code)
    sub = await plan_repo.get_subscription_by_host_id(host_id)
    assert plan is not None and sub is not None
    sub.plan_id = plan.id
    sub.status = "ACTIVE"
    sub.payment_provider = "STRIPE"
    sub.current_period_start = datetime.now(UTC)
    sub.current_period_end = datetime.now(UTC) + timedelta(days=30)
    await db_session.commit()


async def test_wallet_get_and_settings_entitlement_gating(
    async_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    token, host_id = await _register_and_login(async_client, "wallet_settings@example.com")
    headers = {"Authorization": f"Bearer {token}"}

    # Initial 3-bucket wallet has 200 Cr in promo bucket
    res = await async_client.get("/api/v1/wallets/me", headers=headers)
    assert res.status_code == 200
    data = res.json()
    assert Decimal(data["promoCredits"]) == Decimal("200.00")
    assert Decimal(data["totalCredits"]) == Decimal("200.00")

    # FREE host cannot toggle autoDegradeTts -> 403 UPGRADE_REQUIRED
    patch_free = await async_client.patch(
        "/api/v1/wallets/me/settings",
        json={"autoDegradeTts": False},
        headers=headers,
    )
    assert patch_free.status_code == 403
    assert patch_free.json()["error"]["code"] == "UPGRADE_REQUIRED"

    # PRO host can toggle autoDegradeTts -> 200 OK
    pro_token, pro_host_id = await _register_and_login(async_client, "wallet_pro_set@example.com")
    await _upgrade_host_plan(db_session, pro_host_id, "PRO")
    patch_pro = await async_client.patch(
        "/api/v1/wallets/me/settings",
        json={"autoDegradeTts": False},
        headers={"Authorization": f"Bearer {pro_token}"},
    )
    assert patch_pro.status_code == 200
    assert patch_pro.json()["autoDegradeTts"] is False


async def test_promo_redeem_and_history_endpoints(
    async_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    token, host_id = await _register_and_login(async_client, "wallet_promo@example.com")
    headers = {"Authorization": f"Bearer {token}"}

    promo = PromoCode(
        code="LAUNCH500",
        credit_amount=Decimal("500.00"),
        max_redemptions=10,
        redemptions_count=0,
        expires_at=datetime.now(UTC) + timedelta(days=15),
        is_active=True,
    )
    db_session.add(promo)
    await db_session.commit()

    redeem = await async_client.post(
        "/api/v1/wallets/promo-redeem",
        json={"code": "launch500"},
        headers=headers,
    )
    assert redeem.status_code == 200
    body = redeem.json()
    assert body["code"] == "LAUNCH500"
    assert Decimal(body["creditsGranted"]) == Decimal("500.00")
    assert Decimal(body["wallet"]["promoCredits"]) == Decimal("700.00")

    # Duplicate redemption blocked with 409
    dup = await async_client.post(
        "/api/v1/wallets/promo-redeem",
        json={"code": "LAUNCH500"},
        headers=headers,
    )
    assert dup.status_code == 409

    # Top-up history includes welcome + promo transactions
    topup_hist = await async_client.get("/api/v1/wallets/me/topup-history", headers=headers)
    assert topup_hist.status_code == 200
    hist_body = topup_hist.json()
    assert hist_body["total"] >= 1
    assert any(item["type"] == "PROMO_CREDIT" for item in hist_body["items"])

    # Usage history (credit_ledger) includes GRANT_PROMO
    usage_hist = await async_client.get(
        "/api/v1/wallets/me/usage-history?eventType=GRANT_PROMO", headers=headers
    )
    assert usage_hist.status_code == 200
    usage_body = usage_hist.json()
    assert usage_body["total"] >= 1
    assert usage_body["items"][0]["eventType"] == "GRANT_PROMO"


async def test_session_breakdown_json_csv_and_receipt_pdf(
    async_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    token, host_id = await _register_and_login(async_client, "wallet_breakdown@example.com")
    headers = {"Authorization": f"Bearer {token}"}

    # Seed room + per-interval usage ledger
    room = Room(
        id="room_bd_1",
        host_id=host_id,
        title="Q4 Townhall",
        mode="BROADCAST",
        host_token_hash="hash_123",
    )
    now = datetime.now(UTC)
    ledger_row = UsageLedger(
        room_id=room.id,
        interval_index=1,
        start_time=now - timedelta(seconds=15),
        end_time=now,
        duration_seconds=Decimal("15.00"),
        listener_seconds=150,
        audio_seconds=Decimal("15.00"),
        stt_cost=Decimal("0.013750"),
        mt_character_count=200,
        mt_cost=Decimal("0.007000"),
        tts_character_count=100,
        tts_cost=Decimal("0.004000"),
        fanout_event_count=10,
        fanout_cost=Decimal("0.001250"),
        total_cost=Decimal("0.026000"),
        credits_deducted=Decimal("2.60"),
        deducted_breakdown={"promo": "2.60", "plan": "0.00", "topup": "0.00"},
    )
    tx = PaymentTransaction(
        host_id=host_id,
        transaction_id="tx_receipt_001",
        type="TOP_UP",
        provider="STRIPE",
        amount=Decimal("1000.00"),
        credits_granted=Decimal("1000.00"),
        bonus_credits=Decimal("0.00"),
        bucket="TOPUP",
        status="SUCCEEDED",
        metadata_json={"amountUsd": "10.00", "packCode": "PACK_S"},
        completed_at=now,
    )
    db_session.add_all([room, ledger_row, tx])
    await db_session.commit()
    await db_session.refresh(tx)

    # JSON breakdown
    bd_resp = await async_client.get(
        f"/api/v1/wallets/me/sessions/{room.id}/breakdown", headers=headers
    )
    assert bd_resp.status_code == 200
    bd = bd_resp.json()
    assert bd["roomId"] == room.id
    assert Decimal(bd["totalCredits"]) == Decimal("2.60")
    assert len(bd["intervals"]) == 1

    # CSV breakdown
    csv_resp = await async_client.get(
        f"/api/v1/wallets/me/sessions/{room.id}/breakdown?format=csv", headers=headers
    )
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.headers["content-type"]
    assert "interval_index" in csv_resp.text

    # Standard receipt PDF works on FREE
    pdf_resp = await async_client.get(
        f"/api/v1/wallets/transactions/{tx.id}/receipt", headers=headers
    )
    assert pdf_resp.status_code == 200
    assert pdf_resp.headers["content-type"] == "application/pdf"
    assert pdf_resp.content.startswith(b"%PDF-")

    # Explicit ?vat=true on FREE is gated with 403 UPGRADE_REQUIRED
    vat_free = await async_client.get(
        f"/api/v1/wallets/transactions/{tx.id}/receipt?vat=true", headers=headers
    )
    assert vat_free.status_code == 403


async def test_stripe_topup_saved_cards_and_auto_topup_business_flow(
    async_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    token, host_id = await _register_and_login(async_client, "wallet_business@example.com")
    headers = {"Authorization": f"Bearer {token}"}

    # Upgrade to BUSINESS before touching entitlement cache
    await _upgrade_host_plan(db_session, host_id, "BUSINESS")

    # 1. Create Stripe Top-up Checkout for PACK_S (+10% BUSINESS bonus -> 1100 Cr)
    topup_resp = await async_client.post(
        "/api/v1/wallets/topup",
        json={"packCode": "PACK_S", "provider": "STRIPE"},
        headers=headers,
    )
    assert topup_resp.status_code == 201
    topup_body = topup_resp.json()
    assert Decimal(topup_body["amountUsd"]) == Decimal("10.00")
    assert Decimal(topup_body["bonusCredits"]) == Decimal("100.00")
    assert Decimal(topup_body["creditsGranted"]) == Decimal("1100.00")
    assert "mock_stripe=1" in topup_body["checkoutUrl"]

    # 2. Enabling auto-topup without a saved card returns 400
    no_card = await async_client.put(
        "/api/v1/wallets/auto-topup",
        json={"enabled": True, "thresholdCredits": "500.00", "packCode": "PACK_S"},
        headers=headers,
    )
    assert no_card.status_code == 400

    # 3. Create SetupIntent -> register & confirm card -> list cards
    si_resp = await async_client.post(
        "/api/v1/wallets/me/payment-methods/setup-intent", headers=headers
    )
    assert si_resp.status_code == 201
    customer_id = si_resp.json()["customerId"]

    stripe_client = get_stripe_client()
    assert isinstance(stripe_client, MockStripeClient)
    pm = stripe_client.register_mock_card(customer_id, brand="visa", last4="4242")

    confirm_resp = await async_client.post(
        "/api/v1/wallets/me/payment-methods/confirm",
        json={"paymentMethodId": pm.id},
        headers=headers,
    )
    assert confirm_resp.status_code == 200
    assert confirm_resp.json()["isDefault"] is True

    list_resp = await async_client.get("/api/v1/wallets/me/payment-methods", headers=headers)
    assert list_resp.status_code == 200
    assert len(list_resp.json()["items"]) == 1

    # 4. Enable Auto Top-up -> succeeds
    enable_resp = await async_client.put(
        "/api/v1/wallets/auto-topup",
        json={"enabled": True, "thresholdCredits": "500.00", "packCode": "PACK_M"},
        headers=headers,
    )
    assert enable_resp.status_code == 200
    assert enable_resp.json()["autoTopupEnabled"] is True
    assert enable_resp.json()["autoTopupPackCode"] == "PACK_M"

    # 5. Deleting default card auto-disables Auto Top-up
    del_resp = await async_client.delete(
        f"/api/v1/wallets/me/payment-methods/{pm.id}", headers=headers
    )
    assert del_resp.status_code == 204

    wallet = await WalletRepository(session=db_session).get_by_host_id(host_id)
    assert wallet is not None
    assert wallet.default_payment_method_id is None
    assert wallet.auto_topup_enabled is False


async def test_topup_returns_503_when_stripe_is_not_configured(
    async_client: AsyncClient,
) -> None:
    token, _ = await _register_and_login(async_client, "wallet_nostripe@example.com")
    set_stripe_client(UnconfiguredStripeClient())

    resp = await async_client.post(
        "/api/v1/wallets/topup",
        json={"packCode": "PACK_S", "provider": "STRIPE"},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert resp.status_code == 503
    body = resp.json()
    assert body["error"]["code"] == "SERVICE_UNAVAILABLE"
    assert body["error"]["message"] == "Payment provider is not configured"


async def test_wallet_vietqr_topup_and_status_polling(async_client: AsyncClient) -> None:
    token, _ = await _register_and_login(async_client, "wallet_vietqr@example.com")
    headers = {"Authorization": f"Bearer {token}"}

    resp = await async_client.post(
        "/api/v1/wallets/topup",
        json={"packCode": "PACK_S", "provider": "VIETQR"},
        headers=headers,
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["provider"] == "VIETQR"
    assert body["txCode"].startswith("TR")

    poll = await async_client.get(
        f"/api/v1/wallets/transactions/{body['txCode']}",
        headers=headers,
    )
    assert poll.status_code == 200
    assert poll.json()["status"] == "PENDING"

    # Other host cannot read someone else's transaction
    other_token, _ = await _register_and_login(async_client, "wallet_vietqr_other@example.com")
    other_poll = await async_client.get(
        f"/api/v1/wallets/transactions/{body['txCode']}",
        headers={"Authorization": f"Bearer {other_token}"},
    )
    assert other_poll.status_code == 404


async def test_wallet_promo_preview_and_vietqr_rejects_stripe_promo(
    async_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    from app.models.wallet import PromoCode

    token, _ = await _register_and_login(async_client, "wallet_stripe_promo@example.com")
    headers = {"Authorization": f"Bearer {token}"}

    promo = PromoCode(
        code="API25",
        promo_type="STRIPE_DISCOUNT",
        credit_amount=Decimal("0.00"),
        discount_type="PERCENT",
        discount_value=Decimal("25.00"),
        applies_to="BOTH",
        duration="once",
        stripe_coupon_id="cpn_api25",
        stripe_promotion_code_id="promo_api25",
        max_redemptions=10,
        redemptions_count=0,
        is_active=True,
    )
    db_session.add(promo)
    await db_session.commit()

    preview_resp = await async_client.post(
        "/api/v1/wallets/promo-preview",
        json={"code": "api25", "itemType": "TOPUP"},
        headers=headers,
    )
    assert preview_resp.status_code == 200
    preview_body = preview_resp.json()
    assert preview_body["code"] == "API25"
    assert preview_body["itemType"] == "TOPUP"
    pack_s = next(item for item in preview_body["items"] if item["itemCode"] == "PACK_S")
    assert pack_s["eligible"] is True
    assert Decimal(pack_s["discountAmountUsd"]) > Decimal("0")

    # Cannot redeem STRIPE_DISCOUNT code in wallet credit redeem endpoint
    redeem_resp = await async_client.post(
        "/api/v1/wallets/promo-redeem",
        json={"code": "API25"},
        headers=headers,
    )
    assert redeem_resp.status_code == 422
    assert redeem_resp.json()["error"]["code"] == "PROMO_CODE_TYPE_MISMATCH"

    # Cannot apply STRIPE_DISCOUNT code to VIETQR checkout
    vietqr_resp = await async_client.post(
        "/api/v1/wallets/topup",
        json={"packCode": "PACK_S", "provider": "VIETQR", "promoCode": "API25"},
        headers=headers,
    )
    assert vietqr_resp.status_code == 422
    assert vietqr_resp.json()["error"]["code"] == "PROMO_CODE_NOT_APPLICABLE"


async def test_wallet_promo_preview_rate_limited_returns_429_with_retry_after(
    async_client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.services import payment_service as payment_service_module
    from app.services.payment_service import PROMO_CODE_CHECK_LIMIT_PER_MINUTE

    # Pin the clock mid-minute so the loop cannot straddle a window boundary and reset.
    frozen = datetime.now(UTC).replace(second=30, microsecond=0)

    class _FrozenDatetime(datetime):
        @classmethod
        def now(cls, tz: object = None) -> datetime:  # type: ignore[override]
            return frozen

    monkeypatch.setattr(payment_service_module, "datetime", _FrozenDatetime)

    token, _ = await _register_and_login(async_client, "promo_rl_api@example.com")
    headers = {"Authorization": f"Bearer {token}"}

    for attempt in range(PROMO_CODE_CHECK_LIMIT_PER_MINUTE):
        probe = await async_client.post(
            "/api/v1/wallets/promo-preview",
            json={"code": f"GUESS{attempt}", "itemType": "TOPUP"},
            headers=headers,
        )
        assert probe.json()["error"]["code"] == "INVALID_OR_EXPIRED_PROMO_CODE"

    limited = await async_client.post(
        "/api/v1/wallets/promo-preview",
        json={"code": "GUESSMORE", "itemType": "TOPUP"},
        headers=headers,
    )
    assert limited.status_code == 429
    error = limited.json()["error"]
    assert error["code"] == "PROMO_PREVIEW_RATE_LIMITED"
    assert error["details"]["retryAfter"] == 30


async def test_cancel_checkout_endpoint_releases_promo_slot(
    async_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    from app.models.wallet import PromoCode

    token, _ = await _register_and_login(async_client, "wallet_cancel_a@example.com")
    other_token, _ = await _register_and_login(async_client, "wallet_cancel_b@example.com")
    headers = {"Authorization": f"Bearer {token}"}
    other_headers = {"Authorization": f"Bearer {other_token}"}
    db_session.add(
        PromoCode(
            code="ONESHOT",
            promo_type="STRIPE_DISCOUNT",
            credit_amount=Decimal("0.00"),
            discount_type="PERCENT",
            discount_value=Decimal("10.00"),
            applies_to="TOPUP",
            duration="once",
            stripe_coupon_id="cpn_oneshot",
            stripe_promotion_code_id="promo_oneshot",
            max_redemptions=1,
            redemptions_count=0,
            is_active=True,
        )
    )
    await db_session.commit()
    checkout_body = {"packCode": "PACK_S", "provider": "STRIPE", "promoCode": "ONESHOT"}

    first = await async_client.post("/api/v1/wallets/topup", json=checkout_body, headers=headers)
    assert first.status_code == 201
    tx_id = first.json()["transactionId"]
    # The single slot is held by host A's open checkout.
    blocked = await async_client.post(
        "/api/v1/wallets/topup", json=checkout_body, headers=other_headers
    )
    assert blocked.status_code >= 400

    foreign = await async_client.post(
        f"/api/v1/wallets/transactions/{tx_id}/cancel-checkout", headers=other_headers
    )
    assert foreign.status_code == 404
    assert foreign.json()["error"]["code"] == "PAYMENT_TRANSACTION_NOT_FOUND"
    missing = await async_client.post(
        "/api/v1/wallets/transactions/tx_missing/cancel-checkout", headers=headers
    )
    assert missing.status_code == 404

    cancelled = await async_client.post(
        f"/api/v1/wallets/transactions/{tx_id}/cancel-checkout", headers=headers
    )
    assert cancelled.status_code == 200
    assert cancelled.json() == {"transactionId": tx_id, "status": "CANCELLED"}

    released = await async_client.post(
        "/api/v1/wallets/topup", json=checkout_body, headers=other_headers
    )
    assert released.status_code == 201
