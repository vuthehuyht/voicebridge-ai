"""Unit tests for Wallet, PaymentTransaction, and Promo ORM models (app.models.wallet)."""

from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from tests.conftest import TestSessionFactory

from app.models.user import User
from app.models.wallet import PaymentTransaction, PromoCode, PromoRedemption, Wallet


async def test_wallet_and_payment_transactions(db_session: AsyncSession) -> None:
    user_id = "host-wallet-test-sub"
    user = User(id=user_id, email="wallet_host@example.com")
    wallet = Wallet(
        host_id=user_id,
        promo_credits=Decimal("5.50"),
        topup_credits=Decimal("20.00"),
        auto_degrade_tts=True,
        auto_topup_enabled=False,
    )
    tx = PaymentTransaction(
        host_id=user_id,
        transaction_id="stripe_pi_test_123",
        type="TOP_UP",
        provider="STRIPE",
        amount=Decimal("20.0000"),
        credits_granted=Decimal("20.00"),
        bucket="TOPUP",
        status="SUCCEEDED",
        metadata_json={"brand": "Visa", "last4": "4242"},
    )
    db_session.add_all([user, wallet, tx])
    await db_session.flush()

    stmt = select(Wallet).where(Wallet.host_id == user_id)
    fetched_wallet = (await db_session.execute(stmt)).scalar_one()
    assert fetched_wallet.balance == Decimal("25.50")
    assert fetched_wallet.total_credits == Decimal("25.50")
    assert fetched_wallet.auto_degrade_tts is True

    tx_stmt = select(PaymentTransaction).where(PaymentTransaction.host_id == user_id)
    fetched_tx = (await db_session.execute(tx_stmt)).scalar_one()
    assert fetched_tx.transaction_id == "stripe_pi_test_123"
    assert fetched_tx.amount == Decimal("20.0000")


async def test_promo_codes_and_redemptions(db_session: AsyncSession) -> None:
    user_id = "promo-test-sub"
    user = User(id=user_id, email="promo_user@example.com")
    promo = PromoCode(
        code="WELCOME2026",
        credit_amount=Decimal("5.0000"),
        max_redemptions=100,
        redemptions_count=0,
    )
    db_session.add_all([user, promo])
    await db_session.flush()

    redemption = PromoRedemption(
        promo_code_id=promo.id,
        user_id=user_id,
        credit_amount=promo.credit_amount,
    )
    db_session.add(redemption)
    await db_session.flush()

    # Second redemption by the same user should fail unique constraint
    duplicate_redemption = PromoRedemption(
        promo_code_id=promo.id,
        user_id=user_id,
        credit_amount=promo.credit_amount,
    )
    db_session.add(duplicate_redemption)
    with pytest.raises(IntegrityError):
        await db_session.flush()
    await db_session.rollback()


async def test_wallet_version_is_bumped_in_sql_by_every_real_update() -> None:
    async with TestSessionFactory() as setup:
        setup.add_all(
            [
                User(id="host-wallet-version", email="wallet_version@example.com"),
                Wallet(host_id="host-wallet-version", plan_credits=Decimal("10.00")),
            ]
        )
        await setup.commit()

    async with TestSessionFactory() as stale, TestSessionFactory() as fresh:
        stale_wallet = (
            await stale.execute(select(Wallet).where(Wallet.host_id == "host-wallet-version"))
        ).scalar_one()
        fresh_wallet = (
            await fresh.execute(select(Wallet).where(Wallet.host_id == "host-wallet-version"))
        ).scalar_one()
        assert stale_wallet.version == fresh_wallet.version == 0

        fresh_wallet.plan_credits = Decimal("5.00")
        await fresh.commit()
        # Read back from the flush (eager_defaults): no lazy load after commit.
        assert fresh_wallet.version == 1

        # A writer holding an outdated copy still moves the version forward, never back.
        stale_wallet.auto_degrade_tts = False
        await stale.commit()
        assert stale_wallet.version == 2

        # A flush with no column change does not bump it.
        await stale.flush()
        await stale.commit()
        assert stale_wallet.version == 2


def test_promo_code_model_stripe_discount_fields() -> None:
    from app.models.wallet import PromoCode

    stripe_promo = PromoCode(
        code="STRIPE_MODEL_1",
        promo_type="STRIPE_DISCOUNT",
        credit_amount=Decimal("0.00"),
        discount_type="AMOUNT_USD",
        discount_value=Decimal("5.00"),
        applies_to="SUBSCRIPTION",
        min_amount_usd=Decimal("15.00"),
        duration="repeating",
        duration_in_months=3,
        stripe_coupon_id="cpn_m1",
        stripe_promotion_code_id="promo_m1",
        max_redemptions=10,
    )
    assert stripe_promo.promo_type == "STRIPE_DISCOUNT"
    assert stripe_promo.discount_value == Decimal("5.00")
    assert stripe_promo.duration_in_months == 3


@pytest.mark.parametrize(
    ("overrides", "label"),
    [
        ({"discount_type": "PERCENT", "discount_value": Decimal("150.00")}, "percent over 100"),
        ({"duration": "repeating", "duration_in_months": None}, "repeating without months"),
        ({"duration": "once", "duration_in_months": 3}, "once with months"),
        (
            {"applies_to": "TOPUP", "duration": "repeating", "duration_in_months": 3},
            "repeating top-up",
        ),
        ({"applies_to": None}, "missing applies_to"),
        ({"discount_type": None}, "missing discount_type"),
        ({"duration": None}, "missing duration"),
    ],
)
async def test_promo_code_check_rejects_inconsistent_stripe_terms(
    db_session: AsyncSession, overrides: dict[str, object], label: str
) -> None:
    from app.models.wallet import PromoCode

    fields: dict[str, object] = {
        "code": f"BAD_{abs(hash(label)) % 10_000}",
        "promo_type": "STRIPE_DISCOUNT",
        "discount_type": "AMOUNT_USD",
        "discount_value": Decimal("5.00"),
        "applies_to": "SUBSCRIPTION",
        "duration": "once",
        "duration_in_months": None,
        "max_redemptions": 10,
    }
    fields.update(overrides)
    db_session.add(PromoCode(**fields))
    with pytest.raises(IntegrityError):
        await db_session.flush()


@pytest.mark.parametrize(
    "overrides",
    [
        {"discount_type": "PERCENT", "discount_value": Decimal("100.00")},
        {"duration": "repeating", "duration_in_months": 12},
        {"duration": "repeating", "duration_in_months": 1},
        {"applies_to": "BOTH", "duration": "once"},
        {"applies_to": "TOPUP", "discount_type": "AMOUNT_USD", "discount_value": Decimal("9999")},
    ],
)
async def test_promo_code_check_accepts_valid_stripe_term_boundaries(
    db_session: AsyncSession, overrides: dict[str, object]
) -> None:
    from app.models.wallet import PromoCode

    fields: dict[str, object] = {
        "code": f"OK_{abs(hash(repr(sorted(overrides.items())))) % 100_000}",
        "promo_type": "STRIPE_DISCOUNT",
        "discount_type": "AMOUNT_USD",
        "discount_value": Decimal("5.00"),
        "applies_to": "SUBSCRIPTION",
        "duration": "once",
        "duration_in_months": None,
        "max_redemptions": 10,
    }
    fields.update(overrides)
    db_session.add(PromoCode(**fields))
    await db_session.flush()
