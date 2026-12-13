"""Unit tests for CreditSweepWorker (app.workers.credit_sweep_worker)."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from typing import Any

import fakeredis.aioredis
import pytest
from sqlalchemy import select
from tests.conftest import TestSessionFactory

from app.integrations.ses import MockSesClient
from app.models.plan import Subscription
from app.models.room import Room, UsageLedger
from app.models.user import User
from app.models.wallet import Wallet
from app.repositories.plan_repository import PlanRepository
from app.repositories.wallet_repository import WalletRepository
from app.services.billing_engine import RedisWalletLedger
from app.services.notification_service import NotificationService
from app.services.usage_journal import JournalBatch, UsageJournal
from app.utils.time import ensure_utc
from app.workers.credit_sweep_worker import (
    SWEEP_LOCK_KEY,
    CreditSweepWorker,
    _is_expired_paid_subscription,
    _is_past_due_beyond_grace,
)


async def _live_buckets(redis: fakeredis.aioredis.FakeRedis, key: str) -> dict[str, str]:
    """Live wallet balances only, without the hash's version bookkeeping fields."""
    live = await redis.hgetall(key)
    return {field: live[field] for field in ("promo", "plan", "topup", "total")}


async def test_credit_sweep_expires_promo_and_subscriptions_preserving_topup() -> None:
    now = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
    fake_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    ses = MockSesClient()
    notif = NotificationService(ses_client=ses, redis_client=fake_redis)

    async with TestSessionFactory() as session:
        plan_repo = PlanRepository(session=session)
        pro = await plan_repo.get_plan_by_code("PRO")
        free = await plan_repo.get_plan_by_code("FREE")
        assert pro is not None and free is not None

        # 1. Host with expired promo_credits + preserved topup_credits
        u_promo = User(id="sw-promo", email="sw_promo@example.com")
        w_promo = Wallet(
            host_id=u_promo.id,
            promo_credits=Decimal("150.00"),
            promo_expires_at=now - timedelta(minutes=5),
            topup_credits=Decimal("500.00"),
        )
        # 2. Host with expired cancel_at_period_end PRO subscription
        u_sub = User(id="sw-sub", email="sw_sub@example.com")
        w_sub = Wallet(
            host_id=u_sub.id,
            plan_credits=Decimal("400.00"),
            plan_credits_expires_at=now - timedelta(minutes=1),
            topup_credits=Decimal("300.00"),
        )
        s_sub = Subscription(
            host_id=u_sub.id,
            plan_id=pro.id,
            status="ACTIVE",
            payment_provider="STRIPE",
            current_period_end=now - timedelta(minutes=1),
            cancel_at_period_end=True,
            scheduled_plan_id=free.id,
        )
        # 3. Host in Stripe PAST_DUE within 3-day Grace Period (2 days elapsed -> stays PRO)
        u_grace_ok = User(id="sw-grace-ok", email="sw_grace_ok@example.com")
        w_grace_ok = Wallet(host_id=u_grace_ok.id, plan_credits=Decimal("900.00"))
        s_grace_ok = Subscription(
            host_id=u_grace_ok.id,
            plan_id=pro.id,
            status="PAST_DUE",
            payment_provider="STRIPE",
            past_due_since=now - timedelta(days=2),
        )
        # 4. Host in Stripe PAST_DUE past 3-day Grace Period (3d + 1m -> downgraded to FREE)
        u_grace_over = User(id="sw-grace-over", email="sw_grace_over@example.com")
        w_grace_over = Wallet(
            host_id=u_grace_over.id,
            plan_credits=Decimal("700.00"),
            topup_credits=Decimal("250.00"),
        )
        s_grace_over = Subscription(
            host_id=u_grace_over.id,
            plan_id=pro.id,
            status="PAST_DUE",
            payment_provider="STRIPE",
            past_due_since=now - timedelta(days=3, minutes=1),
        )
        session.add_all(
            [
                u_promo,
                w_promo,
                u_sub,
                w_sub,
                s_sub,
                u_grace_ok,
                w_grace_ok,
                s_grace_ok,
                u_grace_over,
                w_grace_over,
                s_grace_over,
            ]
        )
        await session.commit()

    # Pre-seed entitlements cache to verify invalidation
    await fake_redis.set("host:sw-sub:entitlements", '{"planCode":"PRO","entitlements":{}}')
    await fake_redis.set("host:sw-grace-over:entitlements", '{"planCode":"PRO","entitlements":{}}')

    worker = CreditSweepWorker(
        session_factory=TestSessionFactory,
        redis_client=fake_redis,
        notification_service=notif,
    )
    summary = await worker.run_sweep_once(now=now)
    assert summary.skipped_lock_held is False
    assert summary.expired_promos == 1
    assert summary.expired_subscriptions == 1
    assert summary.past_due_downgraded == 1

    # Verify DB state and ledger records
    async with TestSessionFactory() as verify_session:
        w_repo = WalletRepository(session=verify_session)
        p_repo = PlanRepository(session=verify_session)

        wp = await w_repo.get_by_host_id("sw-promo")
        assert wp is not None
        assert wp.promo_credits == Decimal("0.00")
        assert wp.topup_credits == Decimal("500.00")
        promo_ledger = await p_repo.list_credit_ledger("sw-promo")
        assert len(promo_ledger) == 1
        assert promo_ledger[0].event_type == "CREDIT_EXPIRED"
        assert promo_ledger[0].credits_delta == Decimal("-150.00")

        ws = await w_repo.get_by_host_id("sw-sub")
        ss = await p_repo.get_subscription_by_host_id("sw-sub")
        assert ws is not None and ss is not None
        assert ws.plan_credits == Decimal("0.00")
        assert ws.topup_credits == Decimal("300.00")
        assert ss.plan.code == "FREE"

        s_ok = await p_repo.get_subscription_by_host_id("sw-grace-ok")
        w_ok = await w_repo.get_by_host_id("sw-grace-ok")
        assert s_ok is not None and w_ok is not None
        assert s_ok.plan.code == "PRO"
        assert w_ok.plan_credits == Decimal("900.00")

        s_over = await p_repo.get_subscription_by_host_id("sw-grace-over")
        w_over = await w_repo.get_by_host_id("sw-grace-over")
        assert s_over is not None and w_over is not None
        assert s_over.plan.code == "FREE"
        assert w_over.plan_credits == Decimal("0.00")
        assert w_over.topup_credits == Decimal("250.00")

    assert await fake_redis.get("host:sw-sub:entitlements") is None
    assert await fake_redis.get("host:sw-grace-over:entitlements") is None
    await fake_redis.aclose()


