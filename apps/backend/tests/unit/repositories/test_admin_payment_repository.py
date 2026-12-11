"""Unit tests for AdminPaymentRepository (ADM-04 / FR-607)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User, UserProfile
from app.models.wallet import PaymentTransaction
from app.repositories.admin_payment_repository import AdminPaymentRepository


async def test_admin_payment_repository_filters_and_locking(db_session: AsyncSession) -> None:
    now = datetime.now(UTC)
    u1 = User(id="host-pay-1", email="alpha@example.com", role="HOST", status="ACTIVE")
    u2 = User(id="host-pay-2", email="beta@example.com", role="HOST", status="ACTIVE")
    db_session.add_all([u1, u2])
    await db_session.flush()

    db_session.add(
        UserProfile(
            user_id=u1.id,
            full_name="Alpha Corp",
            company_name="Alpha Co",
            tax_code="0101234567",
            company_address="Hanoi",
        )
    )
    tx1 = PaymentTransaction(
        host_id=u1.id,
        transaction_id="TR100001",
        type="TOPUP",
        provider="VIETQR",
        amount=Decimal("1000.00"),
        credits_granted=Decimal("1000.00"),
        bonus_credits=Decimal("0.00"),
        bucket="TOPUP",
        status="PENDING",
        metadata_json={"amountUsd": "10.00"},
        created_at=now - timedelta(hours=2),
    )
    tx2 = PaymentTransaction(
        host_id=u2.id,
        transaction_id="sub_chk_200",
        type="SUBSCRIPTION",
        provider="STRIPE",
        amount=Decimal("1800.00"),
        credits_granted=Decimal("1800.00"),
        bonus_credits=Decimal("0.00"),
        bucket="PLAN",
        status="SUCCEEDED",
        metadata_json={"amountUsd": "19.00", "stripePaymentIntentId": "pi_200"},
        created_at=now - timedelta(hours=1),
    )
    db_session.add_all([tx1, tx2])
    await db_session.commit()

    repo = AdminPaymentRepository(session=db_session)

    rows, total = await repo.list_transactions(provider="vietqr", q="alpha")
    assert total == 1
    assert rows[0][0].transaction_id == "TR100001"
    assert rows[0][2] is not None
    assert rows[0][2].tax_code == "0101234567"

    export_rows = await repo.list_transactions_for_export(status="SUCCEEDED")
    assert len(export_rows) == 1
    assert export_rows[0][0].transaction_id == "sub_chk_200"

    locked_by_uuid = await repo.get_transaction_for_update(str(tx1.id))
    assert locked_by_uuid is not None
    assert locked_by_uuid.id == tx1.id

    locked_by_code = await repo.get_transaction_for_update("sub_chk_200")
    assert locked_by_code is not None
    assert locked_by_code.id == tx2.id
