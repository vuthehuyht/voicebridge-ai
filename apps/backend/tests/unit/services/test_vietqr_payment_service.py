"""Unit tests for VietQRPaymentService (EP03-S3)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import AsyncMock

import fakeredis.aioredis
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import (
    FreePlanCheckoutNotAllowedException,
    PlanDowngradeRequiresScheduleException,
    ServiceUnavailableException,
)
from app.integrations.stripe import MockStripeClient
from app.models.plan import CreditPack, Plan, Subscription
from app.models.user import User
from app.models.wallet import Wallet
from app.repositories.admin_repository import AdminRepository
from app.repositories.plan_repository import PlanRepository
from app.repositories.user_repository import UserRepository
from app.repositories.wallet_repository import WalletRepository
from app.schemas.requests.wallet import SubscriptionCheckoutRequest, WalletTopupRequest
from app.services.entitlement_guard import EntitlementGuard
from app.services.vietqr_payment_service import VietQRPaymentService
from app.services.wallet_service import WalletService


async def _seed_host_and_catalog(
    db_session: AsyncSession,
    *,
    host_id: str,
    email: str,
    plan_code: str = "FREE",
    payment_provider: str = "SYSTEM",
    external_sub_id: str | None = None,
) -> tuple[User, dict[str, Plan], CreditPack]:
    plans_data = [
        ("FREE", "Free", Decimal("0.00"), Decimal("0.00"), 0, 0),
        ("PRO", "Pro", Decimal("19.00"), Decimal("2000.00"), 5, 1),
        ("BUSINESS", "Business", Decimal("59.00"), Decimal("8000.00"), 10, 2),
    ]
    plans: dict[str, Plan] = {}
    for code, name, price, credits, bonus_pct, sort_order in plans_data:
        plan = (await PlanRepository(db_session).get_plan_by_code(code))
        if plan is None:
            plan = Plan(
                code=code,
                name=name,
                price_usd=price,
                monthly_credits=credits,
                topup_bonus_pct=bonus_pct,
                entitlements={},
                is_active=True,
                sort_order=sort_order,
            )
            db_session.add(plan)
            await db_session.flush()
        plans[code] = plan

    pack = await PlanRepository(db_session).get_credit_pack_by_code("PACK_S")
    if pack is None:
        pack = CreditPack(
            code="PACK_S",
            name="Starter Pack",
            price_usd=Decimal("10.00"),
            base_credits=Decimal("1000.00"),
            is_active=True,
            sort_order=1,
        )
        db_session.add(pack)
        await db_session.flush()

    user = User(
        id=host_id,
        email=email,
        role="HOST",
        status="ACTIVE",
    )
    db_session.add(user)
    db_session.add(Wallet(host_id=host_id))
    db_session.add(
        Subscription(
            host_id=host_id,
            plan_id=plans[plan_code].id,
            status="ACTIVE",
            payment_provider=payment_provider,
            external_subscription_id=external_sub_id,
            current_period_start=datetime.now(UTC) - timedelta(days=5),
            current_period_end=datetime.now(UTC) + timedelta(days=25),
        )
    )
    await db_session.commit()
    return user, plans, pack


def _build_service(
    db_session: AsyncSession,
    redis_client: fakeredis.aioredis.FakeRedis,
    stripe_client: MockStripeClient | None = None,
) -> VietQRPaymentService:
    wallet_repo = WalletRepository(db_session)
    plan_repo = PlanRepository(db_session)
    user_repo = UserRepository(db_session)
    admin_repo = AdminRepository(db_session)
    guard = EntitlementGuard(plan_repo=plan_repo, redis_client=redis_client)  # type: ignore[arg-type]
    wallet_svc = WalletService(
        wallet_repo=wallet_repo,
        plan_repo=plan_repo,
        entitlement_guard=guard,
        redis_client=redis_client,  # type: ignore[arg-type]
    )
    return VietQRPaymentService(
        wallet_repo=wallet_repo,
        plan_repo=plan_repo,
        user_repo=user_repo,
        admin_repo=admin_repo,
        entitlement_guard=guard,
        wallet_service=wallet_svc,
        redis_client=redis_client,  # type: ignore[arg-type]
        stripe_client=stripe_client,
    )


async def test_vietqr_subscription_checkout_webhook_idempotent_and_stripe_switch(
    db_session: AsyncSession,
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    stripe = MockStripeClient()
    stripe.cancel_subscription = AsyncMock(wraps=stripe.cancel_subscription)  # type: ignore[method-assign]
    user, plans, _ = await _seed_host_and_catalog(
        db_session,
        host_id="vqr-host-1",
        email="vqr1@example.com",
        plan_code="PRO",
        payment_provider="STRIPE",
        external_sub_id="sub_stripe_old_1",
    )
    service = _build_service(db_session, redis, stripe)

    with pytest.raises(FreePlanCheckoutNotAllowedException):
        await service.create_subscription_checkout(
            user, SubscriptionCheckoutRequest(planCode="FREE", provider="VIETQR")
        )

    # Upgrade PRO -> BUSINESS via VietQR
    checkout = await service.create_subscription_checkout(
        user, SubscriptionCheckoutRequest(planCode="BUSINESS", provider="VIETQR")
    )
    assert checkout.provider == "VIETQR"
    assert checkout.tx_code and checkout.tx_code.startswith("TR")
    assert checkout.amount_vnd == 59 * 25500
    assert checkout.qr_code_data_url
    assert checkout.qr_code_data_url.startswith("data:image/png;base64,")

    # Cannot downgrade via checkout
    # First simulate SePay IPN twice (idempotent)
    payload = json.dumps(
        {
            "id": 1001,
            "gateway": "TPBank",
            "transferType": "in",
            "transferAmount": checkout.amount_vnd,
            "content": f"Thanh toan {checkout.tx_code}",
            "referenceCode": "FT_VQR_001",
        }
    ).encode("utf-8")
    res1 = await service.handle_sepay_webhook(payload, authorization=None, signature=None)
    assert res1.status == "processed"
    res2 = await service.handle_sepay_webhook(payload, authorization=None, signature=None)
    assert res2.status == "already_processed"

    assert stripe.cancel_subscription.await_count == 1
    sub = await PlanRepository(db_session).get_subscription_by_host_id(user.id, include_plan=True)
    assert sub is not None
    assert sub.plan.code == "BUSINESS"
    assert sub.payment_provider == "VIETQR"
    assert sub.external_subscription_id is None

    wallet = await WalletRepository(db_session).get_by_host_id(user.id)
    assert wallet is not None
    assert wallet.plan_credits == plans["BUSINESS"].monthly_credits

    status_res = await service.get_transaction_status(user.id, checkout.tx_code)
    assert status_res.status == "SUCCEEDED"

    # Downgrade BUSINESS -> PRO blocked on checkout
    with pytest.raises(PlanDowngradeRequiresScheduleException):
        await service.create_subscription_checkout(
            user, SubscriptionCheckoutRequest(planCode="PRO", provider="VIETQR")
        )

    await redis.aclose()


async def test_vietqr_topup_tolerance_expiry_and_deleted_host(
    db_session: AsyncSession,
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    user, plans, _ = await _seed_host_and_catalog(
        db_session,
        host_id="vqr-host-2",
        email="vqr2@example.com",
        plan_code="PRO",
        payment_provider="VIETQR",
    )
    service = _build_service(db_session, redis)

    checkout = await service.create_topup_checkout(
        user, WalletTopupRequest(packCode="PACK_S", provider="VIETQR")
    )
    assert checkout.tx_code is not None
    assert checkout.credits_granted == Decimal("1050.00")  # 1000 + 5% PRO bonus
    assert checkout.amount_vnd == 255000

    # Amount mismatch (>= 1000 VND difference) is rejected
    bad_amount = json.dumps(
        {
            "id": 2001,
            "transferType": "in",
            "transferAmount": 250000,
            "content": checkout.tx_code,
        }
    ).encode("utf-8")
    mismatch_res = await service.handle_sepay_webhook(
        bad_amount, authorization=None, signature=None
    )
    assert mismatch_res.status == "amount_mismatch"

    # Within tolerance (< 1000 VND difference) succeeds
    ok_payload = json.dumps(
        {
            "id": 2002,
            "transferType": "in",
            "transferAmount": 254500,
            "content": f"GD {checkout.tx_code}",
            "referenceCode": "FT_VQR_002",
        }
    ).encode("utf-8")
    ok_res = await service.handle_sepay_webhook(ok_payload, authorization=None, signature=None)
    assert ok_res.status == "processed"

    wallet = await WalletRepository(db_session).get_by_host_id(user.id)
    assert wallet is not None
    assert wallet.topup_credits == Decimal("1050.0000")

    # Deleted host does not receive credits
    checkout2 = await service.create_topup_checkout(
        user, WalletTopupRequest(packCode="PACK_S", provider="VIETQR")
    )
    user.status = "DELETED"
    await db_session.commit()
    del_payload = json.dumps(
        {
            "id": 2003,
            "transferType": "in",
            "transferAmount": checkout2.amount_vnd,
            "content": checkout2.tx_code,
        }
    ).encode("utf-8")
    del_res = await service.handle_sepay_webhook(del_payload, authorization=None, signature=None)
    assert del_res.status == "host_deleted_refund_required"

    await redis.aclose()


async def test_vietqr_fail_closed_outside_local_and_early_renewal_defers_next_cycle(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.core.config import get_settings
    from app.services.wallet_service import extract_amount_usd

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    user, plans, _ = await _seed_host_and_catalog(
        db_session,
        host_id="vqr-host-3",
        email="vqr3@example.com",
        plan_code="PRO",
        payment_provider="VIETQR",
    )
    wallet = await WalletRepository(db_session).get_by_host_id(user.id)
    assert wallet is not None
    wallet.plan_credits = Decimal("500.0000")
    await db_session.commit()

    service = _build_service(db_session, redis)
    settings = get_settings()

    # Fail-closed when bank config is missing outside local/test
    monkeypatch.setattr(settings, "env", "production")
    monkeypatch.setattr(settings, "vietqr_account_number", "")
    with pytest.raises(ServiceUnavailableException):
        await service.create_subscription_checkout(
            user, SubscriptionCheckoutRequest(planCode="PRO", provider="VIETQR")
        )

    # Restore local env: an early same-plan renewal only extends the period; the remaining
    # 500 Cr keep their expiry and the next cycle is granted by the sweep (no rollover).
    monkeypatch.setattr(settings, "env", "test")
    sub_before = await PlanRepository(db_session).get_subscription_by_host_id(user.id)
    assert sub_before is not None and sub_before.current_period_end is not None
    old_period_end = sub_before.current_period_end

    checkout = await service.create_subscription_checkout(
        user, SubscriptionCheckoutRequest(planCode="PRO", provider="VIETQR")
    )
    assert checkout.tx_code is not None
    tx_row = await WalletRepository(db_session).get_transaction_by_provider_id(checkout.tx_code)
    assert tx_row is not None
    assert extract_amount_usd(tx_row) == Decimal("19.00")

    ipn = json.dumps(
        {
            "id": 3001,
            "transferType": "in",
            "transferAmount": checkout.amount_vnd,
            "content": checkout.tx_code,
        }
    ).encode("utf-8")
    res = await service.handle_sepay_webhook(ipn, authorization=None, signature=None)
    assert res.status == "processed"

    await db_session.refresh(wallet)
    await db_session.refresh(sub_before)
    assert wallet.plan_credits == Decimal("500.0000")
    assert sub_before.current_period_end is not None
    assert sub_before.current_period_end.replace(tzinfo=None) == (
        old_period_end.replace(tzinfo=None) + timedelta(days=30)
    )
    await redis.aclose()


def _ipn(tx_code: str, amount: int, *, sepay_id: int, ref: str | None = None) -> bytes:
    body: dict[str, object] = {
        "id": sepay_id,
        "transferType": "in",
        "transferAmount": amount,
        "content": f"GD {tx_code}",
    }
    if ref is not None:
        body["referenceCode"] = ref
    return json.dumps(body).encode("utf-8")


async def _set_tx_fields(
    db_session: AsyncSession, tx_code: str, *, status: str | None = None, **meta: object
) -> None:
    tx = await WalletRepository(db_session).get_transaction_by_provider_id(tx_code)
    assert tx is not None
    if status is not None:
        tx.status = status
    tx.metadata_json = {**(tx.metadata_json or {}), **meta}
    await db_session.commit()


async def _paid_topup(
    db_session: AsyncSession, redis: fakeredis.aioredis.FakeRedis, host_id: str
) -> tuple[User, VietQRPaymentService, str, int]:
    user, _, _ = await _seed_host_and_catalog(
        db_session, host_id=host_id, email=f"{host_id}@example.com"
    )
    service = _build_service(db_session, redis)
    checkout = await service.create_topup_checkout(
        user, WalletTopupRequest(packCode="PACK_S", provider="VIETQR")
    )
    assert checkout.tx_code is not None and checkout.amount_vnd is not None
    res = await service.handle_sepay_webhook(
        _ipn(checkout.tx_code, checkout.amount_vnd, sepay_id=1, ref="FT_FIRST"),
        authorization=None,
        signature=None,
    )
    assert res.status == "processed"
    return user, service, checkout.tx_code, checkout.amount_vnd


async def test_vietqr_webhook_never_recredits_or_overwrites_refunded_tx(
    db_session: AsyncSession,
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    user, service, tx_code, amount = await _paid_topup(db_session, redis, "vqr-refunded")
    await _set_tx_fields(db_session, tx_code, status="REFUNDED", refundId="vietqr_refund_1")
    wallet_repo = WalletRepository(db_session)

    # SePay redelivery of the settling transfer is a no-op, inside and after the TTL.
    retry = await service.handle_sepay_webhook(
        _ipn(tx_code, amount, sepay_id=1, ref="FT_FIRST"), authorization=None, signature=None
    )
    assert retry.status == "already_processed"
    expired_at = (datetime.now(UTC) - timedelta(days=1)).isoformat()
    await _set_tx_fields(db_session, tx_code, expiresAt=expired_at)
    late_retry = await service.handle_sepay_webhook(
        _ipn(tx_code, amount, sepay_id=1, ref="FT_FIRST"), authorization=None, signature=None
    )
    assert late_retry.status == "already_processed"

    # A different transfer on the refunded code is recorded for a refund, not credited.
    second = await service.handle_sepay_webhook(
        _ipn(tx_code, amount, sepay_id=2, ref="FT_SECOND"), authorization=None, signature=None
    )
    assert second.status == "duplicate_manual_review"

    tx = await wallet_repo.get_transaction_by_provider_id(tx_code)
    assert tx is not None
    assert tx.status == "REFUNDED"
    assert [d["transferId"] for d in tx.metadata_json["duplicatePayments"]] == ["2"]
    wallet = await wallet_repo.get_by_host_id(user.id)
    assert wallet is not None
    assert wallet.topup_credits == Decimal("1000.0000")
    await redis.aclose()


async def test_vietqr_second_transfer_on_paid_code_recorded_once(
    db_session: AsyncSession,
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    user, service, tx_code, amount = await _paid_topup(db_session, redis, "vqr-duplicate")

    for _ in range(2):  # SePay retries the duplicate's own delivery
        res = await service.handle_sepay_webhook(
            _ipn(tx_code, amount, sepay_id=99, ref="FT_DUP"), authorization=None, signature=None
        )
        assert res.status == "duplicate_manual_review"

    tx = await WalletRepository(db_session).get_transaction_by_provider_id(tx_code)
    assert tx is not None
    assert tx.status == "SUCCEEDED"
    assert tx.metadata_json["sepayId"] == "1"
    duplicates = tx.metadata_json["duplicatePayments"]
    assert len(duplicates) == 1
    assert duplicates[0]["transferId"] == "99"
    assert duplicates[0]["amountVnd"] == amount
    wallet = await WalletRepository(db_session).get_by_host_id(user.id)
    assert wallet is not None
    assert wallet.topup_credits == Decimal("1000.0000")
    await redis.aclose()


async def test_vietqr_legacy_row_without_sepay_id_matches_by_bank_ref(
    db_session: AsyncSession,
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    _, service, tx_code, amount = await _paid_topup(db_session, redis, "vqr-legacy")
    tx = await WalletRepository(db_session).get_transaction_by_provider_id(tx_code)
    assert tx is not None
    tx.metadata_json = {k: v for k, v in tx.metadata_json.items() if k != "sepayId"}
    await db_session.commit()

    res = await service.handle_sepay_webhook(
        json.dumps(
            {"transferType": "in", "transferAmount": amount, "content": tx_code,
             "referenceCode": "FT_FIRST"}
        ).encode("utf-8"),
        authorization=None,
        signature=None,
    )
    assert res.status == "already_processed"
    await redis.aclose()


async def test_vietqr_overpayment_is_credited_and_recorded(db_session: AsyncSession) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    user, _, _ = await _seed_host_and_catalog(
        db_session, host_id="vqr-overpay", email="overpay@example.com"
    )
    service = _build_service(db_session, redis)
    checkout = await service.create_topup_checkout(
        user, WalletTopupRequest(packCode="PACK_S", provider="VIETQR")
    )
    assert checkout.tx_code is not None and checkout.amount_vnd is not None

    res = await service.handle_sepay_webhook(
        _ipn(checkout.tx_code, checkout.amount_vnd + 45_000, sepay_id=7),
        authorization=None,
        signature=None,
    )
    assert res.status == "processed"
    tx = await WalletRepository(db_session).get_transaction_by_provider_id(checkout.tx_code)
    assert tx is not None
    assert tx.metadata_json["overpaidVnd"] == 45_000
    wallet = await WalletRepository(db_session).get_by_host_id(user.id)
    assert wallet is not None
    assert wallet.topup_credits == Decimal("1000.0000")
    await redis.aclose()


async def test_vietqr_missing_expected_amount_fails_closed(db_session: AsyncSession) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    user, _, _ = await _seed_host_and_catalog(
        db_session, host_id="vqr-noamount", email="noamount@example.com"
    )
    service = _build_service(db_session, redis)
    checkout = await service.create_topup_checkout(
        user, WalletTopupRequest(packCode="PACK_S", provider="VIETQR")
    )
    assert checkout.tx_code is not None
    await _set_tx_fields(db_session, checkout.tx_code, amountVnd=None)

    res = await service.handle_sepay_webhook(
        _ipn(checkout.tx_code, 5_000_000, sepay_id=8), authorization=None, signature=None
    )
    assert res.status == "amount_mismatch"
    tx = await WalletRepository(db_session).get_transaction_by_provider_id(checkout.tx_code)
    assert tx is not None and tx.status == "PENDING"
    await redis.aclose()


async def test_vietqr_late_transfer_within_grace_is_fulfilled_after_beyond_is_reviewed(
    db_session: AsyncSession,
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    user, _, _ = await _seed_host_and_catalog(
        db_session, host_id="vqr-late", email="late@example.com"
    )
    service = _build_service(db_session, redis)
    wallet_repo = WalletRepository(db_session)

    within = await service.create_topup_checkout(
        user, WalletTopupRequest(packCode="PACK_S", provider="VIETQR")
    )
    assert within.tx_code is not None and within.amount_vnd is not None
    # Polling/sweep already flipped it to EXPIRED 5 minutes ago; grace is 30 minutes.
    five_min_ago = (datetime.now(UTC) - timedelta(minutes=5)).isoformat()
    await _set_tx_fields(db_session, within.tx_code, status="EXPIRED", expiresAt=five_min_ago)
    res = await service.handle_sepay_webhook(
        _ipn(within.tx_code, within.amount_vnd, sepay_id=11), authorization=None, signature=None
    )
    assert res.status == "processed"

    beyond = await service.create_topup_checkout(
        user, WalletTopupRequest(packCode="PACK_S", provider="VIETQR")
    )
    assert beyond.tx_code is not None and beyond.amount_vnd is not None
    hour_ago = (datetime.now(UTC) - timedelta(minutes=60)).isoformat()
    await _set_tx_fields(db_session, beyond.tx_code, expiresAt=hour_ago)
    res = await service.handle_sepay_webhook(
        _ipn(beyond.tx_code, beyond.amount_vnd, sepay_id=12, ref="FT_LATE"),
        authorization=None,
        signature=None,
    )
    assert res.status == "expired_manual_review"
    tx = await wallet_repo.get_transaction_by_provider_id(beyond.tx_code)
    assert tx is not None
    assert tx.status == "EXPIRED"
    assert tx.metadata_json["lateBankRef"] == "FT_LATE"

    wallet = await wallet_repo.get_by_host_id(user.id)
    assert wallet is not None
    assert wallet.topup_credits == Decimal("1000.0000")
    await redis.aclose()


async def test_vietqr_failed_stripe_cancel_keeps_pending_marker(db_session: AsyncSession) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    stripe = MockStripeClient()
    stripe.cancel_subscription = AsyncMock(side_effect=RuntimeError("stripe down"))  # type: ignore[method-assign]
    user, _, _ = await _seed_host_and_catalog(
        db_session,
        host_id="vqr-stripe-fail",
        email="stripefail@example.com",
        plan_code="PRO",
        payment_provider="STRIPE",
        external_sub_id="sub_live_1",
    )
    service = _build_service(db_session, redis, stripe)
    checkout = await service.create_subscription_checkout(
        user, SubscriptionCheckoutRequest(planCode="BUSINESS", provider="VIETQR")
    )
    assert checkout.tx_code is not None and checkout.amount_vnd is not None

    res = await service.handle_sepay_webhook(
        _ipn(checkout.tx_code, checkout.amount_vnd, sepay_id=21),
        authorization=None,
        signature=None,
    )
    assert res.status == "processed"
    tx = await WalletRepository(db_session).get_transaction_by_provider_id(checkout.tx_code)
    assert tx is not None
    assert tx.status == "SUCCEEDED"
    assert tx.metadata_json["pendingStripeCancel"] == "sub_live_1"
    await redis.aclose()


async def test_vietqr_successful_stripe_cancel_clears_marker(db_session: AsyncSession) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    stripe = MockStripeClient()
    user, _, _ = await _seed_host_and_catalog(
        db_session,
        host_id="vqr-stripe-ok",
        email="stripeok@example.com",
        plan_code="PRO",
        payment_provider="STRIPE",
        external_sub_id="sub_live_2",
    )
    service = _build_service(db_session, redis, stripe)
    checkout = await service.create_subscription_checkout(
        user, SubscriptionCheckoutRequest(planCode="BUSINESS", provider="VIETQR")
    )
    assert checkout.tx_code is not None and checkout.amount_vnd is not None
    await service.handle_sepay_webhook(
        _ipn(checkout.tx_code, checkout.amount_vnd, sepay_id=22),
        authorization=None,
        signature=None,
    )
    tx = await WalletRepository(db_session).get_transaction_by_provider_id(checkout.tx_code)
    assert tx is not None
    assert "pendingStripeCancel" not in tx.metadata_json
    assert tx.metadata_json["stripeCancelledSubscriptionId"] == "sub_live_2"
    assert stripe.cancelled_subscriptions == ["sub_live_2"]
    await redis.aclose()


async def test_vietqr_checkout_outside_local_requires_bank_and_webhook_config(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.core.config import get_settings

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    user, _, _ = await _seed_host_and_catalog(
        db_session, host_id="vqr-prodcfg", email="prodcfg@example.com"
    )
    service = _build_service(db_session, redis)
    settings = get_settings()
    monkeypatch.setattr(settings, "env", "production")
    monkeypatch.setattr(settings, "vietqr_bank_bin", "")
    monkeypatch.setattr(settings, "vietqr_bank_name", "Vietcombank")
    monkeypatch.setattr(settings, "vietqr_account_number", "0123456789")
    monkeypatch.setattr(settings, "vietqr_account_name", "VOICEBRIDGE AI")
    monkeypatch.setattr(settings, "vietqr_webhook_api_key", "sepay-key")
    request = WalletTopupRequest(packCode="PACK_S", provider="VIETQR")

    # BIN missing: never fall back to a default bank for a real account number.
    with pytest.raises(ServiceUnavailableException):
        await service.create_topup_checkout(user, request)

    # No webhook credential: no payment could be credited automatically.
    monkeypatch.setattr(settings, "vietqr_bank_bin", "970436")
    monkeypatch.setattr(settings, "vietqr_webhook_api_key", None)
    with pytest.raises(ServiceUnavailableException):
        await service.create_topup_checkout(user, request)

    monkeypatch.setattr(settings, "vietqr_webhook_api_key", "sepay-key")
    checkout = await service.create_topup_checkout(user, request)
    assert checkout.bank_bin == "970436"
    assert checkout.bank_name == "Vietcombank"
    await redis.aclose()


async def test_vietqr_tx_code_retries_after_unique_violation(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.services.vietqr_payment_service as vietqr_module

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    user, _, _ = await _seed_host_and_catalog(
        db_session, host_id="vqr-txcode", email="txcode@example.com"
    )
    service = _build_service(db_session, redis)
    request = WalletTopupRequest(packCode="PACK_S", provider="VIETQR")

    codes = iter([123456, 123456, 654321])
    monkeypatch.setattr(vietqr_module.secrets, "randbelow", lambda _n: next(codes))
    first = await service.create_topup_checkout(user, request)
    assert first.tx_code == "TR123456"

    # Simulate a concurrent checkout winning the code between the check and the insert.
    real_lookup = service.wallet_repo.get_transaction_by_provider_id
    monkeypatch.setattr(
        service.wallet_repo, "get_transaction_by_provider_id", AsyncMock(return_value=None)
    )
    second = await service.create_topup_checkout(user, request)
    assert second.tx_code == "TR654321"
    monkeypatch.setattr(service.wallet_repo, "get_transaction_by_provider_id", real_lookup)
    assert await service.wallet_repo.get_transaction_by_provider_id("TR654321") is not None
    await redis.aclose()


async def test_vietqr_checkouts_reject_stripe_promo_codes(db_session: AsyncSession) -> None:
    from app.core.exceptions import PromoCodeNotApplicableException

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    svc = _build_service(db_session, redis)
    host = User(id="host_vqr_promo", email="vqr_promo@example.com", role="HOST", status="ACTIVE")

    # Rejected before any catalog lookup or transaction is created.
    with pytest.raises(PromoCodeNotApplicableException):
        await svc.create_subscription_checkout(
            host, SubscriptionCheckoutRequest(planCode="PRO", provider="VIETQR", promoCode="SAVE20")
        )
    with pytest.raises(PromoCodeNotApplicableException):
        await svc.create_topup_checkout(
            host, WalletTopupRequest(packCode="PACK_S", provider="VIETQR", promoCode="SAVE20")
        )
    await redis.aclose()
