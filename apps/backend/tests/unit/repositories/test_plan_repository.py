"""Unit tests for PlanRepository (app.repositories.plan_repository)."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.plan import CreditLedger, Subscription
from app.models.user import User
from app.repositories.plan_repository import PlanRepository, subscription_change_lock_stmt


async def test_seed_default_catalog_is_idempotent(db_session: AsyncSession) -> None:
    repo = PlanRepository(session=db_session)
    await repo.seed_default_catalog()
    await repo.seed_default_catalog()

    plans = await repo.list_active_plans()
    assert [p.code for p in plans] == ["FREE", "PRO", "BUSINESS", "ENTERPRISE"]

    packs = await repo.list_active_credit_packs()
    assert [p.code for p in packs] == ["PACK_S", "PACK_M", "PACK_L"]


async def test_subscription_expiry_and_reminder_queries(db_session: AsyncSession) -> None:
    repo = PlanRepository(session=db_session)
    await repo.seed_default_catalog()
    pro = await repo.get_plan_by_code("PRO")
    assert pro is not None

    now = datetime.now(UTC)
    u_vietqr_exp = User(id="host-vqr-exp", email="vqr_exp@example.com")
    u_past_due = User(id="host-pd-exp", email="pd_exp@example.com")
    u_vietqr_remind = User(id="host-vqr-rem", email="vqr_rem@example.com")
    db_session.add_all([u_vietqr_exp, u_past_due, u_vietqr_remind])
    await db_session.flush()

    await repo.create_subscription(
        Subscription(
            host_id=u_vietqr_exp.id,
            plan_id=pro.id,
            status="ACTIVE",
            payment_provider="VIETQR",
            current_period_end=now - timedelta(hours=1),
        )
    )
    await repo.create_subscription(
        Subscription(
            host_id=u_past_due.id,
            plan_id=pro.id,
            status="PAST_DUE",
            payment_provider="STRIPE",
            past_due_since=now - timedelta(days=4),
        )
    )
    await repo.create_subscription(
        Subscription(
            host_id=u_vietqr_remind.id,
            plan_id=pro.id,
            status="ACTIVE",
            payment_provider="VIETQR",
            current_period_end=now + timedelta(days=3),
        )
    )

    expirable = await repo.list_expirable_subscriptions(now)
    assert [s.host_id for s in expirable] == [u_vietqr_exp.id]

    past_due = await repo.list_past_due_subscriptions_exceeding_grace(now - timedelta(days=3))
    assert [s.host_id for s in past_due] == [u_past_due.id]

    reminders = await repo.list_vietqr_renewal_candidates(now, max_days=7)
    assert [s.host_id for s in reminders] == [u_vietqr_remind.id]

    entry = await repo.record_credit_ledger(
        CreditLedger(
            host_id=u_vietqr_exp.id,
            event_type="CREDIT_EXPIRED",
            description="Expired plan credits",
            credits_delta=Decimal("-100.00"),
            bucket_breakdown={"promo": "0.00", "plan": "-100.00", "topup": "0.00"},
            balance_after=Decimal("0.00"),
        )
    )
    assert entry.id is not None
    history = await repo.list_credit_ledger(u_vietqr_exp.id)
    assert len(history) == 1


async def test_mark_subscription_cancelled_clears_pending_changes_but_keeps_stripe_id(
    db_session: AsyncSession,
) -> None:
    repo = PlanRepository(session=db_session)
    pro = await repo.get_plan_by_code("PRO")
    free = await repo.get_plan_by_code("FREE")
    assert pro is not None and free is not None
    db_session.add(User(id="cancel-host", email="cancel@example.com", role="HOST"))
    now = datetime.now(UTC)
    sub = Subscription(
        host_id="cancel-host",
        plan_id=pro.id,
        status="PAST_DUE",
        payment_provider="STRIPE",
        external_subscription_id="sub_keep_me",
        current_period_end=now + timedelta(days=10),
        past_due_since=now,
        cancel_at_period_end=True,
        scheduled_plan_id=free.id,
    )
    db_session.add(sub)
    await db_session.commit()

    await repo.mark_subscription_cancelled(sub)
    await db_session.commit()

    db_session.expire_all()
    stored = await repo.get_subscription_by_host_id("cancel-host")
    assert stored is not None
    assert stored.status == "CANCELLED"
    assert stored.past_due_since is None
    assert stored.cancel_at_period_end is False
    assert stored.scheduled_plan_id is None
    assert stored.external_subscription_id == "sub_keep_me"
    assert stored.payment_provider == "STRIPE"


def test_subscription_change_lock_is_a_transaction_advisory_lock_keyed_by_host() -> None:
    from sqlalchemy.dialects import postgresql

    compiled = subscription_change_lock_stmt("host-42").compile(
        dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}
    )

    assert str(compiled) == (
        "SELECT pg_advisory_xact_lock(hashtextextended('subscription_change:host-42', 0)) "
        "AS pg_advisory_xact_lock_1"
    )


async def test_lock_subscription_changes_is_a_no_op_without_postgresql(
    db_session: AsyncSession,
) -> None:
    statements: list[object] = []
    real_execute = db_session.execute

    async def _capture(stmt, *args, **kwargs):  # type: ignore[no-untyped-def]
        statements.append(stmt)
        return await real_execute(stmt, *args, **kwargs)

    db_session.execute = _capture  # type: ignore[method-assign]
    try:
        await PlanRepository(session=db_session).lock_subscription_changes("host-42")
    finally:
        db_session.execute = real_execute  # type: ignore[method-assign]

    assert statements == []


async def test_plan_repo_list_all_includes_inactive_plans_and_packs(
    db_session: AsyncSession,
) -> None:
    repo = PlanRepository(session=db_session)
    await repo.seed_default_catalog()

    pro = await repo.get_plan_by_code("PRO")
    pack_s = await repo.get_credit_pack_by_code("PACK_S")
    assert pro is not None and pack_s is not None
    pro.is_active = False
    pack_s.is_active = False
    await db_session.flush()

    active_plans = await repo.list_active_plans()
    all_plans = await repo.list_all_plans()
    assert len(all_plans) == len(active_plans) + 1
    assert any(p.code == "PRO" and not p.is_active for p in all_plans)

    active_packs = await repo.list_active_credit_packs()
    all_packs = await repo.list_all_credit_packs()
    assert len(all_packs) == len(active_packs) + 1
    assert any(pk.code == "PACK_S" and not pk.is_active for pk in all_packs)


async def test_list_vietqr_host_ids_due_cycle_grant(db_session: AsyncSession) -> None:
    from app.models.wallet import Wallet

    repo = PlanRepository(session=db_session)
    await repo.seed_default_catalog()
    pro = await repo.get_plan_by_code("PRO")
    assert pro is not None
    now = datetime.now(UTC)

    def host(host_id: str, *, provider: str, credits_expire: datetime, period_end: datetime):
        return [
            User(id=host_id, email=f"{host_id}@example.com"),
            Wallet(host_id=host_id, plan_credits_expires_at=credits_expire),
            Subscription(
                host_id=host_id,
                plan_id=pro.id,
                status="ACTIVE",
                payment_provider=provider,
                current_period_end=period_end,
            ),
        ]

    later = now + timedelta(days=20)
    db_session.add_all(
        host("cyc-due", provider="VIETQR", credits_expire=now - timedelta(minutes=1),
             period_end=later)
        + host("cyc-valid", provider="VIETQR", credits_expire=now + timedelta(days=1),
               period_end=later)
        + host("cyc-stripe", provider="STRIPE", credits_expire=now - timedelta(minutes=1),
               period_end=later)
        # Period already over: the expiry step downgrades it instead.
        + host("cyc-ended", provider="VIETQR", credits_expire=now - timedelta(days=1),
               period_end=now - timedelta(minutes=1))
    )
    await db_session.commit()

    assert await repo.list_vietqr_host_ids_due_cycle_grant(now) == ["cyc-due"]
