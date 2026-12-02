"""Unit tests for PaymentService security, idempotency, and Stripe lifecycle rules."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import fakeredis.aioredis
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.exceptions import BadRequestException, ForbiddenException, NotFoundException
from app.integrations.ses import MockSesClient
from app.integrations.stripe import MockStripeClient
from app.models.plan import Subscription
from app.models.user import User, UserProfile
from app.models.wallet import PaymentTransaction, Wallet
from app.repositories.plan_repository import PlanRepository
from app.repositories.user_repository import UserRepository
from app.repositories.wallet_repository import WalletRepository
from app.schemas.requests.wallet import (
    SubscriptionCheckoutRequest,
    UpdateAutoTopupRequest,
    WalletTopupRequest,
)
from app.services.entitlement_guard import EntitlementGuard
from app.services.notification_service import NotificationService
from app.services.payment_service import (
    PaymentService,
    _checkout_redirect_urls,
    payment_email_context,
)
from app.services.wallet_service import WalletService


async def _create_host(
    db_session: AsyncSession,
    *,
    host_id: str,
    plan_code: str = "BUSINESS",
    stripe_customer_id: str | None = None,
    external_sub_id: str | None = None,
) -> User:
    plan_repo = PlanRepository(session=db_session)
    plan = await plan_repo.get_plan_by_code(plan_code)
    assert plan is not None

    user = User(id=host_id, email=f"{host_id}@example.com", role="HOST", status="ACTIVE")
    profile = UserProfile(
        user_id=host_id,
        full_name=f"Host {host_id}",
        stripe_customer_id=stripe_customer_id,
    )
    wallet = Wallet(
        host_id=host_id,
        promo_credits=Decimal("200.00"),
        plan_credits=Decimal("0.00"),
        topup_credits=Decimal("0.00"),
    )
    sub = Subscription(
        host_id=host_id,
        plan_id=plan.id,
        status="ACTIVE",
        payment_provider="STRIPE" if plan_code != "FREE" else "SYSTEM",
        external_subscription_id=external_sub_id,
        current_period_start=datetime.now(UTC),
        current_period_end=datetime.now(UTC) + timedelta(days=30),
    )
    db_session.add_all([user, profile, wallet, sub])
    await db_session.commit()
    return user


def _make_service(
    db_session: AsyncSession,
    stripe_client: MockStripeClient,
    redis: fakeredis.aioredis.FakeRedis,
) -> PaymentService:
    wallet_repo = WalletRepository(session=db_session)
    plan_repo = PlanRepository(session=db_session)
    user_repo = UserRepository(session=db_session)
    guard = EntitlementGuard(plan_repo=plan_repo, redis_client=redis)
    wallet_svc = WalletService(
        wallet_repo=wallet_repo,
        plan_repo=plan_repo,
        entitlement_guard=guard,
        redis_client=redis,
    )
    return PaymentService(
        wallet_repo=wallet_repo,
        plan_repo=plan_repo,
        user_repo=user_repo,
        entitlement_guard=guard,
        wallet_service=wallet_svc,
        stripe_client=stripe_client,
        redis_client=redis,
    )


async def test_payment_method_idor_blocked_for_confirm_and_delete(
    db_session: AsyncSession,
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    stripe = MockStripeClient()
    svc = _make_service(db_session, stripe, redis)

    victim = await _create_host(
        db_session, host_id="victim_host", stripe_customer_id="cus_victim"
    )
    attacker = await _create_host(
        db_session, host_id="attacker_host", stripe_customer_id="cus_attacker"
    )
    victim_pm = stripe.register_mock_card("cus_victim", brand="visa", last4="1111")

    with pytest.raises(ForbiddenException):
        await svc.confirm_payment_method(attacker, victim_pm.id)

    with pytest.raises(ForbiddenException):
        await svc.delete_payment_method(attacker, victim_pm.id)

    # Victim's card remains intact
    cards = await svc.list_payment_methods(victim)
    assert len(cards.items) == 1
    assert cards.items[0].id == victim_pm.id
    await redis.aclose()


async def test_checkout_rejects_untrusted_redirect_url_and_duplicate_active_plan(
    db_session: AsyncSession,
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    stripe = MockStripeClient()
    svc = _make_service(db_session, stripe, redis)

    host = await _create_host(
        db_session, host_id="host_redir", plan_code="PRO", stripe_customer_id="cus_redir"
    )

    with pytest.raises(BadRequestException, match="already subscribed"):
        await svc.create_subscription_checkout(host, SubscriptionCheckoutRequest(planCode="PRO"))

    with pytest.raises(BadRequestException, match="origin is not allowed"):
        await svc.create_topup_checkout(
            host,
            WalletTopupRequest(
                packCode="PACK_S",
                successUrl="https://evil.example.com/steal",
            ),
        )
    await redis.aclose()


async def test_webhook_defers_unpaid_checkout_and_cancels_superseded_subscription(
    db_session: AsyncSession,
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    stripe = MockStripeClient()
    svc = _make_service(db_session, stripe, redis)

    host = await _create_host(
        db_session,
        host_id="host_upgrade",
        plan_code="PRO",
        stripe_customer_id="cus_upg",
        external_sub_id="sub_old_pro",
    )

    checkout = await svc.create_subscription_checkout(
        host, SubscriptionCheckoutRequest(planCode="BUSINESS")
    )

    # Unpaid checkout.session.completed must NOT grant credits or switch plan
    unpaid_payload = json.dumps(
        {
            "type": "checkout.session.completed",
            "data": {
                "object": {
                    "id": checkout.session_id,
                    "payment_status": "unpaid",
                    "subscription": "sub_new_biz",
                    "metadata": {
                        "item_type": "plan",
                        "host_id": host.id,
                        "plan_code": "BUSINESS",
                        "transaction_id": checkout.transaction_id,
                    },
                }
            },
        }
    ).encode()
    unpaid_res = await svc.handle_stripe_webhook(unpaid_payload, None)
    assert unpaid_res.processed is False

    # Async payment succeeded activates BUSINESS and cancels sub_old_pro on Stripe
    paid_payload = json.dumps(
        {
            "type": "checkout.session.async_payment_succeeded",
            "data": {
                "object": {
                    "id": checkout.session_id,
                    "payment_status": "paid",
                    "subscription": "sub_new_biz",
                    "metadata": {
                        "item_type": "plan",
                        "host_id": host.id,
                        "plan_code": "BUSINESS",
                        "transaction_id": checkout.transaction_id,
                    },
                }
            },
        }
    ).encode()
    # Seed leftover plan_credits to verify CREDIT_EXPIRED reconciliation row on upgrade
    wallet_repo = WalletRepository(session=db_session)
    host_wallet = await wallet_repo.get_by_host_id(host.id, for_update=True)
    assert host_wallet is not None
    host_wallet.plan_credits = Decimal("400.00")
    await db_session.commit()

    paid_res = await svc.handle_stripe_webhook(paid_payload, None)
    assert paid_res.processed is True
    assert "sub_old_pro" in stripe.cancelled_subscriptions

    ledgers = await PlanRepository(session=db_session).list_credit_ledger(host.id)
    assert any(
        row.event_type == "CREDIT_EXPIRED" and row.credits_delta == Decimal("-400.00")
        for row in ledgers
    )
    assert any(
        row.event_type == "GRANT_PLAN" and row.credits_delta == Decimal("6000.00")
        for row in ledgers
    )
    await redis.aclose()


async def test_update_auto_topup_accepts_owned_payment_method_and_blocks_foreign_card(
    db_session: AsyncSession,
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    stripe = MockStripeClient()
    svc = _make_service(db_session, stripe, redis)

    host = await _create_host(
        db_session, host_id="host_pm_select", stripe_customer_id="cus_own_1"
    )
    own_pm = stripe.register_mock_card("cus_own_1", brand="visa", last4="9999")
    foreign_pm = stripe.register_mock_card("cus_other_2", brand="visa", last4="8888")

    with pytest.raises(ForbiddenException):
        await svc.update_auto_topup(
            host,
            UpdateAutoTopupRequest(
                enabled=True,
                thresholdCredits=Decimal("500.00"),
                packCode="PACK_S",
                paymentMethodId=foreign_pm.id,
            ),
        )

    updated = await svc.update_auto_topup(
        host,
        UpdateAutoTopupRequest(
            enabled=True,
            thresholdCredits=Decimal("500.00"),
            packCode="PACK_S",
            paymentMethodId=own_pm.id,
        ),
    )
    assert updated.auto_topup_enabled is True
    assert updated.default_payment_method_id == own_pm.id
    await redis.aclose()


async def test_update_auto_topup_disable_keeps_sent_settings_and_rejects_unknown_pack(
    db_session: AsyncSession,
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    svc = _make_service(db_session, MockStripeClient(), redis)
    host = await _create_host(db_session, host_id="host_at_disable", stripe_customer_id="cus_d")

    updated = await svc.update_auto_topup(
        host,
        UpdateAutoTopupRequest(
            enabled=False, thresholdCredits=Decimal("250.555"), packCode="PACK_M"
        ),
    )
    assert updated.auto_topup_enabled is False
    assert updated.auto_topup_threshold_credits == Decimal("250.56")
    assert updated.auto_topup_pack_code == "PACK_M"

    with pytest.raises(NotFoundException):
        await svc.update_auto_topup(
            host, UpdateAutoTopupRequest(enabled=False, packCode="PACK_XL")
        )
    await redis.aclose()


async def test_topup_checkout_replaces_stale_stripe_customer_id(
    db_session: AsyncSession,
) -> None:
    """A stored customer ID missing in Stripe (mock-era / other sandbox) must be replaced."""
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    stripe = MockStripeClient()
    svc = _make_service(db_session, stripe, redis)
    host = await _create_host(
        db_session, host_id="host_stale", stripe_customer_id="cus_mock_stale123"
    )
    stripe.mark_customer_deleted("cus_mock_stale123")

    await svc.create_topup_checkout(host, WalletTopupRequest(packCode="PACK_S"))

    refreshed = await UserRepository(session=db_session).get_by_id(
        "host_stale", include_profile=True
    )
    assert refreshed is not None
    profile = refreshed.profile
    assert profile is not None
    assert profile.stripe_customer_id not in (None, "cus_mock_stale123")
    assert await stripe.customer_exists(str(profile.stripe_customer_id))
    await redis.aclose()


async def test_topup_checkout_keeps_valid_stripe_customer_id(
    db_session: AsyncSession,
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    stripe = MockStripeClient()
    svc = _make_service(db_session, stripe, redis)
    host = await _create_host(db_session, host_id="host_valid", stripe_customer_id="cus_valid")

    await svc.create_topup_checkout(host, WalletTopupRequest(packCode="PACK_S"))

    refreshed = await UserRepository(session=db_session).get_by_id(
        "host_valid", include_profile=True
    )
    assert refreshed is not None
    profile = refreshed.profile
    assert profile is not None
    assert profile.stripe_customer_id == "cus_valid"
    await redis.aclose()


def test_payment_email_context_formats_values_like_receipt() -> None:
    tx = PaymentTransaction(
        host_id="h1",
        transaction_id="topup_chk_ctx",
        type="TOP_UP",
        provider="STRIPE",
        amount=Decimal("1100.00"),
        credits_granted=Decimal("1100.00"),
        bonus_credits=Decimal("100.00"),
        bucket="TOPUP",
        status="SUCCEEDED",
        metadata_json={"amountUsd": "10.00"},
        completed_at=datetime(2026, 11, 29, 6, 13, tzinfo=UTC),
    )
    ctx = payment_email_context(
        tx,
        purchase_type="TOPUP",
        item_name="Gói credit Starter (PACK_S)",
        balance_after=Decimal("4100.00"),
    )
    assert ctx == {
        "purchaseType": "TOPUP",
        "itemName": "Gói credit Starter (PACK_S)",
        "creditsGranted": "1.100 Cr",
        "amountUsd": "$10.00",
        "transactionId": "topup_chk_ctx",
        "paidAt": "29/11/2026 13:13 (GMT+7)",
        "bonusCredits": "+100 Cr",
        "balanceAfter": "4.100 Cr",
    }


async def test_topup_webhook_sends_branded_credit_purchase_email(
    db_session: AsyncSession,
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    stripe = MockStripeClient()
    ses = MockSesClient()
    base = _make_service(db_session, stripe, redis)
    svc = PaymentService(
        wallet_repo=base.wallet_repo,
        plan_repo=base.plan_repo,
        user_repo=base.user_repo,
        entitlement_guard=base.entitlement_guard,
        wallet_service=base.wallet_service,
        stripe_client=stripe,
        redis_client=redis,
        notification_service=NotificationService(ses_client=ses, app_url="https://app.test"),
    )
    host = await _create_host(db_session, host_id="host_mail", stripe_customer_id="cus_mail")

    checkout = await svc.create_topup_checkout(host, WalletTopupRequest(packCode="PACK_S"))
    payload = json.dumps(
        {
            "type": "checkout.session.completed",
            "data": {
                "object": {
                    "id": checkout.session_id,
                    "payment_status": "paid",
                    "metadata": {
                        "item_type": "pack",
                        "host_id": host.id,
                        "pack_code": "PACK_S",
                        "transaction_id": checkout.transaction_id,
                    },
                }
            },
        }
    ).encode()
    result = await svc.handle_stripe_webhook(payload, None)

    assert result.processed is True
    assert len(ses.sent_emails) == 1
    email = ses.sent_emails[0]
    assert email.subject.startswith("Đã cộng ")
    assert "Mua credit thành công" in email.html_body
    assert checkout.transaction_id in email.text_body
    assert "https://app.test/dashboard/billing" in email.text_body
    await redis.aclose()


@pytest.mark.parametrize("item_type", ["plan", "pack"])
def test_checkout_redirect_urls_default_to_billing_page_for_item_type(item_type: str) -> None:
    base_url = get_settings().stripe.frontend_base_url.rstrip("/")

    success_url, cancel_url = _checkout_redirect_urls(None, None, item_type)

    assert success_url == f"{base_url}/dashboard/billing?checkout=success&type={item_type}"
    assert cancel_url == f"{base_url}/dashboard/billing?checkout=cancel&type={item_type}"


def test_checkout_redirect_urls_keep_trusted_client_urls() -> None:
    base_url = get_settings().stripe.frontend_base_url.rstrip("/")

    urls = _checkout_redirect_urls(f" {base_url}/ok ", f"{base_url}/cancel", "pack")

    assert urls == (f"{base_url}/ok", f"{base_url}/cancel")


def test_checkout_redirect_urls_reject_untrusted_origin() -> None:
    with pytest.raises(BadRequestException):
        _checkout_redirect_urls("https://evil.example.com/ok", None, "plan")
