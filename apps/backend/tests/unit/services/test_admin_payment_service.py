"""Unit tests for AdminPaymentService (ADM-04 / FR-607)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import fakeredis.aioredis
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import (
    InvalidAdminDateRangeException,
    StripeRefundFailedException,
    StripeRefundReferenceMissingException,
    TransactionNotReconcilableException,
    TransactionNotRefundableException,
)
from app.integrations.stripe import MockStripeClient, StripeRefundResult
from app.models.admin import AdminAuditLog
from app.models.plan import CreditLedger
from app.models.user import User, UserProfile
from app.models.wallet import PaymentTransaction, Wallet
from app.repositories.admin_payment_repository import AdminPaymentRepository
from app.repositories.admin_repository import AdminRepository
from app.repositories.plan_repository import PlanRepository
from app.repositories.wallet_repository import WalletRepository
from app.schemas.requests.admin_payments import (
    AdminReconcileTransactionRequest,
    AdminRefundTransactionRequest,
)
from app.services.admin_audit_service import AdminAuditService
from app.services.admin_payment_service import AdminPaymentService
from app.services.entitlement_guard import EntitlementGuard
from app.services.wallet_service import WalletService


def _build_service(
    db_session: AsyncSession,
    fake_redis: fakeredis.aioredis.FakeRedis,
    stripe_client: MockStripeClient,
) -> AdminPaymentService:
    plan_repo = PlanRepository(session=db_session)
    wallet_repo = WalletRepository(session=db_session)
    return AdminPaymentService(
        payment_repo=AdminPaymentRepository(session=db_session),
        wallet_repo=wallet_repo,
        plan_repo=plan_repo,
        wallet_service=WalletService(
            wallet_repo=wallet_repo, plan_repo=plan_repo, redis_client=fake_redis
        ),
        entitlement_guard=EntitlementGuard(plan_repo=plan_repo, redis_client=fake_redis),
        audit_service=AdminAuditService(admin_repo=AdminRepository(session=db_session)),
        stripe_client=stripe_client,
    )


async def test_reconcile_vietqr_topup_and_subscription_reset(db_session: AsyncSession) -> None:
    fake_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    stripe_client = MockStripeClient()
    await PlanRepository(session=db_session).seed_default_catalog()

    admin = User(id="adm-pay-1", email="adm-pay@example.com", role="ADMIN", status="ACTIVE")
    host = User(id="host-pay-u1", email="host-pay@example.com", role="HOST", status="ACTIVE")
    db_session.add_all([admin, host])
    await db_session.flush()
    db_session.add(
        UserProfile(
            user_id=host.id,
            full_name="\tHost Pay",
            company_name="=ACME_CORP",
            tax_code="0312345678",
        )
    )
    # Host already has 250 unused plan_credits from previous cycle -> should reset (no rollover)
    db_session.add(
        Wallet(
            host_id=host.id,
            plan_credits=Decimal("250.00"),
            topup_credits=Decimal("100.00"),
        )
    )

    pro_plan = await PlanRepository(session=db_session).get_plan_by_code("PRO")
    assert pro_plan is not None

    topup_tx = PaymentTransaction(
        host_id=host.id,
        transaction_id="TR900001",
        type="TOP_UP",
        provider="VIETQR",
        amount=Decimal("500.00"),
        credits_granted=Decimal("500.00"),
        bonus_credits=Decimal("0.00"),
        bucket="TOPUP",
        status="PENDING",
        metadata_json={"amountUsd": "5.00"},
    )
    sub_tx = PaymentTransaction(
        host_id=host.id,
        transaction_id="TR900002",
        type="SUBSCRIPTION",
        provider="VIETQR",
        amount=Decimal("1800.00"),
        credits_granted=Decimal("1800.00"),
        bonus_credits=Decimal("0.00"),
        bucket="PLAN",
        plan_id=pro_plan.id,
        status="EXPIRED",
        metadata_json={"amountUsd": "19.00", "planCode": "PRO"},
    )
    db_session.add_all([topup_tx, sub_tx])
    await db_session.commit()

    service = _build_service(db_session, fake_redis, stripe_client)

    res_topup = await service.reconcile_vietqr_transaction(
        admin=admin,
        tx_id=str(topup_tx.id),
        payload=AdminReconcileTransactionRequest(
            bankRefCode="FT26001122",
            reason="Matched bank statement manually",
        ),
        ip_address="127.0.0.1",
    )
    assert res_topup.transaction.status == "SUCCEEDED"
    assert res_topup.transaction.bank_ref_code == "FT26001122"
    assert res_topup.credits_delta == 500.0
    assert res_topup.wallet_total_credits == 850.0

    # Idempotency guard: second reconcile rejected with 409
    with pytest.raises(TransactionNotReconcilableException):
        await service.reconcile_vietqr_transaction(
            admin=admin,
            tx_id=str(topup_tx.id),
            payload=AdminReconcileTransactionRequest(
                bankRefCode="FT26001122",
                reason="Duplicate reconcile",
            ),
            ip_address="127.0.0.1",
        )

    res_sub = await service.reconcile_vietqr_transaction(
        admin=admin,
        tx_id="TR900002",
        payload=AdminReconcileTransactionRequest(
            bankRefCode="FT26009988",
            reason="Matched Pro VietQR transfer",
        ),
        ip_address="127.0.0.1",
    )
    assert res_sub.transaction.status == "SUCCEEDED"
    # 600 topup + 1800 reset plan_credits (old 250 plan_credits expired, not rolled over)
    assert res_sub.wallet_total_credits == 2400.0

    ledgers = (await db_session.execute(select(CreditLedger))).scalars().all()
    event_types = {entry.event_type for entry in ledgers}
    assert {"GRANT_TOPUP", "CREDIT_EXPIRED", "GRANT_PLAN"}.issubset(event_types)

    csv_text = await service.export_transactions_csv()
    assert csv_text.startswith("\ufeffTransactionID,")
    assert "CreditsClawedBack" in csv_text
    assert "'=ACME_CORP" in csv_text
    assert "'\tHost Pay" in csv_text

    now = datetime.now(UTC)
    with pytest.raises(InvalidAdminDateRangeException):
        await service.list_transactions(
            date_from=now,
            date_to=now - timedelta(days=1),
        )


async def test_refund_stripe_prefers_tx_bucket_and_checks_status(db_session: AsyncSession) -> None:
    fake_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    stripe_client = MockStripeClient()
    admin = User(id="adm-ref-1", email="adm-ref@example.com", role="ADMIN", status="ACTIVE")
    host = User(id="host-ref-1", email="host-ref@example.com", role="HOST", status="ACTIVE")
    db_session.add_all([admin, host])
    await db_session.flush()
    db_session.add(
        Wallet(
            host_id=host.id,
            promo_credits=Decimal("200.00"),
            topup_credits=Decimal("300.00"),
        )
    )

    stripe_tx = PaymentTransaction(
        host_id=host.id,
        transaction_id="topup_chk_1",
        type="TOP_UP",
        provider="STRIPE",
        amount=Decimal("500.00"),
        credits_granted=Decimal("500.00"),
        bonus_credits=Decimal("0.00"),
        bucket="TOPUP",
        status="SUCCEEDED",
        metadata_json={"amountUsd": "5.00", "stripePaymentIntentId": "pi_refund_1"},
        completed_at=datetime.now(UTC),
    )
    missing_ref_tx = PaymentTransaction(
        host_id=host.id,
        transaction_id="topup_chk_missing",
        type="TOP_UP",
        provider="STRIPE",
        amount=Decimal("100.00"),
        credits_granted=Decimal("100.00"),
        bonus_credits=Decimal("0.00"),
        bucket="TOPUP",
        status="SUCCEEDED",
        metadata_json={"amountUsd": "1.00"},
    )
    failed_ref_tx = PaymentTransaction(
        host_id=host.id,
        transaction_id="topup_chk_failed",
        type="TOP_UP",
        provider="STRIPE",
        amount=Decimal("100.00"),
        credits_granted=Decimal("100.00"),
        bonus_credits=Decimal("0.00"),
        bucket="TOPUP",
        status="SUCCEEDED",
        metadata_json={"amountUsd": "1.00", "stripePaymentIntentId": "pi_fail_1"},
    )
    db_session.add_all([stripe_tx, missing_ref_tx, failed_ref_tx])
    await db_session.commit()

    service = _build_service(db_session, fake_redis, stripe_client)

    with pytest.raises(StripeRefundReferenceMissingException):
        await service.refund_transaction(
            admin=admin,
            tx_id=str(missing_ref_tx.id),
            payload=AdminRefundTransactionRequest(deductCredits=True, reason="No PI"),
            ip_address="127.0.0.1",
        )

    stripe_client.refunds[f"adm_refund_{failed_ref_tx.id}"] = StripeRefundResult(
        id="re_mock_fail",
        status="failed",
        amount_cents=100,
    )
    with pytest.raises(StripeRefundFailedException):
        await service.refund_transaction(
            admin=admin,
            tx_id=str(failed_ref_tx.id),
            payload=AdminRefundTransactionRequest(deductCredits=True, reason="Failed refund"),
            ip_address="127.0.0.1",
        )

    # Clawback 500 Cr -> drains 300 TOPUP first, then 200 PROMO
    res = await service.refund_transaction(
        admin=admin,
        tx_id=str(stripe_tx.id),
        payload=AdminRefundTransactionRequest(deductCredits=True, reason="Chargeback prevention"),
        ip_address="127.0.0.1",
    )
    assert res.transaction.status == "REFUNDED"
    assert res.transaction.refund_id is not None
    assert res.transaction.refund_id.startswith("re_mock_")
    assert res.credits_delta == -500.0
    assert res.wallet_total_credits == 0.0

    with pytest.raises(TransactionNotRefundableException):
        await service.refund_transaction(
            admin=admin,
            tx_id=str(stripe_tx.id),
            payload=AdminRefundTransactionRequest(deductCredits=True, reason="Double refund"),
            ip_address="127.0.0.1",
        )

    ledgers = (await db_session.execute(select(CreditLedger))).scalars().all()
    refund_entry = next(entry for entry in ledgers if entry.event_type == "REFUND")
    assert refund_entry.credits_delta == Decimal("-500.00")
    assert refund_entry.bucket_breakdown["topup"] == "-300.00"
    assert refund_entry.bucket_breakdown["promo"] == "-200.00"

    audits = (await db_session.execute(select(AdminAuditLog))).scalars().all()
    assert any(a.action == "PAYMENT_REFUND" for a in audits)


async def test_reconcile_vietqr_early_renewal_matches_webhook_and_cancels_stripe(
    db_session: AsyncSession,
) -> None:
    from app.models.plan import Subscription

    fake_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    stripe_client = MockStripeClient()
    await PlanRepository(session=db_session).seed_default_catalog()
    pro_plan = await PlanRepository(session=db_session).get_plan_by_code("PRO")
    assert pro_plan is not None

    admin = User(id="adm-pay-early", email="adm-early@example.com", role="ADMIN", status="ACTIVE")
    host = User(id="host-pay-early", email="host-early@example.com", role="HOST", status="ACTIVE")
    db_session.add_all([admin, host])
    await db_session.flush()
    old_end = datetime.now(UTC) + timedelta(days=4)
    db_session.add(
        Wallet(host_id=host.id, plan_credits=Decimal("250.00"), plan_credits_expires_at=old_end)
    )
    db_session.add(
        Subscription(
            host_id=host.id,
            plan_id=pro_plan.id,
            status="ACTIVE",
            payment_provider="STRIPE",
            external_subscription_id="sub_replaced_9",
            current_period_start=old_end - timedelta(days=30),
            current_period_end=old_end,
        )
    )
    sub_tx = PaymentTransaction(
        host_id=host.id,
        transaction_id="TR900077",
        type="SUBSCRIPTION",
        provider="VIETQR",
        amount=pro_plan.monthly_credits,
        credits_granted=pro_plan.monthly_credits,
        bonus_credits=Decimal("0.00"),
        bucket="PLAN",
        plan_id=pro_plan.id,
        status="EXPIRED",
        metadata_json={"amountUsd": "19.00", "planCode": "PRO", "lateBankRef": "FT_LATE"},
    )
    db_session.add(sub_tx)
    await db_session.commit()

    service = _build_service(db_session, fake_redis, stripe_client)
    listed = await service.list_transactions()
    assert next(i for i in listed.items if i.transaction_id == "TR900077").review_flags == [
        "LATE_TRANSFER"
    ]

    res = await service.reconcile_vietqr_transaction(
        admin=admin,
        tx_id="TR900077",
        payload=AdminReconcileTransactionRequest(
            bankRefCode="FT_LATE", reason="Late transfer confirmed on statement"
        ),
        ip_address=None,
    )
    # Same rule as the webhook: early same-plan renewal grants nothing now, keeps 250 Cr.
    assert res.credits_delta == 0.0
    assert res.wallet_total_credits == 250.0
    assert res.transaction.review_flags == []
    assert stripe_client.cancelled_subscriptions == ["sub_replaced_9"]

    sub = await PlanRepository(session=db_session).get_subscription_by_host_id(host.id)
    assert sub is not None and sub.current_period_end is not None
    assert sub.payment_provider == "VIETQR"
    assert sub.current_period_end.replace(tzinfo=None) == (
        old_end + timedelta(days=30)
    ).replace(tzinfo=None)
    await fake_redis.aclose()


def test_review_flags_open_until_resolved() -> None:
    from app.services.admin_payment_service import _review_flags

    def tx(status: str) -> PaymentTransaction:
        return PaymentTransaction(status=status)

    meta = {
        "lateBankRef": "FT1",
        "amountMismatch": {"expectedVnd": 1, "receivedVnd": 0},
        "overpaidVnd": 5000,
        "refundRequired": "HOST_DELETED",
        "duplicatePayments": [{"transferId": "2"}],
        "pendingStripeCancel": "sub_x",
        "promoRedemptionDuplicate": True,
    }
    assert _review_flags(tx("EXPIRED"), meta) == [
        "LATE_TRANSFER",
        "AMOUNT_MISMATCH",
        "OVERPAID",
        "HOST_DELETED",
        "DUPLICATE_TRANSFER",
        "STRIPE_CANCEL_PENDING",
        "PROMO_REUSED",
    ]
    # Reconciled (SUCCEEDED) and refunded: only the duplicate and the Stripe cancel remain.
    assert _review_flags(tx("REFUNDED"), {**meta, "refundId": "r1"}) == [
        "DUPLICATE_TRANSFER",
        "STRIPE_CANCEL_PENDING",
    ]
    assert _review_flags(tx("SUCCEEDED"), {}) == []


async def test_refund_zero_dollar_stripe_promo_skips_stripe_api_and_claws_back_credits(
    db_session: AsyncSession,
) -> None:
    from app.services.admin_audit_service import AdminAuditService
    from app.services.admin_payment_service import AdminPaymentService
    from app.services.entitlement_guard import EntitlementGuard
    from app.services.wallet_service import WalletService

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    admin = User(id="adm-zrefund", email="adm-zrefund@example.com", role="ADMIN", status="ACTIVE")
    host = User(id="host-zrefund", email="host-zrefund@example.com", role="HOST", status="ACTIVE")
    wallet = Wallet(
        host_id=host.id,
        promo_credits=Decimal("0.00"),
        plan_credits=Decimal("0.00"),
        topup_credits=Decimal("500.00"),
    )
    tx = PaymentTransaction(
        host_id=host.id,
        transaction_id="topup_zero_1",
        type="TOP_UP",
        provider="STRIPE",
        amount=Decimal("500.00"),
        credits_granted=Decimal("500.00"),
        bonus_credits=Decimal("0.00"),
        bucket="TOPUP",
        status="SUCCEEDED",
        metadata_json={"amountUsd": "0.00", "originalAmountUsd": "5.00", "promoCode": "FREE100"},
    )
    db_session.add_all([admin, host, wallet, tx])
    await db_session.commit()

    stripe = MockStripeClient()
    wallet_repo = WalletRepository(session=db_session)
    plan_repo = PlanRepository(session=db_session)
    svc = AdminPaymentService(
        payment_repo=AdminPaymentRepository(session=db_session),
        wallet_repo=wallet_repo,
        plan_repo=plan_repo,
        wallet_service=WalletService(wallet_repo=wallet_repo, redis_client=redis),
        entitlement_guard=EntitlementGuard(plan_repo=plan_repo, redis_client=redis),
        audit_service=AdminAuditService(admin_repo=AdminRepository(session=db_session)),
        stripe_client=stripe,
    )

    resp = await svc.refund_transaction(
        admin=admin,
        tx_id=str(tx.id),
        payload=AdminRefundTransactionRequest(reason="100% promo clawback", deductCredits=True),
        ip_address="127.0.0.1",
    )
    assert resp.transaction.status == "REFUNDED"
    assert resp.transaction.refund_id == f"stripe_zero_refund_{tx.id}"
    assert resp.credits_delta == -500.0
    assert resp.wallet_total_credits == 0.0
    assert stripe.refunds == {}
    await redis.aclose()