async def test_credit_sweep_reminders_deduplicate_and_respect_distributed_lock() -> None:
    now = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
    fake_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    ses = MockSesClient()
    notif = NotificationService(ses_client=ses, redis_client=fake_redis)

    async with TestSessionFactory() as session:
        plan_repo = PlanRepository(session=session)
        pro = await plan_repo.get_plan_by_code("PRO")
        assert pro is not None

        u_vqr = User(id="sw-vqr-rem", email="vqr_rem@example.com")
        w_vqr = Wallet(
            host_id=u_vqr.id,
            promo_credits=Decimal("80.00"),
            promo_expires_at=now + timedelta(days=2),
        )
        s_vqr = Subscription(
            host_id=u_vqr.id,
            plan_id=pro.id,
            status="ACTIVE",
            payment_provider="VIETQR",
            current_period_end=now + timedelta(days=3),
            cancel_at_period_end=False,
        )
        session.add_all([u_vqr, w_vqr, s_vqr])
        await session.commit()

    worker = CreditSweepWorker(
        session_factory=TestSessionFactory,
        redis_client=fake_redis,
        notification_service=notif,
    )

    first = await worker.run_sweep_once(now=now)
    assert first.skipped_lock_held is False
    assert first.vietqr_reminders_sent == 1
    assert first.promo_reminders_sent == 1
    assert len(ses.sent_emails) == 2
    # Lock MUST be released after sweep completes so next run actually executes dedup logic.
    assert await fake_redis.get(SWEEP_LOCK_KEY) is None

    # Second sweep in the same window runs (not lock-skipped) and sends zero duplicates
    second = await worker.run_sweep_once(now=now + timedelta(hours=1))
    assert second.skipped_lock_held is False
    assert second.vietqr_reminders_sent == 0
    assert second.promo_reminders_sent == 0
    assert len(ses.sent_emails) == 2

    # Distributed lock prevents concurrent ECS tasks from running simultaneously,
    # and _release_lock with a foreign owner_id never deletes another task's lock.
    await fake_redis.set(SWEEP_LOCK_KEY, "other-ecs-task", ex=60)
    locked = await worker.run_sweep_once(now=now, use_lock=True)
    assert locked.skipped_lock_held is True
    await worker._release_lock("wrong-owner-id")
    assert await fake_redis.get(SWEEP_LOCK_KEY) == "other-ecs-task"
    await fake_redis.aclose()


