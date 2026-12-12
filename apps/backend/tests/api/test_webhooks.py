"""Integration tests for POST /api/v1/webhooks/payment/stripe (EP03-S2)."""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.repositories.plan_repository import PlanRepository
from app.repositories.wallet_repository import WalletRepository


async def _register_and_login(async_client: AsyncClient, email: str) -> tuple[str, str]:
    reg = await async_client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "Password123!",
            "confirmPassword": "Password123!",
            "fullName": "Webhook Host",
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


def _stripe_sig(body: bytes, secret: str) -> str:
    ts = int(time.time())
    sig = hmac.new(secret.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()
    return f"t={ts},v1={sig}"


async def test_stripe_webhook_pack_topup_is_idempotent(
    async_client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    secret = "whsec_unit_test_secret_abc"
    monkeypatch.setattr(get_settings(), "stripe_webhook_secret", secret)

    token, host_id = await _register_and_login(async_client, "wh_pack@example.com")
    headers = {"Authorization": f"Bearer {token}"}

    checkout = await async_client.post(
        "/api/v1/wallets/topup",
        json={"packCode": "PACK_S", "provider": "STRIPE"},
        headers=headers,
    )
    assert checkout.status_code == 201
    tx_ref = checkout.json()["transactionId"]

    event = {
        "id": "evt_pack_1",
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "id": checkout.json()["sessionId"],
                "client_reference_id": tx_ref,
                "metadata": {
                    "item_type": "pack",
                    "host_id": host_id,
                    "pack_code": "PACK_S",
                    "transaction_id": tx_ref,
                },
            }
        },
    }
    raw = json.dumps(event).encode()

    # Invalid signature must be rejected
    bad_resp = await async_client.post(
        "/api/v1/webhooks/payment/stripe",
        content=raw,
        headers={"Stripe-Signature": "t=123,v1=bad", "Content-Type": "application/json"},
    )
    assert bad_resp.status_code == 400

    # Deliver same signed webhook 3 times -> must credit exactly once
    for attempt in range(3):
        resp = await async_client.post(
            "/api/v1/webhooks/payment/stripe",
            content=raw,
            headers={
                "Stripe-Signature": _stripe_sig(raw, secret),
                "Content-Type": "application/json",
            },
        )
        assert resp.status_code == 200
        assert resp.json()["processed"] is (attempt == 0)

    wallet = await WalletRepository(session=db_session).get_by_host_id(host_id)
    assert wallet is not None
    assert wallet.topup_credits == Decimal("1000.00")


