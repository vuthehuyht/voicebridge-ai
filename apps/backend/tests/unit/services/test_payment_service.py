"""Unit tests for PaymentService security, idempotency, and Stripe lifecycle rules."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import AsyncMock
from uuid import UUID

import fakeredis.aioredis
import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from tests.conftest import TestSessionFactory

from app.core.config import get_settings
from app.core.exceptions import (
    BadRequestException,
    DeletedHostSubscriptionCancelFailedException,
    ForbiddenException,
    NotFoundException,
    ServiceUnavailableException,
)
from app.integrations.ses import MockSesClient
from app.integrations.stripe import MockStripeClient
from app.models.plan import CreditPack, Plan, Subscription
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
from app.services.billing_engine import RedisWalletLedger
from app.services.entitlement_guard import EntitlementGuard
from app.services.notification_service import NotificationEvent, NotificationService
from app.services.payment_service import (
    PaymentService,
    _checkout_redirect_urls,
    payment_email_context,
)
from app.services.wallet_service import WalletService, wallet_redis_key
from app.utils.time import ensure_utc


async def _live_buckets(redis: fakeredis.aioredis.FakeRedis, key: str) -> dict[str, str]:
    """Live wallet balances only, without the hash's version bookkeeping fields."""
    live = await redis.hgetall(key)
    return {field: live[field] for field in ("promo", "plan", "topup", "total")}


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

    victim = await _create_host(db_session, host_id="victim_host", stripe_customer_id="cus_victim")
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

    host = await _create_host(db_session, host_id="host_pm_select", stripe_customer_id="cus_own_1")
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
        await svc.update_auto_topup(host, UpdateAutoTopupRequest(enabled=False, packCode="PACK_XL"))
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
    assert email.subject.endswith(" added to your wallet")
    assert "Credit purchase successful" in email.html_body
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


def test_with_tx_param_appends_and_preserves_query() -> None:
    from app.services.payment_service import _with_tx_param

    assert _with_tx_param("https://app.test/x", "T1") == "https://app.test/x?tx=T1"
    assert (
        _with_tx_param("https://app.test/x?checkout=cancel&type=plan", "T1")
        == "https://app.test/x?checkout=cancel&type=plan&tx=T1"
    )
    assert _with_tx_param("https://app.test/x?tx=OLD&a=1", "T2") == "https://app.test/x?a=1&tx=T2"


async def test_stripe_checkouts_put_transaction_id_in_cancel_url(
    db_session: AsyncSession,
) -> None:
    cancel_urls: list[str] = []

    class RecordingStripe(MockStripeClient):
        async def create_checkout_session(self, **kwargs: object) -> object:  # type: ignore[override]
            cancel_urls.append(str(kwargs["cancel_url"]))
            return await super().create_checkout_session(**kwargs)  # type: ignore[arg-type]

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    svc = _make_service(db_session, RecordingStripe(), redis)
    host = await _create_host(db_session, host_id="host_cancel_tx", plan_code="FREE")
    base_url = get_settings().stripe.frontend_base_url.rstrip("/")

    plan = await svc.create_subscription_checkout(host, SubscriptionCheckoutRequest(planCode="PRO"))
    pack = await svc.create_topup_checkout(
        host, WalletTopupRequest(packCode="PACK_S", cancelUrl=f"{base_url}/dashboard?topup=cancel")
    )

    assert cancel_urls == [
        f"{base_url}/dashboard/billing?checkout=cancel&type=plan&tx={plan.transaction_id}",
        f"{base_url}/dashboard?topup=cancel&tx={pack.transaction_id}",
    ]
    await redis.aclose()


def test_checkout_redirect_urls_reject_untrusted_origin() -> None:
    with pytest.raises(BadRequestException):
        _checkout_redirect_urls("https://evil.example.com/ok", None, "plan")


async def _mark_host_deleted(
    db_session: AsyncSession, host_id: str, *, subscription_status: str | None = None
) -> None:
    """Simulate an anonymized host; legacy rows deleted before C3 keep an ACTIVE subscription."""
    user = await UserRepository(session=db_session).get_by_id(host_id)
    assert user is not None
    user.status = "DELETED"
    user.email = f"deleted_{host_id}@anonymized.invalid"
    if subscription_status is not None:
        sub = await PlanRepository(session=db_session).get_subscription_by_host_id(host_id)
        assert sub is not None
        sub.status = subscription_status
    await db_session.commit()


def _service_with_mailer(
    db_session: AsyncSession,
    stripe: MockStripeClient,
    redis: fakeredis.aioredis.FakeRedis,
    ses: MockSesClient,
) -> PaymentService:
    base = _make_service(db_session, stripe, redis)
    return PaymentService(
        wallet_repo=base.wallet_repo,
        plan_repo=base.plan_repo,
        user_repo=base.user_repo,
        entitlement_guard=base.entitlement_guard,
        wallet_service=base.wallet_service,
        stripe_client=stripe,
        redis_client=redis,
        notification_service=NotificationService(ses_client=ses, app_url="https://app.test"),
    )


def _event(event_type: str, obj: dict[str, object]) -> bytes:
    return json.dumps({"type": event_type, "data": {"object": obj}}).encode()


def _renewal_invoice(external_sub_id: str, invoice_id: str = "in_renew_1") -> bytes:
    return _event(
        "invoice.paid",
        {
            "id": invoice_id,
            "subscription": external_sub_id,
            "billing_reason": "subscription_cycle",
            "amount_paid": 1900,
        },
    )


async def _load_sub(db_session: AsyncSession, host_id: str) -> Subscription:
    db_session.expire_all()
    sub = await PlanRepository(session=db_session).get_subscription_by_host_id(host_id)
    assert sub is not None
    return sub