async def test_credit_sweep_vietqr_milestones_t7_t3_t1_and_skips_deleted_and_cancelled() -> None:
    base = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
    period_end = base + timedelta(days=7)
    fake_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    ses = MockSesClient()
    notif = NotificationService(ses_client=ses, redis_client=fake_redis)

    async with TestSessionFactory() as session:
        plan_repo = PlanRepository(session=session)
        pro = await plan_repo.get_plan_by_code("PRO")
        assert pro is not None

        u_active = User(id="sw-m-active", email="milestone@example.com", status="ACTIVE")
        s_active = Subscription(
            host_id=u_active.id,
            plan_id=pro.id,
            status="ACTIVE",
            payment_provider="VIETQR",
            current_period_end=period_end,
            cancel_at_period_end=False,
        )
        u_deleted = User(id="sw-m-del", email="deleted@anonymized.invalid", status="DELETED")
        s_deleted = Subscription(
            host_id=u_deleted.id,
            plan_id=pro.id,
            status="ACTIVE",
            payment_provider="VIETQR",
            current_period_end=period_end,
            cancel_at_period_end=False,
        )
        u_canceling = User(id="sw-m-canceling", email="canceling@example.com", status="ACTIVE")
        s_canceling = Subscription(
            host_id=u_canceling.id,
            plan_id=pro.id,
            status="ACTIVE",
            payment_provider="VIETQR",
            current_period_end=period_end,
            cancel_at_period_end=True,
        )
        session.add_all([u_active, s_active, u_deleted, s_deleted, u_canceling, s_canceling])
        await session.commit()

    worker = CreditSweepWorker(
        session_factory=TestSessionFactory,
        redis_client=fake_redis,
        notification_service=notif,
    )

    # T-7 reminder sent only to active non-canceling host
    s7 = await worker.run_sweep_once(now=base)
    assert s7.skipped_lock_held is False
    assert s7.vietqr_reminders_sent == 1

    # T-3 reminder triggers a new milestone email
    s3 = await worker.run_sweep_once(now=period_end - timedelta(days=3))
    assert s3.skipped_lock_held is False
    assert s3.vietqr_reminders_sent == 1

    # T-1 reminder triggers the final milestone email
    s1 = await worker.run_sweep_once(now=period_end - timedelta(hours=12))
    assert s1.skipped_lock_held is False
    assert s1.vietqr_reminders_sent == 1

    assert [e.to_email for e in ses.sent_emails] == [
        "milestone@example.com",
        "milestone@example.com",
        "milestone@example.com",
    ]
    await fake_redis.aclose()


async def test_credit_sweep_continues_when_one_ses_email_fails_and_handles_vietqr_expiry() -> None:
    from app.core.exceptions import BadGatewayException
    from app.integrations.ses import SesClient

    class _PartialFailingSes(SesClient):
        def __init__(self) -> None:
            self.sent_to: list[str] = []

        async def send_email(
            self,
            *,
            to_email: str,
            subject: str,
            html_body: str,
            text_body: str,
        ) -> str:
            if to_email == "bounce@example.com":
                raise BadGatewayException("SES rejected recipient")
            self.sent_to.append(to_email)
            return "ok-msg-id"

    now = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
    fake_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    partial_ses = _PartialFailingSes()
    notif = NotificationService(ses_client=partial_ses, redis_client=fake_redis)

    async with TestSessionFactory() as session:
        plan_repo = PlanRepository(session=session)
        pro = await plan_repo.get_plan_by_code("PRO")
        assert pro is not None

        # Expired VIETQR subscription (must downgrade even with cancel_at_period_end=False)
        u_vqr_exp = User(id="sw-vqr-exp-1", email="vqr_exp_1@example.com")
        w_vqr_exp = Wallet(host_id=u_vqr_exp.id, plan_credits=Decimal("500.00"))
        s_vqr_exp = Subscription(
            host_id=u_vqr_exp.id,
            plan_id=pro.id,
            status="ACTIVE",
            payment_provider="VIETQR",
            current_period_end=now - timedelta(minutes=1),
            cancel_at_period_end=False,
        )
        # Two VietQR hosts due for T-1 reminder: first bounces, second must still receive email
        u_bounce = User(id="sw-vqr-bounce", email="bounce@example.com")
        s_bounce = Subscription(
            host_id=u_bounce.id,
            plan_id=pro.id,
            status="ACTIVE",
            payment_provider="VIETQR",
            current_period_end=now + timedelta(hours=12),
        )
        u_ok = User(id="sw-vqr-ok", email="healthy@example.com")
        s_ok = Subscription(
            host_id=u_ok.id,
            plan_id=pro.id,
            status="ACTIVE",
            payment_provider="VIETQR",
            current_period_end=now + timedelta(days=6),
        )
        session.add_all([u_vqr_exp, w_vqr_exp, s_vqr_exp, u_bounce, s_bounce, u_ok, s_ok])
        await session.commit()

    worker = CreditSweepWorker(
        session_factory=TestSessionFactory,
        redis_client=fake_redis,
        notification_service=notif,
    )
    summary = await worker.run_sweep_once(now=now)
    assert summary.expired_subscriptions == 1
    assert summary.vietqr_reminders_sent == 1
    assert partial_ses.sent_to == ["healthy@example.com"]
    await fake_redis.aclose()


