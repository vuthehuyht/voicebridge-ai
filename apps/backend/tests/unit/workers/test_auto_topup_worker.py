"""Unit tests for off-session Stripe Auto Top-up Worker (TASK-PAY-05)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import fakeredis.aioredis
from tests.conftest import TestSessionFactory

from app.integrations.stripe import MockStripeClient
from app.models.plan import Subscription
from app.models.user import User, UserProfile
from app.models.wallet import Wallet
from app.repositories.plan_repository import PlanRepository
from app.repositories.wallet_repository import WalletRepository
from app.workers.auto_topup_worker import AutoTopupWorker


async def _seed_business_host_for_auto_topup(
    *,
    host_id: str,
    topup_credits: Decimal,
    threshold: Decimal,
    plan_code: str = "BUSINESS",
) -> None:
    async with TestSessionFactory() as session:
        plan_repo = PlanRepository(session=session)
        plan = await plan_repo.get_plan_by_code(plan_code)
        pack = await plan_repo.get_credit_pack_by_code("PACK_S")
        assert plan is not None and pack is not None

        user = User(id=host_id, email=f"{host_id}@example.com", role="HOST", status="ACTIVE")
        profile = UserProfile(
            user_id=host_id,
            full_name="Auto Topup Host",
            stripe_customer_id=f"cus_mock_{host_id}",
        )
        wallet = Wallet(
            host_id=host_id,
            promo_credits=Decimal("0.00"),
            plan_credits=Decimal("0.00"),
            topup_credits=topup_credits,
            auto_topup_enabled=True,
            auto_topup_pack_id=pack.id,
            auto_topup_threshold_credits=threshold,
            default_payment_method_id="pm_mock_default_4242",
        )
        sub = Subscription(
            host_id=host_id,
            plan_id=plan.id,
            status="ACTIVE",
            payment_provider="STRIPE",
            current_period_start=datetime.now(UTC),
            current_period_end=datetime.now(UTC) + timedelta(days=30),
        )
        session.add_all([user, profile, wallet, sub])
        await session.commit()


async def test_auto_topup_charges_and_credits_topup_bucket_with_bonus() -> None:
    await _seed_business_host_for_auto_topup(
        host_id="host_auto_ok",
        topup_credits=Decimal("200.00"),
        threshold=Decimal("500.00"),
        plan_code="BUSINESS",
    )
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    stripe_mock = MockStripeClient()
    worker = AutoTopupWorker(
        session_factory=TestSessionFactory,
        redis_client=redis,
        stripe_client=stripe_mock,
    )

    # First run triggers off-session charge: PACK_S (1000 Cr) + 10% BUSINESS bonus = 1100 Cr
    charged = await worker.trigger_if_needed("host_auto_ok")
    assert charged is True

    # Second immediate call is blocked by 5-minute Redis distributed lock
    charged_again = await worker.trigger_if_needed("host_auto_ok")
    assert charged_again is False

    async with TestSessionFactory() as verify_session:
        wallet_repo = WalletRepository(session=verify_session)
        wallet = await wallet_repo.get_by_host_id("host_auto_ok")
        assert wallet is not None
        assert wallet.topup_credits == Decimal("1300.00")

        txs = await wallet_repo.list_transactions("host_auto_ok")
        assert any(tx.type == "AUTO_TOP_UP" and tx.status == "SUCCEEDED" for tx in txs)

        ledgers = await PlanRepository(session=verify_session).list_credit_ledger("host_auto_ok")
        assert any(row.event_type == "GRANT_AUTO_TOPUP" for row in ledgers)

    await redis.aclose()


async def test_auto_topup_failure_pauses_flag_and_records_failed_tx() -> None:
    await _seed_business_host_for_auto_topup(
        host_id="host_auto_fail",
        topup_credits=Decimal("100.00"),
        threshold=Decimal("500.00"),
        plan_code="BUSINESS",
    )
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    stripe_mock = MockStripeClient()
    stripe_mock.set_fail_next_off_session(True)
    worker = AutoTopupWorker(
        session_factory=TestSessionFactory,
        redis_client=redis,
        stripe_client=stripe_mock,
    )

    charged = await worker.trigger_if_needed("host_auto_fail")
    assert charged is False

    async with TestSessionFactory() as verify_session:
        wallet_repo = WalletRepository(session=verify_session)
        wallet = await wallet_repo.get_by_host_id("host_auto_fail")
        assert wallet is not None
        assert wallet.auto_topup_enabled is False
        assert wallet.topup_credits == Decimal("100.00")
        txs = await wallet_repo.list_transactions("host_auto_fail")
        assert any(tx.type == "AUTO_TOP_UP" and tx.status == "FAILED" for tx in txs)

    await redis.aclose()


async def test_auto_topup_skips_when_plan_does_not_allow_feature() -> None:
    await _seed_business_host_for_auto_topup(
        host_id="host_auto_pro",
        topup_credits=Decimal("50.00"),
        threshold=Decimal("500.00"),
        plan_code="PRO",
    )
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    worker = AutoTopupWorker(
        session_factory=TestSessionFactory,
        redis_client=redis,
        stripe_client=MockStripeClient(),
    )

    assert await worker.trigger_if_needed("host_auto_pro") is False
    await redis.aclose()


async def test_auto_topup_releases_lock_on_early_return_above_threshold() -> None:
    await _seed_business_host_for_auto_topup(
        host_id="host_auto_thresh",
        topup_credits=Decimal("550.00"),
        threshold=Decimal("500.00"),
        plan_code="BUSINESS",
    )
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    worker = AutoTopupWorker(
        session_factory=TestSessionFactory,
        redis_client=redis,
        stripe_client=MockStripeClient(),
    )

    # Above threshold -> does not charge and MUST release lock immediately
    assert await worker.trigger_if_needed("host_auto_thresh") is False

    # Drop balance below threshold 1 second later -> must trigger immediately
    async with TestSessionFactory() as session:
        wallet_repo = WalletRepository(session=session)
        wallet = await wallet_repo.get_by_host_id("host_auto_thresh", for_update=True)
        assert wallet is not None
        wallet.topup_credits = Decimal("450.00")
        await session.commit()

    assert await worker.trigger_if_needed("host_auto_thresh") is True
    await redis.aclose()