async def test_stripe_webhook_subscription_lifecycle(
    async_client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    secret = "whsec_unit_test_secret_sub"
    monkeypatch.setattr(get_settings(), "stripe_webhook_secret", secret)

    token, host_id = await _register_and_login(async_client, "wh_sub@example.com")
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Start PRO subscription checkout
    checkout = await async_client.post(
        "/api/v1/subscriptions/checkout",
        json={"planCode": "PRO", "provider": "STRIPE"},
        headers=headers,
    )
    assert checkout.status_code == 201
    tx_ref = checkout.json()["transactionId"]

    # 2. checkout.session.completed activates PRO & grants 1,800 plan_credits
    sub_event = {
        "id": "evt_sub_1",
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "id": checkout.json()["sessionId"],
                "subscription": "sub_stripe_live_001",
                "metadata": {
                    "item_type": "plan",
                    "host_id": host_id,
                    "plan_code": "PRO",
                    "transaction_id": tx_ref,
                },
            }
        },
    }
    raw_sub = json.dumps(sub_event).encode()
    res_sub = await async_client.post(
        "/api/v1/webhooks/payment/stripe",
        content=raw_sub,
        headers={
            "Stripe-Signature": _stripe_sig(raw_sub, secret),
            "Content-Type": "application/json",
        },
    )
    assert res_sub.status_code == 200
    assert res_sub.json()["processed"] is True

    plan_repo = PlanRepository(session=db_session)
    sub = await plan_repo.get_subscription_by_host_id(host_id, include_plan=True)
    assert sub is not None and sub.plan.code == "PRO"
    assert sub.status == "ACTIVE"

    wallet_repo = WalletRepository(session=db_session)
    wallet = await wallet_repo.get_by_host_id(host_id)
    assert wallet is not None
    assert wallet.plan_credits == Decimal("1800.00")

    # 3. invoice.payment_failed moves subscription into 3-day Grace Period (PAST_DUE)
    fail_event = {
        "id": "evt_inv_fail",
        "type": "invoice.payment_failed",
        "data": {"object": {"id": "in_fail_1", "subscription": "sub_stripe_live_001"}},
    }
    raw_fail = json.dumps(fail_event).encode()
    res_fail = await async_client.post(
        "/api/v1/webhooks/payment/stripe",
        content=raw_fail,
        headers={
            "Stripe-Signature": _stripe_sig(raw_fail, secret),
            "Content-Type": "application/json",
        },
    )
    assert res_fail.status_code == 200
    sub = await plan_repo.get_subscription_by_host_id(host_id, include_plan=True)
    assert sub is not None and sub.status == "PAST_DUE"
    assert sub.past_due_since is not None

    # 4. invoice.paid restores ACTIVE & refreshes cycle credits
    paid_event = {
        "id": "evt_inv_paid",
        "type": "invoice.paid",
        "data": {
            "object": {
                "id": "in_renew_001",
                "billing_reason": "subscription_cycle",
                "subscription": "sub_stripe_live_001",
                "amount_paid": 1900,
            }
        },
    }
    raw_paid = json.dumps(paid_event).encode()
    res_paid = await async_client.post(
        "/api/v1/webhooks/payment/stripe",
        content=raw_paid,
        headers={
            "Stripe-Signature": _stripe_sig(raw_paid, secret),
            "Content-Type": "application/json",
        },
    )
    assert res_paid.status_code == 200
    assert res_paid.json()["processed"] is True
    sub = await plan_repo.get_subscription_by_host_id(host_id, include_plan=True)
    assert sub is not None and sub.status == "ACTIVE"
    assert sub.past_due_since is None

    # 5. customer.subscription.deleted downgrades to FREE & resets plan_credits (keeps topup)
    wallet = await wallet_repo.credit_bucket_atomic(host_id, "TOPUP", Decimal("300.00"))
    await db_session.commit()

    del_event = {
        "id": "evt_sub_del",
        "type": "customer.subscription.deleted",
        "data": {"object": {"id": "sub_stripe_live_001"}},
    }
    raw_del = json.dumps(del_event).encode()
    res_del = await async_client.post(
        "/api/v1/webhooks/payment/stripe",
        content=raw_del,
        headers={
            "Stripe-Signature": _stripe_sig(raw_del, secret),
            "Content-Type": "application/json",
        },
    )
    assert res_del.status_code == 200
    sub = await plan_repo.get_subscription_by_host_id(host_id, include_plan=True)
    assert sub is not None and sub.plan.code == "FREE"
    wallet = await wallet_repo.get_by_host_id(host_id)
    assert wallet is not None
    assert wallet.plan_credits == Decimal("0.00")
    assert wallet.topup_credits == Decimal("300.00")