def _sub(**overrides: object) -> Any:
    fields: dict[str, object] = {
        "plan": SimpleNamespace(code="PRO"),
        "status": "ACTIVE",
        "current_period_end": datetime(2026, 12, 1, tzinfo=UTC),
        "cancel_at_period_end": True,
        "payment_provider": "STRIPE",
        "past_due_since": None,
    }
    fields.update(overrides)
    return SimpleNamespace(**fields)


_NOW = datetime(2026, 12, 2, tzinfo=UTC)


@pytest.mark.parametrize(
    ("overrides", "expected"),
    [
        ({}, True),
        ({"cancel_at_period_end": False, "payment_provider": "VIETQR"}, True),
        ({"current_period_end": datetime(2026, 12, 1)}, True),  # naive is UTC
        ({"cancel_at_period_end": False}, False),  # Stripe auto-renew is webhook-driven
        ({"current_period_end": datetime(2026, 12, 3, tzinfo=UTC)}, False),
        ({"current_period_end": None}, False),
        ({"status": "PAST_DUE"}, False),
        ({"plan": SimpleNamespace(code="FREE")}, False),
        ({"plan": None}, False),
    ],
)
def test_is_expired_paid_subscription(overrides: dict[str, object], expected: bool) -> None:
    assert _is_expired_paid_subscription(_sub(**overrides), _NOW) is expected


@pytest.mark.parametrize(
    ("overrides", "expected"),
    [
        ({"status": "PAST_DUE", "past_due_since": datetime(2026, 11, 28, tzinfo=UTC)}, True),
        ({"status": "PAST_DUE", "past_due_since": datetime(2026, 11, 30, tzinfo=UTC)}, False),
        ({"status": "PAST_DUE", "past_due_since": None}, False),
        ({"status": "ACTIVE", "past_due_since": datetime(2026, 11, 1, tzinfo=UTC)}, False),
        (
            {
                "status": "PAST_DUE",
                "past_due_since": datetime(2026, 11, 1, tzinfo=UTC),
                "plan": SimpleNamespace(code="FREE"),
            },
            False,
        ),
    ],
)
def test_is_past_due_beyond_grace(overrides: dict[str, object], expected: bool) -> None:
    grace_cutoff = datetime(2026, 11, 29, tzinfo=UTC)
    assert _is_past_due_beyond_grace(_sub(**overrides), grace_cutoff) is expected


async def test_credit_sweep_keeps_unflushed_live_usage_in_redis_wallets() -> None:
    now = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
    fake_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    async with TestSessionFactory() as session:
        plan_repo = PlanRepository(session=session)
        pro = await plan_repo.get_plan_by_code("PRO")
        assert pro is not None
        session.add_all(
            [
                User(id="sw-live-promo", email="sw_live_promo@example.com"),
                Wallet(
                    host_id="sw-live-promo",
                    promo_credits=Decimal("150.00"),
                    promo_expires_at=now - timedelta(minutes=5),
                    plan_credits=Decimal("100.00"),
                    topup_credits=Decimal("500.00"),
                ),
                User(id="sw-live-sub", email="sw_live_sub@example.com"),
                Wallet(
                    host_id="sw-live-sub",
                    plan_credits=Decimal("400.00"),
                    topup_credits=Decimal("300.00"),
                ),
                Subscription(
                    host_id="sw-live-sub",
                    plan_id=pro.id,
                    status="ACTIVE",
                    payment_provider="STRIPE",
                    current_period_end=now - timedelta(minutes=1),
                    cancel_at_period_end=True,
                ),
            ]
        )
        await session.commit()
    # Live rooms spent 40.00 Cr (promo) and 60.00 Cr (plan) not flushed to PostgreSQL yet.
    for host_id, buckets in (
        ("sw-live-promo", {"promo": "110.00", "plan": "100.00", "topup": "500.00"}),
        ("sw-live-sub", {"promo": "0.00", "plan": "340.00", "topup": "300.00"}),
    ):
        total = sum((Decimal(v) for v in buckets.values()), Decimal("0.00"))
        await fake_redis.hset(
            f"wallet:{{{host_id}}}:credits", mapping={**buckets, "total": f"{total:.2f}"}
        )

    worker = CreditSweepWorker(
        session_factory=TestSessionFactory,
        redis_client=fake_redis,
        notification_service=NotificationService(
            ses_client=MockSesClient(), redis_client=fake_redis
        ),
    )
    summary = await worker.run_sweep_once(now=now)

    assert summary.expired_promos == 1
    assert summary.expired_subscriptions == 1
    # Expired promo: the 40.00 spent stays owed and is flushed from plan next.
    assert await _live_buckets(fake_redis, "wallet:{sw-live-promo}:credits") == {
        "promo": "0.00",
        "plan": "60.00",
        "topup": "500.00",
        "total": "560.00",
    }
    # Downgrade to FREE: the 60.00 spent from plan is now owed by topup.
    assert await _live_buckets(fake_redis, "wallet:{sw-live-sub}:credits") == {
        "promo": "0.00",
        "plan": "0.00",
        "topup": "240.00",
        "total": "240.00",
    }
    await fake_redis.aclose()


