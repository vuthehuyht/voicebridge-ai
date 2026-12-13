"""Unit tests for 3-bucket WalletRepository (app.repositories.wallet_repository)."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundException, PaymentRequiredException
from app.models.user import User
from app.models.wallet import PaymentTransaction, PromoCode, PromoRedemption, Wallet
from app.repositories.wallet_repository import WalletRepository
from app.utils.time import ensure_utc


async def test_wallet_repository_three_bucket_deduction_order(db_session: AsyncSession) -> None:
    repo = WalletRepository(session=db_session)
    host_id = "wallet-host-101"

    user = User(id=host_id, email="wallet101@example.com")
    wallet = Wallet(
        host_id=host_id,
        promo_credits=Decimal("50.00"),
        plan_credits=Decimal("100.00"),
        topup_credits=Decimal("200.00"),
    )
    db_session.add_all([user, wallet])
    await db_session.flush()

    # Deduct 180 Cr -> drains 50 Promo, 100 Plan, and 30 Top-up
    updated, breakdown = await repo.deduct_credits_atomic(host_id=host_id, amount=Decimal("180.00"))
    assert breakdown == {
        "promo": Decimal("50.00"),
        "plan": Decimal("100.00"),
        "topup": Decimal("30.00"),
    }
    assert updated.promo_credits == Decimal("0.00")
    assert updated.plan_credits == Decimal("0.00")
    assert updated.topup_credits == Decimal("170.00")
    assert updated.total_credits == Decimal("170.00")

    # Overdraft rejected without mutating remaining balance
    with pytest.raises(PaymentRequiredException, match="Insufficient credits"):
        await repo.deduct_credits_atomic(host_id=host_id, amount=Decimal("200.00"))

    # Credit TOPUP bucket
    credited = await repo.credit_bucket_atomic(
        host_id=host_id, bucket="TOPUP", amount=Decimal("30.00")
    )
    assert credited.topup_credits == Decimal("200.00")

    # Non-existent host raises NotFoundException
    with pytest.raises(NotFoundException):
        await repo.credit_bucket_atomic(
            host_id="unknown-host", bucket="TOPUP", amount=Decimal("10.00")
        )


async def test_wallet_repository_promo_expiry_queries(db_session: AsyncSession) -> None:
    repo = WalletRepository(session=db_session)
    now = datetime.now(UTC)

    u_expired = User(id="host-promo-exp", email="pexp@example.com")
    u_soon = User(id="host-promo-soon", email="psoon@example.com")
    w_expired = Wallet(
        host_id=u_expired.id,
        promo_credits=Decimal("100.00"),
        promo_expires_at=now - timedelta(minutes=10),
    )
    w_soon = Wallet(
        host_id=u_soon.id,
        promo_credits=Decimal("50.00"),
        promo_expires_at=now + timedelta(days=2),
    )
    db_session.add_all([u_expired, u_soon, w_expired, w_soon])
    await db_session.flush()

    expired = await repo.list_wallets_with_expired_promo(now)
    assert [w.host_id for w in expired] == [u_expired.id]

    expiring = await repo.list_wallets_with_expiring_promo(now, within_days=3)
    assert [w.host_id for w in expiring] == [u_soon.id]


async def test_wallet_repository_transactions_and_promo(db_session: AsyncSession) -> None:
    repo = WalletRepository(session=db_session)
    host_id = "wallet-host-102"

    user = User(id=host_id, email="wallet102@example.com")
    wallet = Wallet(host_id=host_id)
    db_session.add_all([user, wallet])
    await db_session.flush()

    tx = PaymentTransaction(
        host_id=host_id,
        transaction_id="stripe_ch_9999",
        type="TOP_UP",
        provider="STRIPE",
        amount=Decimal("50.0000"),
        credits_granted=Decimal("50.00"),
        bucket="TOPUP",
        status="SUCCEEDED",
    )
    saved_tx = await repo.create_transaction(tx)
    assert saved_tx.id is not None

    fetched_tx = await repo.get_transaction_by_provider_id("stripe_ch_9999")
    assert fetched_tx is not None
    assert fetched_tx.credits_granted == Decimal("50.00")

    tx_list = await repo.list_transactions(host_id=host_id)
    assert len(tx_list) == 1

    promo = PromoCode(
        code="PROMO50",
        credit_amount=Decimal("5.0000"),
        max_redemptions=10,
        redemptions_count=0,
        is_active=True,
    )
    db_session.add(promo)
    await db_session.flush()

    found_promo = await repo.get_promo_code_by_code("promo50")
    assert found_promo is not None
    assert found_promo.code == "PROMO50"

    redemption = PromoRedemption(
        promo_code_id=found_promo.id,
        user_id=host_id,
        credit_amount=found_promo.credit_amount,
    )
    recorded_redemption = await repo.record_promo_redemption(redemption)
    assert recorded_redemption.id is not None


async def test_wallet_repository_stacking_promo_handles_naive_and_aware_datetimes(
    db_session: AsyncSession,
) -> None:
    repo = WalletRepository(session=db_session)
    host_id = "wallet-host-promo-stack"
    user = User(id=host_id, email="promo_stack@example.com")
    # Simulate naive datetime returned by SQLite for an existing promo expiry
    earlier = datetime.now(UTC) + timedelta(days=10)
    wallet = Wallet(
        host_id=host_id,
        promo_credits=Decimal("200.00"),
        promo_expires_at=earlier.replace(tzinfo=None),
    )
    db_session.add_all([user, wallet])
    await db_session.flush()

    later = datetime.now(UTC) + timedelta(days=30)
    updated = await repo.credit_bucket_atomic(
        host_id=host_id,
        bucket="PROMO",
        amount=Decimal("50.00"),
        expires_at=later,
    )
    assert updated.promo_credits == Decimal("250.00")
    assert updated.promo_expires_at is not None
    assert updated.promo_expires_at.replace(tzinfo=UTC) >= earlier


async def test_wallet_repository_for_update_refreshes_stale_identity_and_clears_zero_promo_expiry(
    db_session: AsyncSession,
) -> None:
    from sqlalchemy import update as sa_update

    repo = WalletRepository(session=db_session)
    host_id = "wallet-host-stale-refresh"
    now = datetime.now(UTC)

    user = User(id=host_id, email="stale@example.com")
    wallet = Wallet(
        host_id=host_id,
        promo_credits=Decimal("50.00"),
        promo_expires_at=now + timedelta(days=25),
        topup_credits=Decimal("10.00"),
    )
    db_session.add_all([user, wallet])
    await db_session.flush()

    # Simulate an out-of-band SQL update while the old ORM instance is cached in identity_map
    await db_session.execute(
        sa_update(Wallet)
        .where(Wallet.host_id == host_id)
        .values(topup_credits=Decimal("90.00"))
        .execution_options(synchronize_session=False)
    )
    refreshed = await repo.get_by_host_id(host_id, for_update=True)
    assert refreshed is not None
    assert refreshed.topup_credits == Decimal("90.00")

    # Draining promo_credits to 0.00 clears promo_expires_at so a future short promo sets its own
    drained, _ = await repo.deduct_credits_atomic(host_id=host_id, amount=Decimal("50.00"))
    assert drained.promo_credits == Decimal("0.00")
    assert drained.promo_expires_at is None

    short_exp = now + timedelta(days=7)
    recredited = await repo.credit_bucket_atomic(
        host_id=host_id,
        bucket="PROMO",
        amount=Decimal("25.00"),
        expires_at=short_exp,
    )
    assert recredited.promo_expires_at is not None
    assert recredited.promo_expires_at.replace(tzinfo=UTC) == short_exp

    # Sub-cent amount that quantizes to 0.00 must be rejected
    with pytest.raises(ValueError, match="strictly positive"):
        await repo.credit_bucket_atomic(
            host_id=host_id,
            bucket="TOPUP",
            amount=Decimal("0.001"),
        )


async def test_wallet_repository_cap_to_balance_and_usage_ledger_aggregates(
    db_session: AsyncSession,
) -> None:
    from app.models.room import Room, UsageLedger

    repo = WalletRepository(session=db_session)
    host_id = "wallet-cap-host"
    room_id = "rm-cap-1"
    db_session.add(User(id=host_id, email="cap@example.com"))
    db_session.add(Wallet(host_id=host_id, promo_credits=Decimal("1.20")))
    db_session.add(
        Room(
            id=room_id,
            host_id=host_id,
            room_code="123-456",
            title="Cap Room",
            mode="BROADCAST",
            source_language="vi-VN",
            target_languages=["en-US"],
            host_token_hash="test_hash",
        )
    )
    await db_session.flush()

    assert await repo.get_next_usage_interval_index(room_id) == 1
    db_session.add(
        UsageLedger(
            room_id=room_id,
            interval_index=1,
            start_time=datetime.now(UTC),
            end_time=datetime.now(UTC),
            duration_seconds=Decimal("15.00"),
            listener_seconds=0,
            audio_seconds=Decimal("1.00"),
            total_cost=Decimal("0.005000"),
            credits_deducted=Decimal("0.50"),
            deducted_breakdown={"promo": "0.50", "plan": "0.00", "topup": "0.00"},
        )
    )
    await db_session.flush()
    assert await repo.get_next_usage_interval_index(room_id) == 2

    total, breakdown = await repo.sum_usage_ledgers_for_room(room_id)
    assert total == Decimal("0.50")
    assert breakdown == {
        "promo": Decimal("0.50"),
        "plan": Decimal("0.00"),
        "topup": Decimal("0.00"),
    }

    # cap_to_balance=True drains remaining 1.20 Cr instead of raising InsufficientWalletBalance
    drained, bd = await repo.deduct_credits_atomic(
        host_id=host_id, amount=Decimal("5.00"), cap_to_balance=True
    )
    assert drained.total_credits == Decimal("0.00")
    assert bd["promo"] == Decimal("1.20")


async def test_get_latest_pending_auto_topup_ignores_other_types_states_and_stale_rows(
    db_session: AsyncSession,
) -> None:
    repo = WalletRepository(session=db_session)
    now = datetime.now(UTC)
    db_session.add_all(
        [
            User(id="auto-pending-host", email="autopending@example.com"),
            User(id="other-host", email="other@example.com"),
        ]
    )

    def _tx(ref: str, *, host: str = "auto-pending-host", **kwargs: object) -> PaymentTransaction:
        values: dict[str, object] = {
            "type": "AUTO_TOP_UP",
            "status": "PENDING",
            "created_at": now - timedelta(minutes=5),
        }
        values.update(kwargs)
        return PaymentTransaction(
            host_id=host,
            transaction_id=ref,
            provider="STRIPE",
            amount=Decimal("1100.00"),
            credits_granted=Decimal("1100.00"),
            **values,
        )

    db_session.add_all(
        [
            _tx("autotopup_old_pending", created_at=now - timedelta(minutes=30)),
            _tx("autotopup_latest_pending", created_at=now - timedelta(minutes=1)),
            _tx("autotopup_stale", created_at=now - timedelta(hours=30)),
            _tx("autotopup_failed", status="FAILED"),
            _tx("topup_checkout_pending", type="TOP_UP", created_at=now),
            _tx("autotopup_other_host", host="other-host", created_at=now),
        ]
    )
    await db_session.commit()

    pending = await repo.get_latest_pending_auto_topup(
        "auto-pending-host", created_after=now - timedelta(hours=23)
    )
    assert pending is not None
    assert pending.transaction_id == "autotopup_latest_pending"

    none_left = await repo.get_latest_pending_auto_topup(
        "auto-pending-host", created_after=now
    )
    assert none_left is None


async def test_wallet_repo_promo_grants_fefo_legacy_backfill_and_expiring_sum(
    db_session: AsyncSession,
) -> None:
    repo = WalletRepository(session=db_session)
    now = datetime.now(UTC)
    exp_legacy = now + timedelta(days=2)
    exp_new = now + timedelta(days=25)
    host_id = "repo-fefo-host"

    db_session.add(User(id=host_id, email="repofefo@example.com"))
    db_session.add(
        Wallet(
            host_id=host_id,
            promo_credits=Decimal("50.00"),
            promo_expires_at=exp_legacy,
        )
    )
    await db_session.flush()

    # Stacking a new grant preserves the legacy 50 Cr tranche and keeps earliest promo_expires_at.
    wallet = await repo.credit_bucket_atomic(
        host_id=host_id,
        bucket="PROMO",
        amount=Decimal("100.00"),
        expires_at=exp_new,
        source_reference="promo_NEW_repo",
    )
    assert wallet.promo_credits == Decimal("150.00")
    grants = await repo.list_active_promo_grants(host_id)
    assert len(grants) == 2
    assert grants[0].source_reference == "legacy_balance"
    assert grants[1].source_reference == "promo_NEW_repo"

    # T-3 reminder sum counts only the 50 Cr expiring within 3 days, not the 25-day grant.
    expiring_soon = await repo.sum_expiring_promo_credits(wallet, cutoff=now + timedelta(days=3))
    assert expiring_soon == Decimal("50.00")

    # Deduct 70 Cr -> consumes all 50 Cr from legacy tranche + 20 Cr from new tranche (FEFO).
    await repo.deduct_credits_atomic(host_id, Decimal("70.00"))
    remaining_grants = await repo.list_active_promo_grants(host_id)
    assert len(remaining_grants) == 1
    assert remaining_grants[0].remaining_credits == Decimal("80.00")
    assert wallet.promo_expires_at is not None
    assert abs((ensure_utc(wallet.promo_expires_at) - exp_new).total_seconds()) < 1


async def test_wallet_repository_debit_bucket_atomic(db_session: AsyncSession) -> None:
    from app.core.exceptions import AdminInsufficientBucketBalanceException
    from app.models.wallet import WalletPromoGrant

    repo = WalletRepository(session=db_session)
    host_id = "wallet-host-debit-1"
    now = datetime.now(UTC)

    user = User(id=host_id, email="debit1@example.com")
    wallet = Wallet(
        host_id=host_id,
        promo_credits=Decimal("50.00"),
        promo_expires_at=now + timedelta(days=5),
        plan_credits=Decimal("100.00"),
        topup_credits=Decimal("30.00"),
    )
    grant1 = WalletPromoGrant(
        host_id=host_id,
        initial_credits=Decimal("20.00"),
        remaining_credits=Decimal("20.00"),
        expires_at=now + timedelta(days=5),
        source_reference="g1",
    )
    grant2 = WalletPromoGrant(
        host_id=host_id,
        initial_credits=Decimal("30.00"),
        remaining_credits=Decimal("30.00"),
        expires_at=now + timedelta(days=10),
        source_reference="g2",
    )
    db_session.add_all([user, wallet, grant1, grant2])
    await db_session.flush()

    # Debit PROMO FEFO (consumes grant1 + 5 from grant2 -> earliest expiry shifts to +10d)
    updated = await repo.debit_bucket_atomic(host_id, "PROMO", Decimal("25.00"))
    assert updated.promo_credits == Decimal("25.00")
    assert ensure_utc(updated.promo_expires_at) >= now + timedelta(days=9)

    # Debit PLAN and TOPUP buckets independently
    updated = await repo.debit_bucket_atomic(host_id, "PLAN", Decimal("40.00"))
    assert updated.plan_credits == Decimal("60.00")

    updated = await repo.debit_bucket_atomic(host_id, "TOPUP", Decimal("10.00"))
    assert updated.topup_credits == Decimal("20.00")

    # Insufficient balance in target bucket raises AdminInsufficientBucketBalanceException
    with pytest.raises(AdminInsufficientBucketBalanceException):
        await repo.debit_bucket_atomic(host_id, "TOPUP", Decimal("50.00"))

    # Unsupported bucket raises ValueError
    from typing import Any, cast

    with pytest.raises(ValueError, match="Unsupported credit bucket"):
        await repo.debit_bucket_atomic(host_id, cast(Any, "INVALID"), Decimal("5.00"))


async def test_wallet_repository_preferred_bucket_deduction(db_session: AsyncSession) -> None:
    repo = WalletRepository(session=db_session)
    host_id = "wallet-host-pref-1"
    user = User(id=host_id, email="pref1@example.com")
    wallet = Wallet(
        host_id=host_id,
        promo_credits=Decimal("200.00"),
        plan_credits=Decimal("300.00"),
        topup_credits=Decimal("150.00"),
    )
    db_session.add_all([user, wallet])
    await db_session.flush()

    updated, breakdown = await repo.deduct_credits_atomic(
        host_id=host_id,
        amount=Decimal("200.00"),
        preferred_bucket="TOPUP",
    )
    assert breakdown == {
        "promo": Decimal("50.00"),
        "plan": Decimal("0.00"),
        "topup": Decimal("150.00"),
    }
    assert updated.topup_credits == Decimal("0.00")
    assert updated.promo_credits == Decimal("150.00")
    assert updated.plan_credits == Decimal("300.00")


async def test_wallet_repository_expire_due_promo_grants_records_expired_credits(
    db_session: AsyncSession,
) -> None:
    from app.models.wallet import WalletPromoGrant

    repo = WalletRepository(session=db_session)
    host_id = "wallet-host-exp-grant"
    now = datetime.now(UTC)

    user = User(id=host_id, email="expgrant@example.com")
    wallet = Wallet(
        host_id=host_id,
        promo_credits=Decimal("60.00"),
        promo_expires_at=now - timedelta(hours=1),
    )
    grant = WalletPromoGrant(
        host_id=host_id,
        initial_credits=Decimal("100.00"),
        remaining_credits=Decimal("60.00"),
        expires_at=now - timedelta(hours=1),
        source_reference="promo_VIP_wallet-host-exp-grant",
    )
    db_session.add_all([user, wallet, grant])
    await db_session.flush()

    expired = await repo.expire_due_promo_grants(wallet, now=now)
    assert expired == Decimal("60.00")
    assert grant.remaining_credits == Decimal("0.00")
    assert grant.expired_credits == Decimal("60.00")


async def test_list_vietqr_transactions_pending_stripe_cancel(db_session: AsyncSession) -> None:
    repo = WalletRepository(session=db_session)
    db_session.add(User(id="wallet-host-cancel", email="cancel@example.com"))

    def tx(code: str, tx_type: str, provider: str, meta: dict[str, object]) -> PaymentTransaction:
        return PaymentTransaction(
            host_id="wallet-host-cancel",
            transaction_id=code,
            type=tx_type,
            provider=provider,
            amount=Decimal("1.00"),
            credits_granted=Decimal("1.00"),
            bonus_credits=Decimal("0.00"),
            status="SUCCEEDED",
            metadata_json=meta,
        )

    db_session.add_all(
        [
            tx("TR700001", "SUBSCRIPTION", "VIETQR", {"pendingStripeCancel": "sub_1"}),
            tx("TR700002", "SUBSCRIPTION", "VIETQR", {"stripeCancelledSubscriptionId": "s"}),
            tx("TR700003", "TOP_UP", "VIETQR", {"pendingStripeCancel": "sub_3"}),
            tx("cs_700004", "SUBSCRIPTION", "STRIPE", {"pendingStripeCancel": "sub_4"}),
        ]
    )
    await db_session.commit()

    rows = await repo.list_vietqr_transactions_pending_stripe_cancel("pendingStripeCancel")
    assert [row.transaction_id for row in rows] == ["TR700001"]


@pytest.mark.asyncio
async def test_wallet_repo_promo_type_filter_and_pending_ttl(db_session: AsyncSession) -> None:
    from datetime import UTC, datetime, timedelta
    from decimal import Decimal

    from app.models.user import User
    from app.models.wallet import PaymentTransaction, PromoCode
    from app.repositories.wallet_repository import PENDING_PROMO_LOCK_TTL_SECONDS

    repo = WalletRepository(session=db_session)
    now = datetime.now(UTC)

    host = User(id="host_repo_ttl", email="repo_ttl@example.com", role="HOST", status="ACTIVE")
    stripe_promo = PromoCode(
        code="STRIPE_ONLY_R",
        promo_type="STRIPE_DISCOUNT",
        credit_amount=Decimal("0.00"),
        discount_type="PERCENT",
        discount_value=Decimal("10.00"),
        applies_to="BOTH",
        duration="once",
        stripe_coupon_id="cpn_r1",
        stripe_promotion_code_id="promo_r1",
        max_redemptions=5,
        is_active=True,
    )
    db_session.add_all([host, stripe_promo])
    await db_session.flush()

    # claim_promo_code_atomic only claims CREDIT_GRANT rows
    assert await repo.claim_promo_code_atomic("STRIPE_ONLY_R", now) is None

    # Expired PENDING tx does not lock or count
    expired_tx = PaymentTransaction(
        host_id=host.id,
        transaction_id="tx_ttl_old",
        type="TOP_UP",
        provider="STRIPE",
        amount=Decimal("100.00"),
        credits_granted=Decimal("100.00"),
        bonus_credits=Decimal("0.00"),
        bucket="TOPUP",
        status="PENDING",
        metadata_json={"promoCodeId": str(stripe_promo.id)},
        created_at=now - timedelta(seconds=PENDING_PROMO_LOCK_TTL_SECONDS + 60),
    )
    fresh_tx = PaymentTransaction(
        host_id=host.id,
        transaction_id="tx_ttl_fresh",
        type="TOP_UP",
        provider="STRIPE",
        amount=Decimal("100.00"),
        credits_granted=Decimal("100.00"),
        bonus_credits=Decimal("0.00"),
        bucket="TOPUP",
        status="PENDING",
        metadata_json={"promoCodeId": str(stripe_promo.id)},
        created_at=now - timedelta(seconds=30),
    )
    db_session.add(expired_tx)
    await db_session.flush()
    assert await repo.has_pending_stripe_promo_checkout(host.id, stripe_promo.id, now=now) is False
    assert await repo.count_pending_stripe_promo_checkouts(stripe_promo.id, now=now) == 0

    other_promo_tx = PaymentTransaction(
        host_id=host.id,
        transaction_id="tx_ttl_other_promo",
        type="TOP_UP",
        provider="STRIPE",
        amount=Decimal("100.00"),
        credits_granted=Decimal("100.00"),
        bonus_credits=Decimal("0.00"),
        bucket="TOPUP",
        status="PENDING",
        metadata_json={"promoCodeId": "00000000-0000-0000-0000-000000000000"},
        created_at=now - timedelta(seconds=30),
    )
    db_session.add_all([fresh_tx, other_promo_tx])
    await db_session.flush()
    assert await repo.has_pending_stripe_promo_checkout(host.id, stripe_promo.id, now=now) is True
    assert await repo.count_pending_stripe_promo_checkouts(stripe_promo.id, now=now) == 1
    listed = await repo.list_host_pending_stripe_promo_checkouts(host.id, stripe_promo.id, now=now)
    assert [tx.transaction_id for tx in listed] == ["tx_ttl_fresh"]
    assert (
        await repo.list_host_pending_stripe_promo_checkouts(
            "someone_else", stripe_promo.id, now=now
        )
        == []
    )
