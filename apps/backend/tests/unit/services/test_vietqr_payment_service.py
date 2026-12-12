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


async def test_vietqr_fail_closed_outside_local_and_early_renewal_preserves_credits(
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

    # Restore local env and test early same-plan renewal preserves remaining 500 Cr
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
    assert wallet.plan_credits == Decimal("500.0000") + plans["PRO"].monthly_credits
    assert sub_before.current_period_end is not None
    assert sub_before.current_period_end.replace(tzinfo=None) > old_period_end.replace(tzinfo=None)
    await redis.aclose()