async def test_sweep_partial_promo_expiry_and_t3_reminder_only_counts_due_tranche() -> None:
    now = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
    exp_due = now - timedelta(hours=1)
    exp_t3 = now + timedelta(days=2)
    exp_later = now + timedelta(days=25)
    ses = MockSesClient()
    fake_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)

    async with TestSessionFactory() as db:
        db.add_all(
            [
                User(id="sw-fefo-exp", email="fefo_exp@example.com", status="ACTIVE"),
                Wallet(host_id="sw-fefo-exp", promo_credits=Decimal("0.00")),
                User(id="sw-fefo-rem", email="fefo_rem@example.com", status="ACTIVE"),
                Wallet(host_id="sw-fefo-rem", promo_credits=Decimal("0.00")),
            ]
        )
        await db.flush()
        repo = WalletRepository(session=db)
        await repo.credit_bucket_atomic(
            "sw-fefo-exp", "PROMO", Decimal("60.00"), expires_at=exp_due
        )
        await repo.credit_bucket_atomic(
            "sw-fefo-exp", "PROMO", Decimal("200.00"), expires_at=exp_later
        )
        await repo.credit_bucket_atomic(
            "sw-fefo-rem", "PROMO", Decimal("80.00"), expires_at=exp_t3
        )
        await repo.credit_bucket_atomic(
            "sw-fefo-rem", "PROMO", Decimal("200.00"), expires_at=exp_later
        )
        await db.commit()

    await fake_redis.hset(
        "wallet:{sw-fefo-exp}:credits",
        mapping={"promo": "260.00", "plan": "0.00", "topup": "0.00", "total": "260.00"},
    )

    worker = CreditSweepWorker(
        session_factory=TestSessionFactory,
        redis_client=fake_redis,
        notification_service=NotificationService(ses_client=ses, redis_client=fake_redis),
    )
    summary = await worker.run_sweep_once(now=now)
    assert summary.expired_promos == 1
    assert summary.promo_reminders_sent == 1

    # Only the 60.00 expired tranche is removed; 200.00 survives and promo_expires_at advances.
    async with TestSessionFactory() as db:
        w = await WalletRepository(session=db).get_by_host_id("sw-fefo-exp")
        assert w is not None
        assert w.promo_credits == Decimal("200.00")
        assert w.promo_expires_at is not None
        assert abs((ensure_utc(w.promo_expires_at) - exp_later).total_seconds()) < 1

    assert await _live_buckets(fake_redis, "wallet:{sw-fefo-exp}:credits") == {
        "promo": "200.00",
        "plan": "0.00",
        "topup": "0.00",
        "total": "200.00",
    }
    # T-3 reminder reports 80.00 (expiring in 2 days), NOT 280.00.
    assert len(ses.sent_emails) == 1
    assert "80.00" in ses.sent_emails[0].subject
    assert "280.00" not in ses.sent_emails[0].subject
    await fake_redis.aclose()