async def test_invoice_paid_for_deleted_host_cancels_legacy_subscription_without_credit(
    db_session: AsyncSession,
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    stripe = MockStripeClient()
    ses = MockSesClient()
    svc = _service_with_mailer(db_session, stripe, redis, ses)
    await _create_host(
        db_session, host_id="legacy_deleted", plan_code="PRO", external_sub_id="sub_legacy"
    )
    # Deleted before the fix: the subscription row was left ACTIVE and Stripe kept billing.
    await _mark_host_deleted(db_session, "legacy_deleted")

    result = await svc.handle_stripe_webhook(_renewal_invoice("sub_legacy"), None)

    assert result.processed is False
    assert stripe.cancelled_subscriptions == ["sub_legacy"]
    assert (await _load_sub(db_session, "legacy_deleted")).status == "CANCELLED"
    wallet = await WalletRepository(session=db_session).get_by_host_id("legacy_deleted")
    assert wallet is not None
    assert wallet.plan_credits == Decimal("0.00")
    assert (
        await WalletRepository(session=db_session).get_transaction_by_provider_id(
            "stripe_inv_in_renew_1"
        )
        is None
    )
    assert ses.sent_emails == []
    await redis.aclose()


async def test_invoice_paid_for_cancelled_subscription_is_ignored(
    db_session: AsyncSession,
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    stripe = MockStripeClient()
    svc = _make_service(db_session, stripe, redis)
    await _create_host(
        db_session, host_id="already_cancelled", plan_code="PRO", external_sub_id="sub_done"
    )
    await _mark_host_deleted(db_session, "already_cancelled", subscription_status="CANCELLED")

    result = await svc.handle_stripe_webhook(_renewal_invoice("sub_done"), None)

    assert result.processed is False
    assert stripe.cancelled_subscriptions == []
    wallet = await WalletRepository(session=db_session).get_by_host_id("already_cancelled")
    assert wallet is not None
    assert wallet.plan_credits == Decimal("0.00")
    await redis.aclose()


async def test_subscription_deleted_webhook_keeps_deleted_host_cancelled(
    db_session: AsyncSession,
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    stripe = MockStripeClient()
    svc = _make_service(db_session, stripe, redis)
    await _create_host(
        db_session, host_id="gone_host", plan_code="PRO", external_sub_id="sub_gone_host"
    )
    await _mark_host_deleted(db_session, "gone_host", subscription_status="CANCELLED")

    # Stripe emits customer.subscription.deleted right after account deletion cancels it.
    result = await svc.handle_stripe_webhook(
        _event("customer.subscription.deleted", {"id": "sub_gone_host"}), None
    )

    assert result.processed is False
    sub = await _load_sub(db_session, "gone_host")
    assert sub.status == "CANCELLED"
    assert sub.payment_provider == "STRIPE"
    assert sub.external_subscription_id == "sub_gone_host"
    ledgers = await PlanRepository(session=db_session).list_credit_ledger("gone_host")
    assert not any(row.event_type == "CREDIT_EXPIRED" for row in ledgers)
    await redis.aclose()


async def test_subscription_deleted_webhook_retires_legacy_deleted_host_without_stripe_call(
    db_session: AsyncSession,
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    stripe = MockStripeClient()
    svc = _make_service(db_session, stripe, redis)
    await _create_host(
        db_session, host_id="legacy_gone", plan_code="PRO", external_sub_id="sub_legacy_gone"
    )
    await _mark_host_deleted(db_session, "legacy_gone")

    result = await svc.handle_stripe_webhook(
        _event("customer.subscription.deleted", {"id": "sub_legacy_gone"}), None
    )

    assert result.processed is False
    assert stripe.cancelled_subscriptions == []
    assert (await _load_sub(db_session, "legacy_gone")).status == "CANCELLED"
    await redis.aclose()


async def test_plan_checkout_uses_the_stripe_billing_period(
    db_session: AsyncSession,
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    stripe = MockStripeClient()
    svc = _make_service(db_session, stripe, redis)
    host = await _create_host(
        db_session, host_id="period_chk", plan_code="FREE", stripe_customer_id="cus_period"
    )
    checkout = await svc.create_subscription_checkout(
        host, SubscriptionCheckoutRequest(planCode="PRO")
    )
    # A 31-day month: a fixed 30-day cycle would end (and be swept) a day early.
    start = datetime(2026, 12, 1, 8, tzinfo=UTC)
    end = datetime(2027, 1, 1, 8, tzinfo=UTC)
    stripe.subscription_periods["sub_period"] = (start, end)

    result = await svc.handle_stripe_webhook(
        _event(
            "checkout.session.completed",
            {
                "id": checkout.session_id,
                "payment_status": "paid",
                "subscription": "sub_period",
                "metadata": {
                    "item_type": "plan",
                    "host_id": host.id,
                    "plan_code": "PRO",
                    "transaction_id": checkout.transaction_id,
                },
            },
        ),
        None,
    )

    assert result.processed is True
    sub = await _load_sub(db_session, "period_chk")
    assert (ensure_utc(sub.current_period_start), ensure_utc(sub.current_period_end)) == (
        start,
        end,
    )
    wallet = await WalletRepository(session=db_session).get_by_host_id("period_chk")
    assert wallet is not None
    assert wallet.plan_credits_expires_at is not None
    assert ensure_utc(wallet.plan_credits_expires_at) == end
    await redis.aclose()


async def test_renewal_uses_the_invoice_billing_period(db_session: AsyncSession) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    svc = _make_service(db_session, MockStripeClient(), redis)
    await _create_host(db_session, host_id="period_rn", plan_code="PRO", external_sub_id="sub_rn")
    start = datetime(2027, 1, 1, 8, tzinfo=UTC)
    end = datetime(2027, 2, 1, 8, tzinfo=UTC)
    invoice = {
        "id": "in_rn",
        "subscription": "sub_rn",
        "billing_reason": "subscription_cycle",
        "amount_paid": 1900,
        "lines": {
            "data": [{"period": {"start": int(start.timestamp()), "end": int(end.timestamp())}}]
        },
    }

    result = await svc.handle_stripe_webhook(_event("invoice.paid", invoice), None)

    assert result.processed is True
    sub = await _load_sub(db_session, "period_rn")
    assert (ensure_utc(sub.current_period_start), ensure_utc(sub.current_period_end)) == (
        start,
        end,
    )
    await redis.aclose()


async def test_checkout_for_a_lower_paid_plan_must_be_scheduled_instead(
    db_session: AsyncSession,
) -> None:
    from app.core.exceptions import PlanDowngradeRequiresScheduleException

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    svc = _make_service(db_session, MockStripeClient(), redis)
    host = await _create_host(
        db_session, host_id="chk_down", plan_code="BUSINESS", external_sub_id="sub_chk_down"
    )

    with pytest.raises(PlanDowngradeRequiresScheduleException):
        await svc.create_subscription_checkout(host, SubscriptionCheckoutRequest(planCode="PRO"))
    upgrade = await svc.create_subscription_checkout(
        host, SubscriptionCheckoutRequest(planCode="ENTERPRISE")
    )
    assert upgrade.checkout_url
    await redis.aclose()


async def _schedule_pro_downgrade(db_session: AsyncSession, host_id: str) -> Plan:
    plan_repo = PlanRepository(session=db_session)
    pro_plan = await plan_repo.get_plan_by_code("PRO")
    assert pro_plan is not None
    pro_plan.stripe_price_id = "price_pro_monthly"
    await db_session.execute(
        update(Subscription)
        .where(Subscription.host_id == host_id)
        .values(scheduled_plan_id=pro_plan.id)
    )
    await db_session.commit()
    return pro_plan


def _priced_renewal_invoice(external_sub_id: str, invoice_id: str, price_id: str) -> bytes:
    start = int(datetime(2027, 1, 1, tzinfo=UTC).timestamp())
    line = {"period": {"start": start, "end": start + 31 * 86400}, "price": {"id": price_id}}
    return _event(
        "invoice.paid",
        {
            "id": invoice_id,
            "subscription": external_sub_id,
            "billing_reason": "subscription_cycle",
            "amount_paid": 1900,
            "lines": {"data": [line]},
        },
    )


async def test_renewal_activates_a_scheduled_downgrade(db_session: AsyncSession) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    svc = _make_service(db_session, MockStripeClient(), redis)
    await _create_host(
        db_session, host_id="renew_down", plan_code="BUSINESS", external_sub_id="sub_rd"
    )
    pro_plan = await _schedule_pro_downgrade(db_session, "renew_down")

    result = await svc.handle_stripe_webhook(
        _priced_renewal_invoice("sub_rd", "in_rd", "price_pro_monthly"), None
    )

    assert result.processed is True
    sub = await _load_sub(db_session, "renew_down")
    assert sub.plan_id == pro_plan.id
    assert sub.scheduled_plan_id is None
    wallet = await WalletRepository(session=db_session).get_by_host_id("renew_down")
    assert wallet is not None
    assert wallet.plan_credits == Decimal(pro_plan.monthly_credits)
    await redis.aclose()


@pytest.mark.parametrize("price_id", ["price_business_inline", None])
async def test_renewal_billed_at_the_old_price_keeps_the_downgrade_scheduled(
    db_session: AsyncSession, price_id: str | None
) -> None:
    # Stripe drafts the renewal ~1h before charging it; a price swap in that window only
    # applies to the next cycle, so this paid cycle is still the current plan's.
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    svc = _make_service(db_session, MockStripeClient(), redis)
    host_id = f"renew_old_{price_id}"
    await _create_host(db_session, host_id=host_id, plan_code="BUSINESS", external_sub_id=host_id)
    pro_plan = await _schedule_pro_downgrade(db_session, host_id)
    invoice = (
        _priced_renewal_invoice(host_id, f"in_{host_id}", price_id)
        if price_id is not None
        else _renewal_invoice(host_id, f"in_{host_id}")
    )

    result = await svc.handle_stripe_webhook(invoice, None)

    assert result.processed is True
    sub = await _load_sub(db_session, host_id)
    business = await PlanRepository(session=db_session).get_plan_by_code("BUSINESS")
    assert business is not None
    assert (sub.plan_id, sub.scheduled_plan_id) == (business.id, pro_plan.id)
    wallet = await WalletRepository(session=db_session).get_by_host_id(host_id)
    assert wallet is not None
    assert wallet.plan_credits == Decimal(business.monthly_credits)
    await redis.aclose()


async def test_past_due_host_may_check_out_a_lower_plan(db_session: AsyncSession) -> None:
    # The unpaid PAST_DUE period has nothing to forfeit, so checkout may switch plans now.
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    svc = _make_service(db_session, MockStripeClient(), redis)
    host = await _create_host(
        db_session, host_id="past_due_down", plan_code="BUSINESS", external_sub_id="sub_pdd"
    )
    await db_session.execute(
        update(Subscription)
        .where(Subscription.host_id == "past_due_down")
        .values(status="PAST_DUE", past_due_since=datetime.now(UTC))
    )
    await db_session.commit()

    checkout = await svc.create_subscription_checkout(
        host, SubscriptionCheckoutRequest(planCode="PRO")
    )

    assert checkout.checkout_url
    await redis.aclose()


async def test_checkout_redelivery_skips_the_stripe_period_lookup(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    stripe = MockStripeClient()
    svc = _make_service(db_session, stripe, redis)
    host = await _create_host(
        db_session, host_id="redeliver", plan_code="FREE", stripe_customer_id="cus_redeliver"
    )
    checkout = await svc.create_subscription_checkout(
        host, SubscriptionCheckoutRequest(planCode="PRO")
    )
    lookups: list[str] = []
    real_lookup = stripe.retrieve_subscription_period

    async def _count(subscription_id: str):  # type: ignore[no-untyped-def]
        lookups.append(subscription_id)
        return await real_lookup(subscription_id)

    monkeypatch.setattr(stripe, "retrieve_subscription_period", _count)
    event = _event(
        "checkout.session.completed",
        {
            "id": checkout.session_id,
            "payment_status": "paid",
            "subscription": "sub_redeliver",
            "metadata": {
                "item_type": "plan",
                "host_id": host.id,
                "plan_code": "PRO",
                "transaction_id": checkout.transaction_id,
            },
        },
    )

    assert (await svc.handle_stripe_webhook(event, None)).processed is True
    assert (await svc.handle_stripe_webhook(event, None)).processed is False
    assert lookups == ["sub_redeliver"]
    await redis.aclose()


async def test_plan_checkout_falls_back_to_30_days_when_stripe_period_is_unavailable(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.core.exceptions import ServiceUnavailableException

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    stripe = MockStripeClient()
    svc = _make_service(db_session, stripe, redis)
    host = await _create_host(
        db_session, host_id="period_down", plan_code="FREE", stripe_customer_id="cus_pd"
    )
    checkout = await svc.create_subscription_checkout(
        host, SubscriptionCheckoutRequest(planCode="PRO")
    )

    async def _stripe_down(subscription_id: str) -> None:
        raise ServiceUnavailableException("Stripe unavailable")

    monkeypatch.setattr(stripe, "retrieve_subscription_period", _stripe_down)
    result = await svc.handle_stripe_webhook(
        _event(
            "checkout.session.completed",
            {
                "id": checkout.session_id,
                "payment_status": "paid",
                "subscription": "sub_period_down",
                "metadata": {
                    "item_type": "plan",
                    "host_id": host.id,
                    "plan_code": "PRO",
                    "transaction_id": checkout.transaction_id,
                },
            },
        ),
        None,
    )

    assert result.processed is True
    sub = await _load_sub(db_session, "period_down")
    start, end = ensure_utc(sub.current_period_start), ensure_utc(sub.current_period_end)
    assert end - start == timedelta(days=30)
    await redis.aclose()


def _failed_invoice(
    external_sub_id: str,
    invoice_id: str,
    *,
    period_start: datetime | None = None,
    status: str = "open",
) -> bytes:
    invoice: dict[str, object] = {
        "id": invoice_id,
        "subscription": external_sub_id,
        "status": status,
    }
    if period_start is not None:
        start = int(period_start.timestamp())
        invoice["lines"] = {"data": [{"period": {"start": start, "end": start + 30 * 86400}}]}
    return _event("invoice.payment_failed", invoice)


async def test_late_payment_failed_for_an_invoice_already_paid_keeps_the_plan_active(
    db_session: AsyncSession,
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    svc = _make_service(db_session, MockStripeClient(), redis)
    await _create_host(db_session, host_id="late_fail", plan_code="PRO", external_sub_id="sub_lf")
    # Stripe retried the card successfully; the earlier failure is delivered afterwards.
    assert (await svc.handle_stripe_webhook(_renewal_invoice("sub_lf", "in_lf"), None)).processed

    result = await svc.handle_stripe_webhook(_failed_invoice("sub_lf", "in_lf"), None)

    assert result.processed is False
    sub = await _load_sub(db_session, "late_fail")
    assert (sub.status, sub.past_due_since) == ("ACTIVE", None)
    await redis.aclose()


async def test_payment_failed_for_a_past_period_invoice_keeps_the_plan_active(
    db_session: AsyncSession,
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    svc = _make_service(db_session, MockStripeClient(), redis)
    await _create_host(db_session, host_id="old_fail", plan_code="PRO", external_sub_id="sub_of")

    result = await svc.handle_stripe_webhook(
        _failed_invoice("sub_of", "in_old", period_start=datetime.now(UTC) - timedelta(days=30)),
        None,
    )
    paid_snapshot = await svc.handle_stripe_webhook(
        _failed_invoice("sub_of", "in_paid", status="paid"), None
    )

    assert (result.processed, paid_snapshot.processed) == (False, False)
    sub = await _load_sub(db_session, "old_fail")
    assert (sub.status, sub.past_due_since) == ("ACTIVE", None)
    await redis.aclose()


async def test_payment_failed_for_the_next_period_starts_the_grace_period(
    db_session: AsyncSession,
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    svc = _make_service(db_session, MockStripeClient(), redis)
    await _create_host(db_session, host_id="new_fail", plan_code="PRO", external_sub_id="sub_nf")

    result = await svc.handle_stripe_webhook(
        _failed_invoice("sub_nf", "in_new", period_start=datetime.now(UTC) + timedelta(days=30)),
        None,
    )

    assert result.processed is True
    sub = await _load_sub(db_session, "new_fail")
    assert sub.status == "PAST_DUE"
    assert sub.past_due_since is not None
    await redis.aclose()


async def test_invoice_payment_failed_for_deleted_host_sends_no_past_due_email(
    db_session: AsyncSession,
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    stripe = MockStripeClient()
    ses = MockSesClient()
    svc = _service_with_mailer(db_session, stripe, redis, ses)
    await _create_host(
        db_session, host_id="failed_deleted", plan_code="PRO", external_sub_id="sub_fail_del"
    )
    await _mark_host_deleted(db_session, "failed_deleted")

    result = await svc.handle_stripe_webhook(
        _event("invoice.payment_failed", {"id": "in_fail_1", "subscription": "sub_fail_del"}),
        None,
    )

    assert result.processed is False
    sub = await _load_sub(db_session, "failed_deleted")
    assert sub.status == "CANCELLED"
    assert sub.past_due_since is None
    assert stripe.cancelled_subscriptions == ["sub_fail_del"]
    assert ses.sent_emails == []
    await redis.aclose()


async def test_plan_checkout_completed_after_deletion_cancels_new_subscription(
    db_session: AsyncSession,
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    stripe = MockStripeClient()
    ses = MockSesClient()
    svc = _service_with_mailer(db_session, stripe, redis, ses)
    host = await _create_host(
        db_session, host_id="late_checkout", plan_code="FREE", stripe_customer_id="cus_late"
    )
    checkout = await svc.create_subscription_checkout(
        host, SubscriptionCheckoutRequest(planCode="PRO")
    )
    # The host deletes the account while the hosted checkout page is still open.
    await _mark_host_deleted(db_session, "late_checkout", subscription_status="CANCELLED")

    result = await svc.handle_stripe_webhook(
        _event(
            "checkout.session.completed",
            {
                "id": checkout.session_id,
                "payment_status": "paid",
                "subscription": "sub_late_pro",
                "metadata": {
                    "item_type": "plan",
                    "host_id": host.id,
                    "plan_code": "PRO",
                    "transaction_id": checkout.transaction_id,
                },
            },
        ),
        None,
    )

    assert result.processed is False
    assert stripe.cancelled_subscriptions == ["sub_late_pro"]
    sub = await _load_sub(db_session, "late_checkout")
    assert sub.status == "CANCELLED"
    assert sub.external_subscription_id != "sub_late_pro"
    wallet = await WalletRepository(session=db_session).get_by_host_id("late_checkout")
    assert wallet is not None
    assert wallet.plan_credits == Decimal("0.00")
    assert ses.sent_emails == []
    await redis.aclose()


async def test_topup_checkout_completed_after_deletion_grants_no_credit_or_email(
    db_session: AsyncSession,
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    stripe = MockStripeClient()
    ses = MockSesClient()
    svc = _service_with_mailer(db_session, stripe, redis, ses)
    host = await _create_host(db_session, host_id="late_topup", stripe_customer_id="cus_lt")
    checkout = await svc.create_topup_checkout(host, WalletTopupRequest(packCode="PACK_S"))
    await _mark_host_deleted(db_session, "late_topup", subscription_status="CANCELLED")

    result = await svc.handle_stripe_webhook(
        _event(
            "checkout.session.completed",
            {
                "id": checkout.session_id,
                "payment_status": "paid",
                "metadata": {
                    "item_type": "pack",
                    "host_id": host.id,
                    "pack_code": "PACK_S",
                    "transaction_id": checkout.transaction_id,
                },
            },
        ),
        None,
    )

    assert result.processed is False
    wallet = await WalletRepository(session=db_session).get_by_host_id("late_topup")
    assert wallet is not None
    assert wallet.topup_credits == Decimal("0.00")
    assert ses.sent_emails == []
    await redis.aclose()


async def test_notify_host_skips_deleted_host_placeholder_address(
    db_session: AsyncSession,
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    ses = MockSesClient()
    svc = _service_with_mailer(db_session, MockStripeClient(), redis, ses)
    await _create_host(db_session, host_id="mail_deleted", plan_code="PRO")
    await _mark_host_deleted(db_session, "mail_deleted")

    await svc._notify_host(
        host_id="mail_deleted",
        event=NotificationEvent.STRIPE_PAST_DUE,
        dedup_key="past_due:mail_deleted",
        context={"planName": "Pro", "graceDays": "3"},
    )

    assert ses.sent_emails == []
    await redis.aclose()


async def test_legacy_deleted_host_stays_retryable_when_stripe_cancel_fails(
    db_session: AsyncSession,
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    stripe = MockStripeClient()
    svc = _make_service(db_session, stripe, redis)
    await _create_host(
        db_session, host_id="legacy_retry", plan_code="PRO", external_sub_id="sub_retry"
    )
    await _mark_host_deleted(db_session, "legacy_retry")
    real_cancel = stripe.cancel_subscription
    stripe.cancel_subscription = AsyncMock(  # type: ignore[method-assign]
        side_effect=ServiceUnavailableException("Stripe outage")
    )

    # A 5xx makes Stripe redeliver the webhook, so the cancel is retried later.
    with pytest.raises(DeletedHostSubscriptionCancelFailedException):
        await svc.handle_stripe_webhook(_renewal_invoice("sub_retry"), None)
    assert (await _load_sub(db_session, "legacy_retry")).status == "ACTIVE"

    stripe.cancel_subscription = real_cancel  # type: ignore[method-assign]
    result = await svc.handle_stripe_webhook(_renewal_invoice("sub_retry"), None)

    assert result.processed is False
    assert stripe.cancelled_subscriptions == ["sub_retry"]
    assert (await _load_sub(db_session, "legacy_retry")).status == "CANCELLED"
    await redis.aclose()


async def test_late_plan_checkout_stays_retryable_and_flags_refund_after_cancel(
    db_session: AsyncSession,
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    stripe = MockStripeClient()
    svc = _make_service(db_session, stripe, redis)
    host = await _create_host(
        db_session, host_id="late_retry", plan_code="FREE", stripe_customer_id="cus_lr"
    )
    checkout = await svc.create_subscription_checkout(
        host, SubscriptionCheckoutRequest(planCode="PRO")
    )
    await _mark_host_deleted(db_session, "late_retry", subscription_status="CANCELLED")
    payload = _event(
        "checkout.session.completed",
        {
            "id": checkout.session_id,
            "payment_status": "paid",
            "subscription": "sub_late_retry",
            "metadata": {
                "item_type": "plan",
                "host_id": host.id,
                "plan_code": "PRO",
                "transaction_id": checkout.transaction_id,
            },
        },
    )
    real_cancel = stripe.cancel_subscription
    stripe.cancel_subscription = AsyncMock(  # type: ignore[method-assign]
        side_effect=ServiceUnavailableException("Stripe outage")
    )

    with pytest.raises(DeletedHostSubscriptionCancelFailedException):
        await svc.handle_stripe_webhook(payload, None)

    stripe.cancel_subscription = real_cancel  # type: ignore[method-assign]
    result = await svc.handle_stripe_webhook(payload, None)

    assert result.processed is False
    assert stripe.cancelled_subscriptions == ["sub_late_retry"]
    db_session.expire_all()
    tx = await WalletRepository(session=db_session).get_transaction_by_provider_id(
        checkout.transaction_id
    )
    assert tx is not None
    assert tx.status == "PENDING"
    assert tx.metadata_json["refundRequired"] == "HOST_DELETED"
    assert tx.metadata_json["stripeSubscriptionId"] == "sub_late_retry"

    # Stripe may deliver the same event again; a flagged checkout is not re-cancelled.
    duplicate = await svc.handle_stripe_webhook(payload, None)
    assert duplicate.processed is False
    assert stripe.cancelled_subscriptions == ["sub_late_retry"]
    await redis.aclose()


def _mailing_service(
    db_session: AsyncSession,
    stripe: MockStripeClient,
    redis: fakeredis.aioredis.FakeRedis,
    ses: MockSesClient,
) -> PaymentService:
    base = _make_service(db_session, stripe, redis)
    return PaymentService(
        wallet_repo=base.wallet_repo,
        plan_repo=base.plan_repo,
        user_repo=base.user_repo,
        entitlement_guard=base.entitlement_guard,
        wallet_service=base.wallet_service,
        stripe_client=stripe,
        redis_client=redis,
        notification_service=NotificationService(ses_client=ses, app_url="https://app.test"),
    )


async def _seed_pending_auto_topup(
    db_session: AsyncSession, *, host_id: str, tx_ref: str = "autotopup_pending_1"
) -> None:
    await _create_host(db_session, host_id=host_id, stripe_customer_id=f"cus_{host_id}")
    pack = await PlanRepository(session=db_session).get_credit_pack_by_code("PACK_S")
    assert pack is not None
    wallet = await WalletRepository(session=db_session).get_by_host_id(host_id)
    assert wallet is not None
    wallet.auto_topup_enabled = True
    wallet.auto_topup_pack_id = pack.id
    wallet.auto_topup_threshold_credits = Decimal("500.00")
    wallet.default_payment_method_id = "pm_auto"
    db_session.add(
        PaymentTransaction(
            host_id=host_id,
            transaction_id=tx_ref,
            type="AUTO_TOP_UP",
            provider="STRIPE",
            amount=Decimal("1100.00"),
            credits_granted=Decimal("1100.00"),
            bonus_credits=Decimal("100.00"),
            bucket="TOPUP",
            credit_pack_id=pack.id,
            status="PENDING",
            metadata_json={"amountUsd": "10.00", "packCode": "PACK_S", "bonusPct": 10},
        )
    )
    await db_session.commit()


def _intent_event(event_type: str, tx_ref: str, **extra: object) -> bytes:
    obj: dict[str, object] = {"id": "pi_webhook_1", "metadata": {"transaction_id": tx_ref}}
    obj.update(extra)
    return json.dumps({"type": event_type, "data": {"object": obj}}).encode()


async def _auto_tx(db_session: AsyncSession, tx_ref: str) -> PaymentTransaction:
    db_session.expire_all()
    tx = await WalletRepository(session=db_session).get_transaction_by_provider_id(tx_ref)
    assert tx is not None
    return tx


async def test_payment_intent_succeeded_settles_pending_auto_topup_exactly_once(
    db_session: AsyncSession,
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    ses = MockSesClient()
    svc = _mailing_service(db_session, MockStripeClient(), redis, ses)
    await _seed_pending_auto_topup(db_session, host_id="auto_settle_ok")
    event = _intent_event("payment_intent.succeeded", "autotopup_pending_1")

    first = await svc.handle_stripe_webhook(event, None)
    duplicate = await svc.handle_stripe_webhook(event, None)

    assert first.processed is True
    assert duplicate.processed is False
    tx = await _auto_tx(db_session, "autotopup_pending_1")
    assert tx.status == "SUCCEEDED"
    assert tx.completed_at is not None
    assert tx.metadata_json["stripePaymentIntentId"] == "pi_webhook_1"
    wallet = await WalletRepository(session=db_session).get_by_host_id("auto_settle_ok")
    assert wallet is not None
    assert wallet.topup_credits == Decimal("1100.00")
    ledgers = await PlanRepository(session=db_session).list_credit_ledger("auto_settle_ok")
    assert [row.event_type for row in ledgers].count("GRANT_AUTO_TOPUP") == 1
    assert len(ses.sent_emails) == 1
    await redis.aclose()


async def test_payment_intent_failed_marks_auto_topup_failed_and_pauses_it(
    db_session: AsyncSession,
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    ses = MockSesClient()
    svc = _mailing_service(db_session, MockStripeClient(), redis, ses)
    await _seed_pending_auto_topup(db_session, host_id="auto_settle_fail")

    result = await svc.handle_stripe_webhook(
        _intent_event(
            "payment_intent.payment_failed",
            "autotopup_pending_1",
            last_payment_error={"message": "Your card has insufficient funds."},
        ),
        None,
    )

    assert result.processed is True
    tx = await _auto_tx(db_session, "autotopup_pending_1")
    assert tx.status == "FAILED"
    assert tx.credits_granted == Decimal("0.00")
    assert tx.bonus_credits == Decimal("0.00")
    assert tx.metadata_json["error"] == "Your card has insufficient funds."
    wallet = await WalletRepository(session=db_session).get_by_host_id("auto_settle_fail")
    assert wallet is not None
    assert wallet.auto_topup_enabled is False
    assert wallet.topup_credits == Decimal("0.00")
    assert len(ses.sent_emails) == 1
    await redis.aclose()


async def test_payment_intent_events_ignore_non_auto_topup_and_unknown_transactions(
    db_session: AsyncSession,
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    stripe = MockStripeClient()
    svc = _make_service(db_session, stripe, redis)
    host = await _create_host(db_session, host_id="auto_ignore", stripe_customer_id="cus_ign")
    # Checkout top-ups settle through checkout.session.completed, never through the intent.
    checkout = await svc.create_topup_checkout(host, WalletTopupRequest(packCode="PACK_S"))

    checkout_intent = await svc.handle_stripe_webhook(
        _intent_event("payment_intent.succeeded", checkout.transaction_id), None
    )
    unknown = await svc.handle_stripe_webhook(
        _intent_event("payment_intent.succeeded", "autotopup_missing"), None
    )
    no_metadata = await svc.handle_stripe_webhook(
        json.dumps(
            {"type": "payment_intent.succeeded", "data": {"object": {"id": "pi_x"}}}
        ).encode(),
        None,
    )

    assert checkout_intent.processed is False
    assert unknown.processed is False
    assert no_metadata.processed is False
    assert (await _auto_tx(db_session, checkout.transaction_id)).status == "PENDING"
    wallet = await WalletRepository(session=db_session).get_by_host_id("auto_ignore")
    assert wallet is not None
    assert wallet.topup_credits == Decimal("0.00")
    await redis.aclose()


async def test_settle_auto_topup_failed_does_not_override_succeeded_charge(
    db_session: AsyncSession,
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    svc = _make_service(db_session, MockStripeClient(), redis)
    await _seed_pending_auto_topup(db_session, host_id="auto_order")

    assert await svc.settle_auto_topup_succeeded("autotopup_pending_1", payment_intent_id="pi_ok")
    # A late or out-of-order failure event must not undo a confirmed charge.
    assert not await svc.settle_auto_topup_failed("autotopup_pending_1", reason="late")

    tx = await _auto_tx(db_session, "autotopup_pending_1")
    assert tx.status == "SUCCEEDED"
    wallet = await WalletRepository(session=db_session).get_by_host_id("auto_order")
    assert wallet is not None
    assert wallet.topup_credits == Decimal("1100.00")
    assert wallet.auto_topup_enabled is True
    await redis.aclose()


async def test_payment_intent_succeeded_recovers_auto_topup_wrongly_marked_failed(
    db_session: AsyncSession,
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    svc = _make_service(db_session, MockStripeClient(), redis)
    await _seed_pending_auto_topup(db_session, host_id="auto_recover")
    # e.g. a replay hit an error that looked final, but Stripe had charged the first try.
    assert await svc.settle_auto_topup_failed("autotopup_pending_1", reason="looked final")
    event = _intent_event("payment_intent.succeeded", "autotopup_pending_1")

    recovered = await svc.handle_stripe_webhook(event, None)
    duplicate = await svc.handle_stripe_webhook(event, None)

    assert recovered.processed is True
    assert duplicate.processed is False
    tx = await _auto_tx(db_session, "autotopup_pending_1")
    assert tx.status == "SUCCEEDED"
    assert tx.credits_granted == Decimal("1100.00")
    assert tx.bonus_credits == Decimal("100.00")
    wallet = await WalletRepository(session=db_session).get_by_host_id("auto_recover")
    assert wallet is not None
    assert wallet.topup_credits == Decimal("1100.00")
    await redis.aclose()


async def test_payment_intent_succeeded_for_deleted_host_flags_refund_instead_of_crediting(
    db_session: AsyncSession,
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    ses = MockSesClient()
    svc = _mailing_service(db_session, MockStripeClient(), redis, ses)
    await _seed_pending_auto_topup(db_session, host_id="auto_deleted")
    # The host deleted the account while the charge was still unsettled.
    await _mark_host_deleted(db_session, "auto_deleted")
    event = _intent_event("payment_intent.succeeded", "autotopup_pending_1")

    first = await svc.handle_stripe_webhook(event, None)
    duplicate = await svc.handle_stripe_webhook(event, None)

    assert first.processed is False
    assert duplicate.processed is False
    tx = await _auto_tx(db_session, "autotopup_pending_1")
    assert tx.status == "PENDING"
    assert tx.metadata_json["refundRequired"] == "HOST_DELETED"
    assert tx.metadata_json["stripePaymentIntentId"] == "pi_webhook_1"
    wallet = await WalletRepository(session=db_session).get_by_host_id("auto_deleted")
    assert wallet is not None
    assert wallet.topup_credits == Decimal("0.00")
    assert ses.sent_emails == []
    await redis.aclose()


async def _seed_live_wallet(
    redis: fakeredis.aioredis.FakeRedis, host_id: str, *, promo: str, plan: str, topup: str
) -> str:
    """Seed the live Redis wallet a running room keeps ahead of PostgreSQL."""
    key = wallet_redis_key(host_id)
    total = Decimal(promo) + Decimal(plan) + Decimal(topup)
    await redis.hset(
        key, mapping={"promo": promo, "plan": plan, "topup": topup, "total": f"{total:.2f}"}
    )
    await redis.expire(key, 3600)
    return key


async def _set_pg_buckets(
    db_session: AsyncSession, host_id: str, *, plan: str, topup: str = "0.00"
) -> None:
    wallet = await WalletRepository(session=db_session).get_by_host_id(host_id, for_update=True)
    assert wallet is not None
    wallet.plan_credits = Decimal(plan)
    wallet.topup_credits = Decimal(topup)
    await db_session.commit()


async def test_invoice_paid_renewal_keeps_unflushed_live_usage_in_redis(
    db_session: AsyncSession,
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    svc = _make_service(db_session, MockStripeClient(), redis)
    await _create_host(db_session, host_id="live_renew", plan_code="PRO", external_sub_id="sub_lr")
    await _set_pg_buckets(db_session, "live_renew", plan="400.00")
    pro = await PlanRepository(session=db_session).get_plan_by_code("PRO")
    assert pro is not None
    # PG promo=200, plan=400; a live room has spent 250.00 Cr not flushed yet.
    key = await _seed_live_wallet(redis, "live_renew", promo="0.00", plan="350.00", topup="0.00")

    result = await svc.handle_stripe_webhook(_renewal_invoice("sub_lr"), None)

    assert result.processed is True
    monthly = Decimal(pro.monthly_credits)
    # The plan bucket is reset to the new cycle; the 50.00 spent from the old plan bucket
    # stays spent because the next flush deducts it from the new allocation.
    expected_plan = monthly - Decimal("50.00")
    assert await _live_buckets(redis, key) == {
        "promo": "0.00",
        "plan": f"{expected_plan:.2f}",
        "topup": "0.00",
        "total": f"{expected_plan:.2f}",
    }
    assert await redis.ttl(key) > 0
    await redis.aclose()


async def test_plan_checkout_keeps_unflushed_live_usage_in_redis(
    db_session: AsyncSession,
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    stripe = MockStripeClient()
    svc = _make_service(db_session, stripe, redis)
    host = await _create_host(
        db_session, host_id="live_upgrade", plan_code="PRO", stripe_customer_id="cus_lu"
    )
    await _set_pg_buckets(db_session, "live_upgrade", plan="400.00", topup="100.00")
    business = await PlanRepository(session=db_session).get_plan_by_code("BUSINESS")
    assert business is not None
    checkout = await svc.create_subscription_checkout(
        host, SubscriptionCheckoutRequest(planCode="BUSINESS")
    )
    # PG promo=200, plan=400, topup=100; 230.00 Cr spent live (200 promo + 30 plan).
    key = await _seed_live_wallet(
        redis, "live_upgrade", promo="0.00", plan="370.00", topup="100.00"
    )

    result = await svc.handle_stripe_webhook(
        _event(
            "checkout.session.completed",
            {
                "id": checkout.session_id,
                "payment_status": "paid",
                "subscription": "sub_live_biz",
                "metadata": {
                    "item_type": "plan",
                    "host_id": host.id,
                    "plan_code": "BUSINESS",
                    "transaction_id": checkout.transaction_id,
                },
            },
        ),
        None,
    )

    assert result.processed is True
    expected_plan = Decimal(business.monthly_credits) - Decimal("30.00")
    live = await redis.hgetall(key)
    assert live["plan"] == f"{expected_plan:.2f}"
    assert live["topup"] == "100.00"
    assert live["total"] == f"{expected_plan + Decimal('100.00'):.2f}"
    await redis.aclose()


async def test_subscription_deleted_keeps_unflushed_live_usage_in_redis(
    db_session: AsyncSession,
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    svc = _make_service(db_session, MockStripeClient(), redis)
    await _create_host(db_session, host_id="live_cancel", plan_code="PRO", external_sub_id="sub_lc")
    await _set_pg_buckets(db_session, "live_cancel", plan="400.00", topup="100.00")
    # PG promo=200, plan=400, topup=100; 250.00 Cr spent live (200 promo + 50 plan).
    key = await _seed_live_wallet(redis, "live_cancel", promo="0.00", plan="350.00", topup="100.00")

    result = await svc.handle_stripe_webhook(
        _event("customer.subscription.deleted", {"id": "sub_lc"}), None
    )

    assert result.processed is True
    # Plan credits expire; the next flush takes the 50.00 still owed from topup.
    assert await _live_buckets(redis, key) == {
        "promo": "0.00",
        "plan": "0.00",
        "topup": "50.00",
        "total": "50.00",
    }
    await redis.aclose()


async def test_plan_checkout_delta_uses_its_own_wallet_version_not_a_later_reread(
    db_session: AsyncSession,
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    stripe = MockStripeClient()
    svc = _make_service(db_session, stripe, redis)
    host = await _create_host(
        db_session,
        host_id="live_version",
        plan_code="PRO",
        stripe_customer_id="cus_lv",
        external_sub_id="sub_lv_old",
    )
    checkout = await svc.create_subscription_checkout(
        host, SubscriptionCheckoutRequest(planCode="BUSINESS")
    )
    real_cancel = stripe.cancel_subscription

    async def room_starts_and_flushes_during_cancel(sub_id: str) -> None:
        # Between the checkout commit and its Redis delta: a room seeds the live wallet from
        # PostgreSQL (already holding the new plan), then another room's flush commits.
        async with TestSessionFactory() as room_db:
            fresh = await WalletRepository(session=room_db).get_by_host_id("live_version")
            assert fresh is not None
            await RedisWalletLedger(redis).ensure_initialized(
                host_id="live_version",
                room_id="rm-live-version",
                promo=fresh.promo_credits,
                plan=fresh.plan_credits,
                topup=fresh.topup_credits,
                version=fresh.version,
            )
            await WalletRepository(session=room_db).deduct_credits_atomic(
                "live_version", Decimal("30.00")
            )
            await room_db.commit()
        # The webhook session no longer holds its wallet object (as after garbage collection).
        db_session.expunge_all()
        await real_cancel(sub_id)

    stripe.cancel_subscription = room_starts_and_flushes_during_cancel  # type: ignore[method-assign]

    result = await svc.handle_stripe_webhook(
        _event(
            "checkout.session.completed",
            {
                "id": checkout.session_id,
                "payment_status": "paid",
                "subscription": "sub_lv_new",
                "metadata": {
                    "item_type": "plan",
                    "host_id": host.id,
                    "plan_code": "BUSINESS",
                    "transaction_id": checkout.transaction_id,
                },
            },
        ),
        None,
    )

    assert result.processed is True
    business = await PlanRepository(session=db_session).get_plan_by_code("BUSINESS")
    assert business is not None
    # Seeded with promo 200 + the BUSINESS allocation; the seed already holds the grant,
    # so the delta must not add it again (the 30.00 flush never touched the live hash).
    live = await redis.hgetall(wallet_redis_key("live_version"))
    assert Decimal(live["plan"]) == Decimal(business.monthly_credits)
    assert Decimal(live["total"]) == Decimal(business.monthly_credits) + Decimal("200.00")
    await redis.aclose()


async def test_renewal_with_a_scheduled_free_plan_keeps_the_current_plan(
    db_session: AsyncSession,
) -> None:
    # A scheduled FREE is a cancellation; a renewal Stripe still billed renews the paid plan.
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    svc = _make_service(db_session, MockStripeClient(), redis)
    await _create_host(db_session, host_id="renew_free", plan_code="PRO", external_sub_id="sub_rf")
    plan_repo = PlanRepository(session=db_session)
    free_plan, pro_plan = (
        await plan_repo.get_plan_by_code("FREE"),
        await plan_repo.get_plan_by_code("PRO"),
    )
    assert free_plan is not None and pro_plan is not None
    await db_session.execute(
        update(Subscription)
        .where(Subscription.host_id == "renew_free")
        .values(scheduled_plan_id=free_plan.id)
    )
    await db_session.commit()

    result = await svc.handle_stripe_webhook(_renewal_invoice("sub_rf", "in_rf"), None)

    assert result.processed is True
    sub = await _load_sub(db_session, "renew_free")
    assert (sub.plan_id, sub.scheduled_plan_id) == (pro_plan.id, None)
    await redis.aclose()


async def test_payment_failed_without_a_line_period_starts_the_grace_period(
    db_session: AsyncSession,
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    svc = _make_service(db_session, MockStripeClient(), redis)
    await _create_host(db_session, host_id="fail_np", plan_code="PRO", external_sub_id="sub_fnp")

    result = await svc.handle_stripe_webhook(_failed_invoice("sub_fnp", "in_fnp"), None)

    assert result.processed is True
    assert (await _load_sub(db_session, "fail_np")).status == "PAST_DUE"
    await redis.aclose()


async def test_invoice_paid_ignores_non_cycle_billing_reasons(
    db_session: AsyncSession,
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    svc = _make_service(db_session, MockStripeClient(), redis)
    await _create_host(db_session, host_id="sub_upd", plan_code="PRO", external_sub_id="sub_upd_1")
    wallet_before = await WalletRepository(session=db_session).get_by_host_id("sub_upd")
    assert wallet_before is not None
    initial_plan_credits = wallet_before.plan_credits

    result = await svc.handle_stripe_webhook(
        _event(
            "invoice.paid",
            {
                "id": "in_upd_1",
                "subscription": "sub_upd_1",
                "billing_reason": "subscription_update",
                "amount_paid": 500,
            },
        ),
        None,
    )

    assert result.processed is False
    db_session.expire_all()
    wallet_after = await WalletRepository(session=db_session).get_by_host_id("sub_upd")
    assert wallet_after is not None
    assert wallet_after.plan_credits == initial_plan_credits
    await redis.aclose()


async def test_checkout_session_expired_cancels_pending_transaction_only(
    db_session: AsyncSession,
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    svc = _make_service(db_session, MockStripeClient(), redis)
    host = await _create_host(db_session, host_id="chk_exp", stripe_customer_id="cus_chk_exp")

    checkout = await svc.create_topup_checkout(host, WalletTopupRequest(packCode="PACK_S"))
    expired_event = _event(
        "checkout.session.expired",
        {"id": checkout.session_id, "metadata": {"transaction_id": checkout.transaction_id}},
    )
    first = await svc.handle_stripe_webhook(expired_event, None)
    second = await svc.handle_stripe_webhook(expired_event, None)

    assert first.processed is True
    assert second.processed is False
    db_session.expire_all()
    tx = await WalletRepository(session=db_session).get_transaction_by_provider_id(
        checkout.transaction_id
    )
    assert tx is not None
    assert tx.status == "CANCELLED"
    assert tx.completed_at is not None
    assert tx.metadata_json.get("expiredReason") == "checkout_session_expired"

    # An already-SUCCEEDED transaction must never be downgraded by a late expired event.
    succeeded_checkout = await svc.create_topup_checkout(
        host, WalletTopupRequest(packCode="PACK_S")
    )
    succeeded_tx = await WalletRepository(session=db_session).get_transaction_by_provider_id(
        succeeded_checkout.transaction_id
    )
    assert succeeded_tx is not None
    succeeded_tx.status = "SUCCEEDED"
    await db_session.commit()

    ignored = await svc.handle_stripe_webhook(
        _event(
            "checkout.session.expired",
            {
                "id": succeeded_checkout.session_id,
                "metadata": {"transaction_id": succeeded_checkout.transaction_id},
            },
        ),
        None,
    )
    assert ignored.processed is False
    db_session.expire_all()
    refetched = await WalletRepository(session=db_session).get_transaction_by_provider_id(
        succeeded_checkout.transaction_id
    )
    assert refetched is not None and refetched.status == "SUCCEEDED"
    await redis.aclose()


@pytest.mark.asyncio
async def test_stale_invoice_paid_for_older_period_is_ignored(db_session: AsyncSession) -> None:
    """Fix 5A: late invoice.paid from an earlier billing cycle must not overwrite current cycle."""
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    stripe = MockStripeClient()
    await _create_host(
        db_session,
        host_id="host_stale_inv",
        plan_code="PRO",
        stripe_customer_id="cus_stale_inv",
        external_sub_id="sub_stale_inv",
    )
    sub = await _load_sub(db_session, "host_stale_inv")
    current_start = datetime(2026, 12, 1, tzinfo=UTC)
    current_end = datetime(2027, 1, 1, tzinfo=UTC)
    sub.current_period_start = current_start
    sub.current_period_end = current_end

    wallet = (
        await db_session.execute(select(Wallet).where(Wallet.host_id == "host_stale_inv"))
    ).scalar_one()
    wallet.plan_credits = Decimal("123.45")
    await db_session.commit()

    older_start = datetime(2026, 11, 1, tzinfo=UTC)
    older_end = datetime(2026, 12, 1, tzinfo=UTC)
    stale_payload = _event(
        "invoice.paid",
        {
            "id": "in_older_cycle_001",
            "subscription": "sub_stale_inv",
            "billing_reason": "subscription_cycle",
            "amount_paid": 1900,
            "lines": {
                "data": [
                    {
                        "period": {
                            "start": int(older_start.timestamp()),
                            "end": int(older_end.timestamp()),
                        }
                    }
                ]
            },
        },
    )

    svc = _make_service(db_session, stripe, redis)
    result = await svc.handle_stripe_webhook(stale_payload, None)
    assert result.processed is False

    refreshed_sub = await _load_sub(db_session, "host_stale_inv")
    assert refreshed_sub.current_period_start is not None
    assert refreshed_sub.current_period_end is not None
    assert ensure_utc(refreshed_sub.current_period_start) == current_start
    assert ensure_utc(refreshed_sub.current_period_end) == current_end

    refreshed_wallet = (
        await db_session.execute(select(Wallet).where(Wallet.host_id == "host_stale_inv"))
    ).scalar_one()
    assert refreshed_wallet.plan_credits == Decimal("123.45")

    # Equal period_start boundary (== current_start) with distinct invoice_id is also ignored.
    equal_payload = _event(
        "invoice.paid",
        {
            "id": "in_equal_cycle_002",
            "subscription": "sub_stale_inv",
            "billing_reason": "subscription_cycle",
            "amount_paid": 1900,
            "lines": {
                "data": [
                    {
                        "period": {
                            "start": int(current_start.timestamp()),
                            "end": int(current_end.timestamp()),
                        }
                    }
                ]
            },
        },
    )
    equal_result = await svc.handle_stripe_webhook(equal_payload, None)
    assert equal_result.processed is False
    await redis.aclose()


@pytest.mark.asyncio
async def test_concurrent_duplicate_invoice_paid_grants_credits_once() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    stripe = MockStripeClient()
    async with TestSessionFactory() as db:
        await _create_host(
            db,
            host_id="host_conc_inv",
            plan_code="PRO",
            stripe_customer_id="cus_conc_inv",
            external_sub_id="sub_conc_inv",
        )
        await db.commit()

    payload = _renewal_invoice("sub_conc_inv", invoice_id="in_conc_001")

    async def _deliver() -> bool:
        async with TestSessionFactory() as session:
            svc = _make_service(session, stripe, redis)
            res = await svc.handle_stripe_webhook(payload, None)
            return res.processed

    r1, r2 = await asyncio.gather(_deliver(), _deliver())
    assert sorted([r1, r2]) == [False, True]

    async with TestSessionFactory() as db:
        txs = (
            (
                await db.execute(
                    select(PaymentTransaction).where(
                        PaymentTransaction.transaction_id == "stripe_inv_in_conc_001"
                    )
                )
            )
            .scalars()
            .all()
        )
        assert len(txs) == 1
    await redis.aclose()


@pytest.mark.asyncio
async def test_concurrent_duplicate_payment_intent_idempotency(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify payment_intent.succeeded acquires FOR UPDATE and ignores already-settled rows."""
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    stripe = MockStripeClient()
    for_update_calls: list[bool] = []
    orig_get_tx = WalletRepository.get_transaction_by_provider_id

    async def _spy_get_tx(
        self: WalletRepository, transaction_id: str, *, for_update: bool = False
    ) -> PaymentTransaction | None:
        for_update_calls.append(for_update)
        return await orig_get_tx(self, transaction_id, for_update=for_update)

    monkeypatch.setattr(WalletRepository, "get_transaction_by_provider_id", _spy_get_tx)
    await _create_host(db_session, host_id="host_conc_pi", plan_code="BUSINESS")
    pack = (
        await db_session.execute(select(CreditPack).where(CreditPack.code == "PACK_S"))
    ).scalar_one()
    tx = PaymentTransaction(
        host_id="host_conc_pi",
        transaction_id="autotopup_conc_pi_1",
        type="AUTO_TOP_UP",
        provider="STRIPE",
        amount=Decimal("25.00"),
        credits_granted=Decimal(pack.base_credits),
        bonus_credits=Decimal("0.00"),
        bucket="TOPUP",
        credit_pack_id=pack.id,
        status="PENDING",
        metadata_json={"packCode": "PACK_S", "bonusPct": 0},
    )
    db_session.add(tx)
    await db_session.commit()

    payload = _intent_event(
        "payment_intent.succeeded",
        "autotopup_conc_pi_1",
        intent_id="pi_conc_1",
    )

    svc1 = _make_service(db_session, stripe, redis)
    first = await svc1.handle_stripe_webhook(payload, None)
    assert first.processed is True

    # Second concurrent delivery on an independent session sees SUCCEEDED and is a no-op.
    async with TestSessionFactory() as session2:
        svc2 = _make_service(session2, stripe, redis)
        second = await svc2.handle_stripe_webhook(payload, None)
        assert second.processed is False

    expected_credits = Decimal(pack.base_credits)
    db_session.expire_all()
    wallet = (
        await db_session.execute(select(Wallet).where(Wallet.host_id == "host_conc_pi"))
    ).scalar_one()
    assert wallet.topup_credits == expected_credits
    assert for_update_calls == [True, True]
    await redis.aclose()


async def test_stripe_promo_checkout_webhook_reconciles_amount_and_records_redemption(
    db_session: AsyncSession,
) -> None:
    from app.models.user import UserProfile
    from app.models.wallet import PromoCode, PromoRedemption
    from app.schemas.requests.wallet import PromoPreviewRequest, WalletTopupRequest

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    stripe = MockStripeClient()
    host = User(id="host_spromo_1", email="host_spromo_1@example.com", role="HOST", status="ACTIVE")
    profile = UserProfile(user_id=host.id, full_name="Host Spromo")
    wallet = Wallet(host_id=host.id)
    pack = CreditPack(
        code="PACK_S_SP",
        name="Starter Pack",
        base_credits=Decimal("1000.00"),
        price_usd=Decimal("10.00"),
        is_active=True,
        sort_order=1,
    )
    promo = PromoCode(
        code="PACK20",
        promo_type="STRIPE_DISCOUNT",
        credit_amount=Decimal("0.00"),
        discount_type="PERCENT",
        discount_value=Decimal("20.00"),
        applies_to="TOPUP",
        duration="once",
        stripe_coupon_id="cpn_mock_p20",
        stripe_promotion_code_id="promo_mock_p20",
        max_redemptions=5,
        redemptions_count=0,
        is_active=True,
    )
    db_session.add_all([host, profile, wallet, pack, promo])
    await db_session.commit()
    promo_id = promo.id

    svc = _make_service(db_session, stripe, redis)
    preview = await svc.preview_stripe_promo(
        host, PromoPreviewRequest(code="pack20", itemType="TOPUP")
    )
    item = next(i for i in preview.items if i.item_code == "PACK_S_SP")
    assert item.eligible is True
    assert item.original_amount_usd == Decimal("10.00")
    assert item.discount_amount_usd == Decimal("2.00")
    assert item.final_amount_usd == Decimal("8.00")

    checkout = await svc.create_topup_checkout(
        host, WalletTopupRequest(packCode="PACK_S_SP", provider="STRIPE", promoCode="PACK20")
    )
    assert checkout.amount_usd == Decimal("8.00")
    assert stripe.checkout_sessions[-1]["promotion_code_id"] == "promo_mock_p20"

    event_payload = json.dumps(
        {
            "type": "checkout.session.completed",
            "data": {
                "object": {
                    "id": checkout.session_id,
                    "payment_status": "paid",
                    "amount_total": 800,
                    "payment_intent": "pi_mock_disc_1",
                    "metadata": {
                        "item_type": "pack",
                        "host_id": host.id,
                        "pack_code": "PACK_S_SP",
                        "transaction_id": checkout.transaction_id,
                    },
                }
            },
        }
    ).encode("utf-8")
    res = await svc.handle_stripe_webhook(event_payload, None)
    assert res.processed is True

    db_session.expire_all()
    tx = (
        await db_session.execute(
            select(PaymentTransaction).where(
                PaymentTransaction.transaction_id == checkout.transaction_id
            )
        )
    ).scalar_one()
    assert tx.status == "SUCCEEDED"
    assert tx.metadata_json["amountUsd"] == "8.00"
    assert tx.metadata_json["stripePaymentIntentId"] == "pi_mock_disc_1"

    refreshed_promo = (
        await db_session.execute(select(PromoCode).where(PromoCode.id == promo_id))
    ).scalar_one()
    assert refreshed_promo.redemptions_count == 1
    redemptions = (
        await db_session.execute(
            select(PromoRedemption).where(PromoRedemption.promo_code_id == promo_id)
        )
    ).scalars().all()
    assert len(redemptions) == 1
    await redis.aclose()


async def _seed_topup_promo_host(
    db_session: AsyncSession, host_id: str, *, promo_code: str, max_redemptions: int = 5
) -> User:
    from app.models.user import UserProfile
    from app.models.wallet import PromoCode

    host = User(id=host_id, email=f"{host_id}@example.com", role="HOST", status="ACTIVE")
    db_session.add_all(
        [
            host,
            UserProfile(user_id=host.id, full_name="Promo Host"),
            Wallet(host_id=host.id),
            CreditPack(
                code=f"PK_S_{promo_code}",
                name="Small",
                base_credits=Decimal("1000.00"),
                price_usd=Decimal("10.00"),
                is_active=True,
                sort_order=1,
            ),
            CreditPack(
                code=f"PK_L_{promo_code}",
                name="Large",
                base_credits=Decimal("6000.00"),
                price_usd=Decimal("50.00"),
                is_active=True,
                sort_order=2,
            ),
            PromoCode(
                code=promo_code,
                promo_type="STRIPE_DISCOUNT",
                credit_amount=Decimal("0.00"),
                discount_type="PERCENT",
                discount_value=Decimal("20.00"),
                applies_to="TOPUP",
                min_amount_usd=Decimal("20.00"),
                duration="once",
                stripe_coupon_id=f"cpn_{promo_code}",
                stripe_promotion_code_id=f"promo_{promo_code}",
                max_redemptions=max_redemptions,
                is_active=True,
            ),
        ]
    )
    await db_session.commit()
    return host


async def _tx_status(db_session: AsyncSession, transaction_id: str) -> str:
    db_session.expire_all()
    tx = (
        await db_session.execute(
            select(PaymentTransaction).where(PaymentTransaction.transaction_id == transaction_id)
        )
    ).scalar_one()
    return tx.status


async def test_preview_stripe_promo_prices_every_pack_and_ignores_own_pending(
    db_session: AsyncSession,
) -> None:
    from app.schemas.requests.wallet import PromoPreviewRequest, WalletTopupRequest

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    host = await _seed_topup_promo_host(db_session, "host_prev_all", promo_code="PREVALL")
    svc = _make_service(db_session, MockStripeClient(), redis)
    await svc.create_topup_checkout(
        host, WalletTopupRequest(packCode="PK_L_PREVALL", provider="STRIPE", promoCode="PREVALL")
    )

    preview = await svc.preview_stripe_promo(
        host, PromoPreviewRequest(code="prevall", itemType="TOPUP")
    )
    assert preview.item_type == "TOPUP"
    items = {i.item_code: i for i in preview.items}
    small, large = items["PK_S_PREVALL"], items["PK_L_PREVALL"]
    assert (small.eligible, small.reason_code) == (False, "PROMO_CODE_MIN_AMOUNT_NOT_MET")
    assert (small.discount_amount_usd, small.final_amount_usd) == (
        Decimal("0.00"),
        Decimal("10.00"),
    )
    assert (large.eligible, large.reason_code) == (True, None)
    assert (large.discount_amount_usd, large.final_amount_usd) == (
        Decimal("10.00"),
        Decimal("40.00"),
    )
    await redis.aclose()


async def test_promo_checkout_retry_expires_previous_open_session(
    db_session: AsyncSession,
) -> None:
    from app.schemas.requests.wallet import WalletTopupRequest

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    stripe = MockStripeClient()
    host = await _seed_topup_promo_host(
        db_session, "host_retry_exp", promo_code="RETRY1", max_redemptions=1
    )
    svc = _make_service(db_session, stripe, redis)
    req = WalletTopupRequest(packCode="PK_L_RETRY1", provider="STRIPE", promoCode="RETRY1")

    first = await svc.create_topup_checkout(host, req)
    # Host pressed Back on Stripe and checks out again with the same single-use code.
    second = await svc.create_topup_checkout(host, req)

    assert second.session_id != first.session_id
    sessions = {item["id"]: item["status"] for item in stripe.checkout_sessions}
    assert sessions == {first.session_id: "expired", second.session_id: "open"}
    assert await _tx_status(db_session, first.transaction_id) == "CANCELLED"
    assert await _tx_status(db_session, second.transaction_id) == "PENDING"
    await redis.aclose()


async def test_promo_checkout_retry_after_paid_session_stays_blocked(
    db_session: AsyncSession,
) -> None:
    from app.core.exceptions import PromoCodeCheckoutPendingException
    from app.schemas.requests.wallet import WalletTopupRequest

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    stripe = MockStripeClient()
    host = await _seed_topup_promo_host(db_session, "host_retry_paid", promo_code="RETRY2")
    svc = _make_service(db_session, stripe, redis)
    req = WalletTopupRequest(packCode="PK_L_RETRY2", provider="STRIPE", promoCode="RETRY2")

    first = await svc.create_topup_checkout(host, req)
    # Paid in another tab; the completion webhook has not arrived yet.
    stripe.mark_checkout_session_complete(first.session_id)

    with pytest.raises(PromoCodeCheckoutPendingException):
        await svc.create_topup_checkout(host, req)
    assert await _tx_status(db_session, first.transaction_id) == "PENDING"
    assert len(stripe.checkout_sessions) == 1
    await redis.aclose()


async def test_promo_checkout_marks_reservation_failed_when_stripe_rejects_session(
    db_session: AsyncSession,
) -> None:
    from app.core.exceptions import ServiceUnavailableException
    from app.schemas.requests.wallet import WalletTopupRequest

    class FailingCheckoutStripe(MockStripeClient):
        async def create_checkout_session(self, **kwargs: object) -> object:  # type: ignore[override]
            raise ServiceUnavailableException("Stripe is down")

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    host = await _seed_topup_promo_host(
        db_session, "host_resv_fail", promo_code="RESVFAIL", max_redemptions=1
    )
    svc = _make_service(db_session, FailingCheckoutStripe(), redis)

    with pytest.raises(ServiceUnavailableException):
        await svc.create_topup_checkout(
            host,
            WalletTopupRequest(packCode="PK_L_RESVFAIL", provider="STRIPE", promoCode="RESVFAIL"),
        )

    db_session.expire_all()
    txs = (
        await db_session.execute(
            select(PaymentTransaction).where(PaymentTransaction.host_id == "host_resv_fail")
        )
    ).scalars().all()
    # The reservation was committed before the Stripe call and is released as FAILED,
    # so the single-use slot is free again instead of staying PENDING for 37 minutes.
    assert [tx.status for tx in txs] == ["FAILED"]
    await redis.aclose()


def _checkout_completed_event(session_id: str, tx_ref: str, host_id: str, pack_code: str) -> bytes:
    return json.dumps(
        {
            "type": "checkout.session.completed",
            "data": {
                "object": {
                    "id": session_id,
                    "payment_status": "paid",
                    "amount_total": 4000,
                    "currency": "usd",
                    "metadata": {
                        "item_type": "pack",
                        "host_id": host_id,
                        "pack_code": pack_code,
                        "transaction_id": tx_ref,
                    },
                }
            },
        }
    ).encode("utf-8")


async def test_promo_reused_by_same_host_is_flagged_not_recorded_twice(
    db_session: AsyncSession, caplog: pytest.LogCaptureFixture
) -> None:
    from app.models.wallet import PromoCode
    from app.schemas.requests.wallet import WalletTopupRequest

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    host = await _seed_topup_promo_host(db_session, "host_reuse", promo_code="REUSE1")
    host_id = host.id
    svc = _make_service(db_session, MockStripeClient(), redis)
    first = await svc.create_topup_checkout(
        host, WalletTopupRequest(packCode="PK_L_REUSE1", provider="STRIPE", promoCode="REUSE1")
    )
    await svc.handle_stripe_webhook(
        _checkout_completed_event(first.session_id, first.transaction_id, host_id, "PK_L_REUSE1"),
        None,
    )

    # An async payment that outlived the pending-lock window: a second PENDING checkout that
    # carries the same code completes after the first one already redeemed it.
    promo = (
        await db_session.execute(select(PromoCode).where(PromoCode.code == "REUSE1"))
    ).scalar_one()
    late = PaymentTransaction(
        host_id=host_id,
        transaction_id="topup_chk_late_reuse",
        type="TOP_UP",
        provider="STRIPE",
        amount=Decimal("6000.00"),
        credits_granted=Decimal("6000.00"),
        bonus_credits=Decimal("0.00"),
        bucket="TOPUP",
        status="PENDING",
        metadata_json={"promoCodeId": str(promo.id), "promoCode": "REUSE1", "amountUsd": "40.00"},
    )
    db_session.add(late)
    await db_session.commit()

    with caplog.at_level("WARNING"):
        res = await svc.handle_stripe_webhook(
            _checkout_completed_event(
                "cs_late_reuse", "topup_chk_late_reuse", host_id, "PK_L_REUSE1"
            ),
            None,
        )
    assert res.processed is True
    assert "used again by host host_reuse" in caplog.text

    db_session.expire_all()
    late_tx = (
        await db_session.execute(
            select(PaymentTransaction).where(
                PaymentTransaction.transaction_id == "topup_chk_late_reuse"
            )
        )
    ).scalar_one()
    assert late_tx.status == "SUCCEEDED"
    assert late_tx.metadata_json["promoRedemptionDuplicate"] is True
    refreshed = (
        await db_session.execute(select(PromoCode).where(PromoCode.code == "REUSE1"))
    ).scalar_one()
    assert refreshed.redemptions_count == 1
    await redis.aclose()


async def test_promo_code_rate_limit_per_host_and_fails_open(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    from redis.exceptions import ConnectionError as RedisConnectionError

    from app.core.exceptions import PromoPreviewRateLimitedException
    from app.services.payment_service import PROMO_CODE_CHECK_LIMIT_PER_MINUTE

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    svc = _make_service(db_session, MockStripeClient(), redis)
    now = datetime(2026, 12, 13, 10, 0, 15, tzinfo=UTC)

    for _ in range(PROMO_CODE_CHECK_LIMIT_PER_MINUTE):
        await svc._check_promo_code_rate_limit("host_rl", now=now)
    with pytest.raises(PromoPreviewRateLimitedException) as exc_info:
        await svc._check_promo_code_rate_limit("host_rl", now=now)
    assert exc_info.value.details == {"retryAfter": 45}
    # The window is per host and per minute.
    await svc._check_promo_code_rate_limit("host_other", now=now)
    await svc._check_promo_code_rate_limit("host_rl", now=now + timedelta(minutes=1))

    def broken_pipeline(*args: object, **kwargs: object) -> object:
        raise RedisConnectionError("redis down")

    monkeypatch.setattr(redis, "pipeline", broken_pipeline)
    await svc._check_promo_code_rate_limit("host_rl", now=now)
    await redis.aclose()


async def test_checkout_promo_code_spends_the_shared_rate_limit_budget(
    db_session: AsyncSession,
) -> None:
    from app.core.exceptions import (
        InvalidOrExpiredPromoCodeException,
        PromoPreviewRateLimitedException,
    )
    from app.schemas.requests.wallet import PromoPreviewRequest, WalletTopupRequest
    from app.services.payment_service import PROMO_CODE_CHECK_LIMIT_PER_MINUTE

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    host = await _seed_topup_promo_host(db_session, "host_rl_shared", promo_code="RLSHARED")
    svc = _make_service(db_session, MockStripeClient(), redis)

    # Probing through checkout with unknown codes uses up the budget...
    for attempt in range(PROMO_CODE_CHECK_LIMIT_PER_MINUTE):
        with pytest.raises(InvalidOrExpiredPromoCodeException):
            await svc.create_topup_checkout(
                host,
                WalletTopupRequest(
                    packCode="PK_L_RLSHARED", provider="STRIPE", promoCode=f"GUESS{attempt}"
                ),
            )
    # ...so both the next checkout and the next preview are throttled.
    with pytest.raises(PromoPreviewRateLimitedException):
        await svc.create_topup_checkout(
            host,
            WalletTopupRequest(packCode="PK_L_RLSHARED", provider="STRIPE", promoCode="RLSHARED"),
        )
    with pytest.raises(PromoPreviewRateLimitedException):
        await svc.preview_stripe_promo(host, PromoPreviewRequest(code="RLSHARED", itemType="TOPUP"))

    # Checkouts without a code are never throttled.
    plain = await svc.create_topup_checkout(
        host, WalletTopupRequest(packCode="PK_L_RLSHARED", provider="STRIPE")
    )
    assert plain.checkout_url
    await redis.aclose()


async def test_unrecorded_redemption_without_prior_use_is_not_flagged_as_reuse(
    db_session: AsyncSession,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.schemas.requests.wallet import WalletTopupRequest
    from app.services import payment_service as payment_service_module

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    host = await _seed_topup_promo_host(db_session, "host_norecord", promo_code="NOREC1")
    host_id = host.id
    svc = _make_service(db_session, MockStripeClient(), redis)
    checkout = await svc.create_topup_checkout(
        host, WalletTopupRequest(packCode="PK_L_NOREC1", provider="STRIPE", promoCode="NOREC1")
    )
    # Simulate an insert failure that is not the (promo, host) unique violation.
    monkeypatch.setattr(
        payment_service_module,
        "record_stripe_promo_redemption_idempotent",
        AsyncMock(return_value=False),
    )

    with caplog.at_level("ERROR"):
        await svc.handle_stripe_webhook(
            _checkout_completed_event(
                checkout.session_id, checkout.transaction_id, host_id, "PK_L_NOREC1"
            ),
            None,
        )
    assert "could not be recorded" in caplog.text

    db_session.expire_all()
    tx = (
        await db_session.execute(
            select(PaymentTransaction).where(
                PaymentTransaction.transaction_id == checkout.transaction_id
            )
        )
    ).scalar_one()
    assert tx.status == "SUCCEEDED"
    assert "promoRedemptionDuplicate" not in tx.metadata_json
    await redis.aclose()


async def _pending_tx(
    db_session: AsyncSession, host_id: str, tx_ref: str, *, provider: str
) -> PaymentTransaction:
    tx = PaymentTransaction(
        host_id=host_id,
        transaction_id=tx_ref,
        type="TOPUP",
        provider=provider,
        amount=Decimal("1000.00"),
        credits_granted=Decimal("1000.00"),
        bonus_credits=Decimal("0.00"),
        bucket="TOPUP",
        status="PENDING",
        metadata_json={"amountUsd": "10.00"},
    )
    db_session.add(tx)
    await db_session.commit()
    return tx


async def test_cancel_stripe_checkout_expires_session_and_cancels_row(
    db_session: AsyncSession,
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    stripe = MockStripeClient()
    host = await _seed_topup_promo_host(
        db_session, "host_cancel_ok", promo_code="CANCEL1", max_redemptions=1
    )
    host_id = host.id
    svc = _make_service(db_session, stripe, redis)
    checkout = await svc.create_topup_checkout(
        host, WalletTopupRequest(packCode="PK_L_CANCEL1", provider="STRIPE", promoCode="CANCEL1")
    )

    result = await svc.cancel_stripe_checkout(host_id, checkout.transaction_id)

    assert (result.transaction_id, result.status) == (checkout.transaction_id, "CANCELLED")
    assert [s["status"] for s in stripe.checkout_sessions] == ["expired"]
    db_session.expire_all()
    tx = (
        await db_session.execute(
            select(PaymentTransaction).where(
                PaymentTransaction.transaction_id == checkout.transaction_id
            )
        )
    ).scalar_one()
    assert tx.status == "CANCELLED"
    assert tx.completed_at is not None
    assert tx.metadata_json["expiredReason"] == "cancelled_by_host"
    # The single-use slot is free again for other hosts.
    assert await svc.wallet_repo.count_pending_stripe_promo_checkouts(
        UUID(tx.metadata_json["promoCodeId"])
    ) == 0
    await redis.aclose()


async def test_cancel_stripe_checkout_keeps_paid_session_pending(
    db_session: AsyncSession,
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    stripe = MockStripeClient()
    host = await _seed_topup_promo_host(db_session, "host_cancel_paid", promo_code="CANCEL2")
    host_id = host.id
    svc = _make_service(db_session, stripe, redis)
    checkout = await svc.create_topup_checkout(
        host, WalletTopupRequest(packCode="PK_L_CANCEL2", provider="STRIPE", promoCode="CANCEL2")
    )
    # Paid in another tab before the host landed on the cancel URL.
    stripe.mark_checkout_session_complete(checkout.session_id)

    result = await svc.cancel_stripe_checkout(host_id, checkout.transaction_id)

    assert result.status == "PENDING"
    assert await _tx_status(db_session, checkout.transaction_id) == "PENDING"
    await redis.aclose()


async def test_cancel_stripe_checkout_is_noop_for_settled_or_foreign_rows(
    db_session: AsyncSession,
) -> None:
    from app.core.exceptions import PaymentTransactionNotFoundException

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    stripe = MockStripeClient()
    stripe.expire_checkout_session = AsyncMock()  # type: ignore[method-assign]
    owner = await _create_host(db_session, host_id="host_cancel_owner", plan_code="FREE")
    other = await _create_host(db_session, host_id="host_cancel_other", plan_code="FREE")
    owner_id, other_id = owner.id, other.id
    svc = _make_service(db_session, stripe, redis)
    await _pending_tx(db_session, owner_id, "tx_cancel_stripe", provider="STRIPE")
    done = await _pending_tx(db_session, owner_id, "tx_cancel_done", provider="STRIPE")
    done.status = "CANCELLED"
    await db_session.commit()
    await _pending_tx(db_session, owner_id, "TR123456", provider="VIETQR")

    with pytest.raises(PaymentTransactionNotFoundException):
        await svc.cancel_stripe_checkout(other_id, "tx_cancel_stripe")
    with pytest.raises(PaymentTransactionNotFoundException):
        await svc.cancel_stripe_checkout(owner_id, "tx_missing")
    assert (await svc.cancel_stripe_checkout(owner_id, "tx_cancel_done")).status == "CANCELLED"
    assert (await svc.cancel_stripe_checkout(owner_id, "TR123456")).status == "PENDING"
    assert await _tx_status(db_session, "TR123456") == "PENDING"
    stripe.expire_checkout_session.assert_not_awaited()
    await redis.aclose()


async def test_cancel_stripe_checkout_skips_row_without_session_id(
    db_session: AsyncSession,
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    stripe = MockStripeClient()
    stripe.expire_checkout_session = AsyncMock()  # type: ignore[method-assign]
    host = await _create_host(db_session, host_id="host_cancel_inflight", plan_code="FREE")
    host_id = host.id
    svc = _make_service(db_session, stripe, redis)
    # Reservation committed, Stripe session not opened yet (concurrent create in flight).
    await _pending_tx(db_session, host_id, "tx_cancel_inflight", provider="STRIPE")

    result = await svc.cancel_stripe_checkout(host_id, "tx_cancel_inflight")

    assert result.status == "PENDING"
    stripe.expire_checkout_session.assert_not_awaited()
    await redis.aclose()
