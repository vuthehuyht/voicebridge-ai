"""Unit tests for Admin Portal ORM models: PricingConfig and AdminAuditLog."""

from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.admin import AdminAuditLog, PricingConfig
from app.models.user import User


async def test_pricing_config_single_active_constraint(db_session: AsyncSession) -> None:
    first = PricingConfig(
        version=1,
        is_active=True,
        reason="Initial default pricing",
    )
    db_session.add(first)
    await db_session.commit()
    assert first.base_credits_per_min == Decimal("5.0000")
    assert first.extra_lang_credits_per_min == Decimal("2.0000")
    assert first.stt_credits_per_min == Decimal("5.5000")
    assert first.usd_to_vnd_rate == 25500

    second = PricingConfig(
        version=2,
        is_active=True,
        reason="Conflicting active pricing",
    )
    db_session.add(second)
    with pytest.raises(IntegrityError):
        await db_session.commit()
    await db_session.rollback()

    inactive = PricingConfig(
        version=2,
        is_active=False,
        reason="Historical inactive pricing",
    )
    db_session.add(inactive)
    await db_session.commit()
    assert inactive.is_active is False


async def test_admin_audit_log_is_append_only(db_session: AsyncSession) -> None:
    admin = User(id="adm-model-1", email="adm-model@example.com", role="ADMIN", status="ACTIVE")
    db_session.add(admin)
    await db_session.flush()

    log = AdminAuditLog(
        admin_id=admin.id,
        action="UPDATE_PRICING",
        target_type="PRICING_CONFIG",
        target_id="v1",
        before_json={"usdToVndRate": 25500},
        after_json={"usdToVndRate": 26000},
        reason="Quarterly FX update",
        ip_address="127.0.0.1",
    )
    db_session.add(log)
    await db_session.commit()

    log.reason = "Tampered reason"
    with pytest.raises(RuntimeError, match="append-only"):
        await db_session.flush()
    await db_session.rollback()

    await db_session.delete(log)
    with pytest.raises(RuntimeError, match="append-only"):
        await db_session.flush()
    await db_session.rollback()