async def _journal_usage(redis: fakeredis.aioredis.FakeRedis, room_id: str, at: datetime) -> None:
    """Journal 0.50 Cr for a room the way a crashed ingest session would have left it."""
    batch = JournalBatch(
        seq=1,
        started_at=at,
        ended_at=at,
        credits=Decimal("0.50"),
        audio_seconds=Decimal("5.0"),
        mt_chars=0,
        mt_partial_chars=0,
        tts_chars=0,
        listener_seconds=0,
        fanout_events=0,
    )
    await RedisWalletLedger(redis).deduct_and_journal(
        "sw-journal-host", room_id, "crashed-session", batch, deduct=False
    )


async def test_credit_sweep_flushes_usage_journals_left_by_crashed_sessions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = datetime(2026, 12, 6, 12, 0, tzinfo=UTC)
    fake_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    rooms = (
        ("sw-rm-active", "ACTIVE", None),
        ("sw-rm-ended-new", "ENDED", now - timedelta(days=1)),
        ("sw-rm-ended-old", "ENDED", now - timedelta(days=8)),
        ("sw-rm-broken", "PAUSED", None),
    )
    async with TestSessionFactory() as session:
        session.add_all(
            [
                User(id="sw-journal-host", email="sw_journal@example.com"),
                Wallet(host_id="sw-journal-host", plan_credits=Decimal("10.00")),
                *(
                    Room(
                        id=room_id,
                        host_id="sw-journal-host",
                        title=room_id,
                        source_language="vi-VN",
                        target_languages=["en-US"],
                        status=status,
                        ended_at=ended_at,
                        host_token_hash=f"hash-{room_id}",
                    )
                    for room_id, status, ended_at in rooms
                ),
            ]
        )
        await session.commit()
    for room_id, _, _ in rooms:
        await _journal_usage(fake_redis, room_id, now - timedelta(minutes=30))

    # One room's Redis claim fails; the sweep still recovers the others.
    real_claim = UsageJournal.claim

    async def _claim(self: UsageJournal, host_id: str, room_id: str) -> Any:
        if room_id == "sw-rm-broken":
            raise ConnectionError("redis unavailable")
        return await real_claim(self, host_id, room_id)

    monkeypatch.setattr(UsageJournal, "claim", _claim)
    worker = CreditSweepWorker(
        session_factory=TestSessionFactory,
        redis_client=fake_redis,
        notification_service=NotificationService(
            ses_client=MockSesClient(), redis_client=fake_redis
        ),
    )
    summary = await worker.run_sweep_once(now=now)

    assert summary.recovered_usage_journals == 2
    async with TestSessionFactory() as session:
        billed = (
            await session.execute(select(UsageLedger.room_id, UsageLedger.credits_deducted))
        ).all()
        wallet = await WalletRepository(session=session).get_by_host_id("sw-journal-host")
    assert sorted(row for row in billed if row[0].startswith("sw-rm-")) == [
        ("sw-rm-active", Decimal("0.50")),
        ("sw-rm-ended-new", Decimal("0.50")),
    ]
    assert wallet is not None and wallet.plan_credits == Decimal("9.00")
    journal = UsageJournal(fake_redis)
    assert not await journal.has_unflushed("sw-journal-host", "sw-rm-active")
    # Older than the journal TTL: never scanned. Failed: kept for the next sweep.
    assert await journal.has_unflushed("sw-journal-host", "sw-rm-ended-old")
    assert await journal.has_unflushed("sw-journal-host", "sw-rm-broken")

    # A second sweep finds nothing new to bill.
    monkeypatch.setattr(UsageJournal, "claim", real_claim)
    await fake_redis.delete("wallet:{sw-journal-host}:journal:sw-rm-broken")
    assert (await worker.run_sweep_once(now=now)).recovered_usage_journals == 0
    await fake_redis.aclose()


async def test_credit_sweep_recover_usage_journals_falls_back_when_pricing_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from unittest.mock import AsyncMock

    import app.workers.credit_sweep_worker as sweep_mod

    fake_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    now = datetime(2026, 12, 13, 12, 0, tzinfo=UTC)
    monkeypatch.setattr(
        sweep_mod,
        "resolve_active_billing_config",
        AsyncMock(side_effect=RuntimeError("pricing store down")),
    )
    worker = CreditSweepWorker(session_factory=TestSessionFactory, redis_client=fake_redis)
    summary = await worker.run_sweep_once(now=now)
    assert summary.recovered_usage_journals == 0
    await fake_redis.aclose()