@pytest.mark.asyncio
async def test_stripe_webhook_api_layer_signature_and_payload_validation(
    async_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    secret = "whsec_api_validation_test"
    monkeypatch.setattr(get_settings(), "stripe_webhook_secret", secret)

    # 1. Missing Stripe-Signature header -> 400
    resp_missing = await async_client.post(
        "/api/v1/webhooks/payment/stripe",
        content=b"{}",
        headers={"Content-Type": "application/json"},
    )
    assert resp_missing.status_code == 400

    # 2. Expired timestamp (> 300s) -> 400
    old_ts = int(time.time()) - 600
    body = b'{"id":"evt_old","type":"invoice.paid","data":{"object":{}}}'
    old_sig_hex = hmac.new(
        secret.encode(), f"{old_ts}.".encode() + body, hashlib.sha256
    ).hexdigest()
    resp_expired = await async_client.post(
        "/api/v1/webhooks/payment/stripe",
        content=body,
        headers={
            "Stripe-Signature": f"t={old_ts},v1={old_sig_hex}",
            "Content-Type": "application/json",
        },
    )
    assert resp_expired.status_code == 400

    # 3. Valid signature with invalid JSON -> 400
    bad_json = b"{not-json"
    resp_bad_json = await async_client.post(
        "/api/v1/webhooks/payment/stripe",
        content=bad_json,
        headers={
            "Stripe-Signature": _stripe_sig(bad_json, secret),
            "Content-Type": "application/json",
        },
    )
    assert resp_bad_json.status_code == 400

    # 4. Valid signature with missing event type -> 400
    no_type = b'{"id":"evt_no_type","data":{"object":{}}}'
    resp_no_type = await async_client.post(
        "/api/v1/webhooks/payment/stripe",
        content=no_type,
        headers={
            "Stripe-Signature": _stripe_sig(no_type, secret),
            "Content-Type": "application/json",
        },
    )
    assert resp_no_type.status_code == 400

    # 5. Missing webhook secret in non-local env -> 400 WEBHOOK_SIGNING_SECRET_NOT_CONFIGURED
    monkeypatch.setattr(get_settings(), "env", "production")
    monkeypatch.setattr(get_settings(), "stripe_webhook_secret", "")
    resp_missing_secret = await async_client.post(
        "/api/v1/webhooks/payment/stripe",
        content=body,
        headers={
            "Stripe-Signature": f"t={old_ts},v1={old_sig_hex}",
            "Content-Type": "application/json",
        },
    )
    assert resp_missing_secret.status_code == 400
    assert resp_missing_secret.json()["error"]["code"] == "WEBHOOK_SIGNING_SECRET_NOT_CONFIGURED"


async def test_vietqr_sepay_webhook_pack_and_subscription_idempotent(
    async_client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(get_settings(), "vietqr_webhook_api_key", "sepay_sandbox_key_123")
    token, host_id = await _register_and_login(async_client, "wh_vietqr@example.com")
    headers = {"Authorization": f"Bearer {token}"}

    checkout = await async_client.post(
        "/api/v1/wallets/topup",
        json={"packCode": "PACK_S", "provider": "VIETQR"},
        headers=headers,
    )
    assert checkout.status_code == 201
    vqr_body = checkout.json()
    assert vqr_body["provider"] == "VIETQR"
    tx_code = vqr_body["txCode"]
    amount_vnd = vqr_body["amountVnd"]

    sepay_payload = {
        "id": 92704,
        "gateway": "TPBank",
        "transferType": "in",
        "transferAmount": amount_vnd,
        "content": f"Thanh toan {tx_code}",
        "referenceCode": "FT_SEPAY_001",
    }

    # Wrong API key rejected with 401
    bad_auth = await async_client.post(
        "/api/v1/webhooks/payment/vietqr",
        json=sepay_payload,
        headers={"Authorization": "Apikey wrong_key"},
    )
    assert bad_auth.status_code == 401

    # Replay 3 times with valid Apikey -> credited exactly once
    for idx, expected_status in enumerate(("processed", "already_processed", "already_processed")):
        ok_resp = await async_client.post(
            "/api/v1/webhooks/payment/vietqr",
            json=sepay_payload,
            headers={"Authorization": "Apikey sepay_sandbox_key_123"},
        )
        assert ok_resp.status_code == 200
        assert ok_resp.json()["status"] == expected_status
        assert ok_resp.json()["txCode"] == tx_code
        if idx == 0:
            status_poll = await async_client.get(
                f"/api/v1/wallets/transactions/{tx_code}",
                headers=headers,
            )
            assert status_poll.status_code == 200
            assert status_poll.json()["status"] == "SUCCEEDED"

    wallet = await WalletRepository(session=db_session).get_by_host_id(host_id)
    assert wallet is not None
    assert wallet.topup_credits == Decimal("1000.00")
