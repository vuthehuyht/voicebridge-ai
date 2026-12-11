"""Unit tests for AdminPromoService (ADM-05 / FR-608)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import (
    PromoCodeAlreadyExistsException,
    PromoCodeNotFoundException,
    PromoMaxRedemptionsBelowUsedException,
)
from app.models.admin import AdminAuditLog
from app.models.user import User
from app.repositories.admin_promo_repository import AdminPromoRepository
from app.repositories.admin_repository import AdminRepository
from app.schemas.requests.admin_promos import AdminCreatePromoRequest, AdminUpdatePromoRequest
from app.services.admin_audit_service import AdminAuditService
from app.services.admin_promo_service import AdminPromoService


async def test_admin_promo_service_crud_and_guards(db_session: AsyncSession) -> None:
    admin = User(id="adm-promo-1", email="adm-promo@example.com", role="ADMIN", status="ACTIVE")
    db_session.add(admin)
    await db_session.commit()

    service = AdminPromoService(
        promo_repo=AdminPromoRepository(session=db_session),
        audit_service=AdminAuditService(admin_repo=AdminRepository(session=db_session)),
    )

    created = await service.create_promo(
        admin=admin,
        payload=AdminCreatePromoRequest(
            code="summer_50",
            creditAmount=Decimal("50.00"),
            maxRedemptions=20,
            expiresAt=datetime.now(UTC) + timedelta(days=30),
            isActive=True,
            reason="Summer campaign",
        ),
        ip_address="127.0.0.1",
    )
    assert created.code == "SUMMER_50"
    assert created.credit_amount == 50.0

    with pytest.raises(PromoCodeAlreadyExistsException):
        await service.create_promo(
            admin=admin,
            payload=AdminCreatePromoRequest(
                code="SUMMER_50",
                creditAmount=Decimal("10.00"),
                maxRedemptions=5,
                reason="Duplicate code",
            ),
            ip_address="127.0.0.1",
        )

    # Simulate 5 redemptions already used
    promo_row = await AdminPromoRepository(session=db_session).get_by_id(created.id)
    assert promo_row is not None
    promo_row.redemptions_count = 5
    await db_session.commit()

    with pytest.raises(PromoMaxRedemptionsBelowUsedException):
        await service.update_promo(
            admin=admin,
            promo_id=created.id,
            payload=AdminUpdatePromoRequest(maxRedemptions=3, reason="Below used"),
            ip_address="127.0.0.1",
        )

    with pytest.raises(PromoCodeNotFoundException):
        await service.update_promo(
            admin=admin,
            promo_id="00000000-0000-0000-0000-000000000000",
            payload=AdminUpdatePromoRequest(isActive=False, reason="Missing"),
            ip_address="127.0.0.1",
        )

    updated = await service.update_promo(
        admin=admin,
        promo_id=created.id,
        payload=AdminUpdatePromoRequest(
            isActive=False,
            clearExpiresAt=True,
            reason="Pause campaign",
        ),
        ip_address="127.0.0.1",
    )
    assert updated.is_active is False
    assert updated.expires_at is None

    audits = (await db_session.execute(select(AdminAuditLog))).scalars().all()
    assert {a.action for a in audits} == {"PROMO_CREATE", "PROMO_UPDATE"}