async def test_credit_sweep_purges_expired_transcripts_and_isolates_failures() -> None:
    from app.core.exceptions import BadGatewayException
    from app.integrations.s3 import MockS3Client
    from app.models.room import Room, RoomTranscript

    now = datetime.now(UTC)
    async with TestSessionFactory() as session:
        session.add(User(id="sw-tr-host", email="sw_tr@example.com"))
        await session.flush()
        specs = [
            ("sw-tr-exp-ready", "READY", now - timedelta(days=1)),
            ("sw-tr-exp-failed", "FAILED", now - timedelta(hours=2)),
            ("sw-tr-exp-err", "READY", now - timedelta(hours=3)),
            ("sw-tr-valid", "READY", now + timedelta(days=5)),
        ]
        for room_id, st, exp in specs:
            session.add(
                Room(
                    id=room_id,
                    host_id="sw-tr-host",
                    title=room_id,
                    status="ENDED",
                    host_token_hash=f"hash-{room_id}",
                )
            )
            session.add(
                RoomTranscript(
                    room_id=room_id,
                    export_status=st,
                    s3_key_master=f"transcripts/{room_id}/master.json",
                    expires_at=exp,
                )
            )
        await session.commit()

    class _PartialFailS3(MockS3Client):
        async def delete_prefix(
            self, prefix: str, *, raise_on_partial_error: bool = False
        ) -> int:
            if "sw-tr-exp-err" in prefix:
                raise BadGatewayException("S3 error on sw-tr-exp-err")
            return await super().delete_prefix(
                prefix, raise_on_partial_error=raise_on_partial_error
            )

    s3 = _PartialFailS3()
    for room_id in ("sw-tr-exp-ready", "sw-tr-exp-err", "sw-tr-valid"):
        await s3.upload_bytes(f"transcripts/{room_id}/master.json", b"{}")

    fake_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    worker = CreditSweepWorker(
        session_factory=TestSessionFactory,
        redis_client=fake_redis,
        notification_service=NotificationService(
            ses_client=MockSesClient(), redis_client=fake_redis
        ),
        s3_client=s3,
    )
    summary = await worker.run_sweep_once(now=now)
    assert summary.expired_transcripts_deleted == 2
    assert await s3.object_exists("transcripts/sw-tr-exp-ready/master.json") is False
    assert await s3.object_exists("transcripts/sw-tr-valid/master.json") is True

    async with TestSessionFactory() as session:
        rows = {
            r.room_id: r.export_status
            for r in (await session.execute(select(RoomTranscript))).scalars().all()
        }
    assert rows["sw-tr-exp-ready"] == "DELETED"
    assert rows["sw-tr-exp-failed"] == "DELETED"
    assert rows["sw-tr-exp-err"] == "READY"
    assert rows["sw-tr-valid"] == "READY"
    await fake_redis.aclose()


async def test_sweep_expires_overdue_pending_vietqr_transactions() -> None:
    from app.models.wallet import PaymentTransaction

    now = datetime.now(UTC)
    async with TestSessionFactory() as session:
        host = User(
            id="sw-vqr-host",
            email="sw-vqr@example.com",
            role="HOST",
            status="ACTIVE",
        )
        session.add(host)
        session.add(
            PaymentTransaction(
                host_id="sw-vqr-host",
                transaction_id="TR990011",
                type="TOP_UP",
                provider="VIETQR",
                amount=Decimal("10.00"),
                credits_granted=Decimal("1000.00"),
                bonus_credits=Decimal("0.00"),
                bucket="TOPUP",
                status="PENDING",
                metadata_json={"expiresAt": (now - timedelta(minutes=2)).isoformat()},
            )
        )
        # Unreadable expiry: can never be paid automatically, so it must not stay PENDING.
        session.add(
            PaymentTransaction(
                host_id="sw-vqr-host",
                transaction_id="TR990012",
                type="TOP_UP",
                provider="VIETQR",
                amount=Decimal("10.00"),
                credits_granted=Decimal("1000.00"),
                bonus_credits=Decimal("0.00"),
                bucket="TOPUP",
                status="PENDING",
                metadata_json={"expiresAt": "not-a-date"},
            )
        )
        await session.commit()

    fake_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    worker = CreditSweepWorker(
        session_factory=TestSessionFactory,
        redis_client=fake_redis,
        notification_service=NotificationService(
            ses_client=MockSesClient(), redis_client=fake_redis
        ),
    )
    summary = await worker.run_sweep_once(now=now)
    assert summary.expired_vietqr_transactions == 2

    async with TestSessionFactory() as session:
        statuses = dict(
            (
                await session.execute(
                    select(PaymentTransaction.transaction_id, PaymentTransaction.status).where(
                        PaymentTransaction.transaction_id.in_(["TR990011", "TR990012"])
                    )
                )
            ).all()
        )
    assert statuses == {"TR990011": "EXPIRED", "TR990012": "EXPIRED"}
    await fake_redis.aclose()


