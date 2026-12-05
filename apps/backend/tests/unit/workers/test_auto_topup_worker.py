"""Unit tests for off-session Stripe Auto Top-up Worker (TASK-PAY-05)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import fakeredis.aioredis
import pytest
from tests.conftest import TestSessionFactory

from app.integrations.ses import MockSesClient, get_ses_client
from app.integrations.stripe import MockStripeClient, StripePaymentIntent
from app.models.plan import Subscription
from app.models.user import User, UserProfile
from app.models.wallet import PaymentTransaction, Wallet
from app.repositories.plan_repository import PlanRepository
from app.repositories.wallet_repository import WalletRepository
from app.workers.auto_topup_worker import AutoTopupWorker, auto_topup_lock_key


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


def _worker(redis: fakeredis.aioredis.FakeRedis, stripe: MockStripeClient) -> AutoTopupWorker:
    return AutoTopupWorker(
        session_factory=TestSessionFactory,
        redis_client=redis,
        stripe_client=stripe,
    )


async def _auto_topup_state(host_id: str) -> tuple[Wallet, list[PaymentTransaction]]:
    async with TestSessionFactory() as session:
        repo = WalletRepository(session=session)
        wallet = await repo.get_by_host_id(host_id)
        assert wallet is not None
        txs = [tx for tx in await repo.list_transactions(host_id) if tx.type == "AUTO_TOP_UP"]
        return wallet, txs


async def test_auto_topup_records_pending_tx_before_charging_and_uses_it_as_idempotency_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await _seed_business_host_for_auto_topup(
        host_id="host_auto_pending", topup_credits=Decimal("100.00"), threshold=Decimal("500.00")
    )
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    stripe = MockStripeClient()
    seen_at_charge: list[tuple[str, str, str]] = []
    real_charge = stripe.create_off_session_payment_intent

    async def charge_spy(**kwargs: Any) -> StripePaymentIntent:
        _, txs = await _auto_topup_state("host_auto_pending")
        assert len(txs) == 1
        seen_at_charge.append((txs[0].status, txs[0].transaction_id, kwargs["idempotency_key"]))
        assert kwargs["metadata"]["transaction_id"] == kwargs["idempotency_key"]
        return await real_charge(**kwargs)

    monkeypatch.setattr(stripe, "create_off_session_payment_intent", charge_spy)

    assert await _worker(redis, stripe).trigger_if_needed("host_auto_pending") is True

    [(status, tx_ref, idempotency_key)] = seen_at_charge
    assert status == "PENDING"
    assert tx_ref == idempotency_key
    await redis.aclose()


async def test_auto_topup_timeout_keeps_pending_and_retry_settles_the_same_charge_once() -> None:
    await _seed_business_host_for_auto_topup(
        host_id="host_auto_timeout", topup_credits=Decimal("100.00"), threshold=Decimal("500.00")
    )
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    stripe = MockStripeClient()
    # Stripe charges the card but the response is lost (timeout / 5xx).
    stripe.set_timeout_after_next_off_session_charge()

    assert await _worker(redis, stripe).trigger_if_needed("host_auto_timeout") is False

    wallet, txs = await _auto_topup_state("host_auto_timeout")
    assert [tx.status for tx in txs] == ["PENDING"]
    assert wallet.auto_topup_enabled is True
    assert wallet.topup_credits == Decimal("100.00")
    ses = get_ses_client()
    assert isinstance(ses, MockSesClient)
    assert ses.sent_emails == []
    # The cooldown lock stays so the next billing tick does not charge again right away.
    assert await redis.exists(auto_topup_lock_key("host_auto_timeout")) == 1

    # Meanwhile the host switches pack: the retry must replay the original request as-is.
    async with TestSessionFactory() as session:
        pack_m = await PlanRepository(session=session).get_credit_pack_by_code("PACK_M")
        locked = await WalletRepository(session=session).get_by_host_id(
            "host_auto_timeout", for_update=True
        )
        assert pack_m is not None and locked is not None
        locked.auto_topup_pack_id = pack_m.id
        await session.commit()

    await redis.delete(auto_topup_lock_key("host_auto_timeout"))
    assert await _worker(redis, stripe).trigger_if_needed("host_auto_timeout") is True

    wallet, txs = await _auto_topup_state("host_auto_timeout")
    assert [tx.status for tx in txs] == ["SUCCEEDED"]
    assert list(stripe.off_session_intents) == [txs[0].transaction_id]
    # PACK_S 1000 Cr + 10% BUSINESS bonus, credited exactly once.
    assert wallet.topup_credits == Decimal("1200.00")
    await redis.aclose()


async def test_auto_topup_processing_intent_stays_pending_for_the_webhook() -> None:
    await _seed_business_host_for_auto_topup(
        host_id="host_auto_processing",
        topup_credits=Decimal("100.00"),
        threshold=Decimal("500.00"),
    )
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    stripe = MockStripeClient()
    stripe.set_next_off_session_status("processing")

    assert await _worker(redis, stripe).trigger_if_needed("host_auto_processing") is False

    wallet, txs = await _auto_topup_state("host_auto_processing")
    assert [tx.status for tx in txs] == ["PENDING"]
    intent = stripe.off_session_intents[txs[0].transaction_id]
    assert txs[0].metadata_json["stripePaymentIntentId"] == intent.id
    assert wallet.auto_topup_enabled is True
    assert wallet.topup_credits == Decimal("100.00")
    await redis.aclose()


async def test_auto_topup_requires_action_is_recorded_as_failed_and_paused() -> None:
    await _seed_business_host_for_auto_topup(
        host_id="host_auto_sca", topup_credits=Decimal("100.00"), threshold=Decimal("500.00")
    )
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    stripe = MockStripeClient()
    stripe.set_next_off_session_status("requires_action")

    assert await _worker(redis, stripe).trigger_if_needed("host_auto_sca") is False

    wallet, txs = await _auto_topup_state("host_auto_sca")
    assert [tx.status for tx in txs] == ["FAILED"]
    assert "requires_action" in txs[0].metadata_json["error"]
    assert wallet.auto_topup_enabled is False
    await redis.aclose()


async def test_auto_topup_does_not_replay_unsettled_charge_on_a_replaced_card() -> None:
    await _seed_business_host_for_auto_topup(
        host_id="host_auto_newcard", topup_credits=Decimal("100.00"), threshold=Decimal("500.00")
    )
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    stripe = MockStripeClient()
    stripe.set_timeout_after_next_off_session_charge()
    assert await _worker(redis, stripe).trigger_if_needed("host_auto_newcard") is False

    # The host swaps the default card: replaying could charge the card they removed.
    async with TestSessionFactory() as session:
        locked = await WalletRepository(session=session).get_by_host_id(
            "host_auto_newcard", for_update=True
        )
        assert locked is not None
        locked.default_payment_method_id = "pm_mock_new_card"
        await session.commit()
    await redis.delete(auto_topup_lock_key("host_auto_newcard"))

    assert await _worker(redis, stripe).trigger_if_needed("host_auto_newcard") is True

    _, txs = await _auto_topup_state("host_auto_newcard")
    by_card = {tx.metadata_json["stripePaymentMethodId"]: tx.status for tx in txs}
    # The first charge stays PENDING for the payment_intent.* webhook to settle.
    assert by_card == {"pm_mock_default_4242": "PENDING", "pm_mock_new_card": "SUCCEEDED"}
    await redis.aclose()


async def test_auto_topup_processing_note_does_not_clobber_a_concurrent_webhook_settlement(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await _seed_business_host_for_auto_topup(
        host_id="host_auto_race", topup_credits=Decimal("100.00"), threshold=Decimal("500.00")
    )
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    stripe = MockStripeClient()
    stripe.set_next_off_session_status("processing")
    real_charge = stripe.create_off_session_payment_intent

    async def charge_then_webhook_settles(**kwargs: Any) -> StripePaymentIntent:
        intent = await real_charge(**kwargs)
        # payment_intent.payment_failed lands before the worker reads Stripe's response.
        async with TestSessionFactory() as session:
            tx = await WalletRepository(session=session).get_transaction_by_provider_id(
                kwargs["idempotency_key"], for_update=True
            )
            assert tx is not None
            tx.status = "FAILED"
            tx.metadata_json = {**tx.metadata_json, "error": "from webhook"}
            await session.commit()
        return intent

    monkeypatch.setattr(stripe, "create_off_session_payment_intent", charge_then_webhook_settles)

    assert await _worker(redis, stripe).trigger_if_needed("host_auto_race") is False

    _, txs = await _auto_topup_state("host_auto_race")
    assert txs[0].status == "FAILED"
    assert txs[0].metadata_json["error"] == "from webhook"
    await redis.aclose()


@pytest.mark.asyncio
async def test_auto_topup_disabled_flag_reflects_decline_and_disabled_states() -> None:
    await _seed_business_host_for_auto_topup(
        host_id="host-at-flag",
        topup_credits=Decimal("10.00"),
        threshold=Decimal("20.00"),
    )
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    stripe = MockStripeClient()
    stripe.set_fail_next_off_session(True)

    worker = _worker(redis, stripe)
    assert worker.auto_topup_disabled is False
    credited = await worker.trigger_if_needed("host-at-flag")
    assert credited is False
    assert worker.auto_topup_disabled is True

    # Subsequent worker run sees wallet.auto_topup_enabled == False in PG and also reports disabled.
    await redis.delete(auto_topup_lock_key("host-at-flag"))
    worker2 = _worker(redis, stripe)
    assert await worker2.trigger_if_needed("host-at-flag") is False
    assert worker2.auto_topup_disabled is True

    # Reusing the same worker instance on an enabled host must reset auto_topup_disabled.
    await _seed_business_host_for_auto_topup(
        host_id="host-at-flag-2",
        topup_credits=Decimal("10.00"),
        threshold=Decimal("20.00"),
    )
    stripe.set_next_off_session_status("processing")
    assert await worker.trigger_if_needed("host-at-flag-2") is False
    assert worker.auto_topup_disabled is False

    # requires_action disables auto top-up and sets auto_topup_disabled=True.
    await _seed_business_host_for_auto_topup(
        host_id="host-at-flag-3",
        topup_credits=Decimal("10.00"),
        threshold=Decimal("20.00"),
    )
    stripe.set_next_off_session_status("requires_action")
    assert await worker.trigger_if_needed("host-at-flag-3") is False
    assert worker.auto_topup_disabled is True
    await redis.aclose()


@pytest.mark.asyncio
async def test_auto_topup_pack_smaller_than_shortfall_respects_5min_lock_then_retriggers() -> None:
    """When pack < shortfall, charge succeeds once, holds 5-min lock, then allows next."""
    await _seed_business_host_for_auto_topup(
        host_id="host-at-small",
        topup_credits=Decimal("0.00"),
        threshold=Decimal("5000.00"),  # threshold > PACK_S (2000 Cr)
    )
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    stripe = MockStripeClient()
    worker = _worker(redis, stripe)

    assert await worker.trigger_if_needed("host-at-small") is True
    assert worker.auto_topup_disabled is False
    wallet, txs = await _auto_topup_state("host-at-small")
    assert wallet.total_credits == Decimal("1100.00")
    assert len(txs) == 1

    # Still below 5000 Cr threshold, but blocked during 5-minute Redis lock.
    assert await worker.trigger_if_needed("host-at-small") is False
    assert len(stripe.off_session_intents) == 1

    # After lock expires, worker can charge the next pack.
    await redis.delete(auto_topup_lock_key("host-at-small"))
    assert await worker.trigger_if_needed("host-at-small") is True
    wallet2, txs2 = await _auto_topup_state("host-at-small")
    assert wallet2.total_credits == Decimal("2200.00")
    assert len(txs2) == 2
    await redis.aclose()