async def test_sweep_rolls_prepaid_vietqr_cycle_after_early_renewal() -> None:
    now = datetime.now(UTC)
    async with TestSessionFactory() as session:
        pro = await PlanRepository(session=session).get_plan_by_code("PRO")
        assert pro is not None
        # Renewed early: period runs 29 more days, current credits expired a minute ago.
        session.add_all(
            [
                User(id="sw-vqr-roll", email="sw-vqr-roll@example.com"),
                Wallet(
                    host_id="sw-vqr-roll",
                    plan_credits=Decimal("300.00"),
                    plan_credits_expires_at=now - timedelta(minutes=1),
                ),
                Subscription(
                    host_id="sw-vqr-roll",
                    plan_id=pro.id,
                    status="ACTIVE",
                    payment_provider="VIETQR",
                    current_period_start=now - timedelta(days=30),
                    current_period_end=now + timedelta(days=29),
                ),
                # Not due yet: credits still valid.
                User(id="sw-vqr-noroll", email="sw-vqr-noroll@example.com"),
                Wallet(
                    host_id="sw-vqr-noroll",
                    plan_credits=Decimal("300.00"),
                    plan_credits_expires_at=now + timedelta(days=2),
                ),
                Subscription(
                    host_id="sw-vqr-noroll",
                    plan_id=pro.id,
                    status="ACTIVE",
                    payment_provider="VIETQR",
                    current_period_start=now - timedelta(days=28),
                    current_period_end=now + timedelta(days=32),
                ),
            ]
        )
        await session.commit()
        monthly = Decimal(pro.monthly_credits)

    fake_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    worker = CreditSweepWorker(
        session_factory=TestSessionFactory,
        redis_client=fake_redis,
        notification_service=NotificationService(
            ses_client=MockSesClient(), redis_client=fake_redis
        ),
    )
    summary = await worker.run_sweep_once(now=now)
    assert summary.vietqr_cycles_rolled == 1
    assert summary.expired_subscriptions == 0

    async with TestSessionFactory() as session:
        wallet_repo = WalletRepository(session=session)
        rolled = await wallet_repo.get_by_host_id("sw-vqr-roll")
        untouched = await wallet_repo.get_by_host_id("sw-vqr-noroll")
    assert rolled is not None and rolled.plan_credits_expires_at is not None
    assert rolled.plan_credits == monthly
    # Capped at the paid period end (the earlier cycle ran 30 days minus 1 minute).
    assert ensure_utc(rolled.plan_credits_expires_at) == now + timedelta(days=29)
    assert untouched is not None and untouched.plan_credits == Decimal("300.00")
    await fake_redis.aclose()


async def test_sweep_retries_pending_stripe_cancel_after_vietqr_switch() -> None:
    from app.integrations.stripe import MockStripeClient
    from app.models.wallet import PaymentTransaction

    now = datetime.now(UTC)
    async with TestSessionFactory() as session:
        session.add(User(id="sw-vqr-cancel", email="sw-vqr-cancel@example.com"))
        session.add(
            PaymentTransaction(
                host_id="sw-vqr-cancel",
                transaction_id="TR990021",
                type="SUBSCRIPTION",
                provider="VIETQR",
                amount=Decimal("2000.00"),
                credits_granted=Decimal("2000.00"),
                bonus_credits=Decimal("0.00"),
                bucket="PLAN",
                status="SUCCEEDED",
                metadata_json={"pendingStripeCancel": "sub_stuck_1"},
            )
        )
        await session.commit()

    fake_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    stripe = MockStripeClient()
    worker = CreditSweepWorker(
        session_factory=TestSessionFactory,
        redis_client=fake_redis,
        notification_service=NotificationService(
            ses_client=MockSesClient(), redis_client=fake_redis
        ),
        stripe_client=stripe,
    )
    summary = await worker.run_sweep_once(now=now)
    assert summary.stripe_cancels_retried == 1
    assert stripe.cancelled_subscriptions == ["sub_stuck_1"]

    async with TestSessionFactory() as session:
        tx = (
            await session.execute(
                select(PaymentTransaction).where(PaymentTransaction.transaction_id == "TR990021")
            )
        ).scalar_one()
    assert "pendingStripeCancel" not in tx.metadata_json
    # Nothing left to retry on the next run.
    assert (await worker.run_sweep_once(now=now)).stripe_cancels_retried == 0
    await fake_redis.aclose()
