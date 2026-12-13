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


async def test_admin_promo_service_stripe_discount_sync_and_guards(
    db_session: AsyncSession,
) -> None:
    from app.core.exceptions import PromoCodeTypeMismatchException
    from app.integrations.stripe import MockStripeClient

    admin = User(
        id="adm-stripe-p1", email="adm-stripe-p1@example.com", role="ADMIN", status="ACTIVE"
    )
    db_session.add(admin)
    await db_session.commit()

    stripe = MockStripeClient()
    svc = AdminPromoService(
        promo_repo=AdminPromoRepository(session=db_session),
        audit_service=AdminAuditService(admin_repo=AdminRepository(session=db_session)),
        stripe_client=stripe,
    )

    created = await svc.create_promo(
        admin=admin,
        payload=AdminCreatePromoRequest(
            code="STRIPE20",
            promoType="STRIPE_DISCOUNT",
            discountType="PERCENT",
            discountValue=Decimal("20"),
            appliesTo="SUBSCRIPTION",
            minAmountUsd=Decimal("10.00"),
            duration="repeating",
            durationInMonths=3,
            maxRedemptions=50,
            isActive=True,
            reason="Launch Stripe campaign",
        ),
        ip_address="127.0.0.1",
    )
    assert created.promo_type == "STRIPE_DISCOUNT"
    assert created.discount_type == "PERCENT"
    assert created.discount_value == 20.0
    assert created.applies_to == "SUBSCRIPTION"
    assert created.stripe_coupon_id is not None
    assert created.stripe_promotion_code_id is not None
    assert len(stripe.promotion_codes) == 1

    # Toggling active syncs to Stripe PromotionCode
    toggled = await svc.update_promo(
        admin=admin,
        promo_id=created.id,
        payload=AdminUpdatePromoRequest(isActive=False, reason="Pause Stripe promo"),
        ip_address="127.0.0.1",
    )
    assert toggled.is_active is False
    stored_pcode = next(iter(stripe.promotion_codes.values()))
    assert stored_pcode.active is False

    # Reject mutating creditAmount on STRIPE_DISCOUNT
    with pytest.raises(PromoCodeTypeMismatchException):
        await svc.update_promo(
            admin=admin,
            promo_id=created.id,
            payload=AdminUpdatePromoRequest(
                creditAmount=Decimal("10"), reason="Invalid credit edit"
            ),
            ip_address=None,
        )


def _stripe_promo_payload(code: str) -> AdminCreatePromoRequest:
    return AdminCreatePromoRequest(
        code=code,
        promoType="STRIPE_DISCOUNT",
        discountType="PERCENT",
        discountValue=Decimal("20"),
        appliesTo="TOPUP",
        duration="once",
        maxRedemptions=10,
        isActive=True,
        reason="Compensation test campaign",
    )


async def _admin_and_service(
    db_session: AsyncSession, admin_id: str, stripe: object
) -> tuple[User, AdminPromoService]:
    admin = User(id=admin_id, email=f"{admin_id}@example.com", role="ADMIN", status="ACTIVE")
    db_session.add(admin)
    await db_session.commit()
    svc = AdminPromoService(
        promo_repo=AdminPromoRepository(session=db_session),
        audit_service=AdminAuditService(admin_repo=AdminRepository(session=db_session)),
        stripe_client=stripe,  # type: ignore[arg-type]
    )
    return admin, svc


async def test_create_stripe_promo_deactivates_stripe_code_when_db_write_fails(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    from unittest.mock import AsyncMock

    from app.integrations.stripe import MockStripeClient
    from app.models.wallet import PromoCode

    stripe = MockStripeClient()
    admin, svc = await _admin_and_service(db_session, "adm-orphan-1", stripe)
    monkeypatch.setattr(svc._audit, "record", AsyncMock(side_effect=RuntimeError("db down")))

    with pytest.raises(RuntimeError, match="db down"):
        await svc.create_promo(
            admin=admin, payload=_stripe_promo_payload("ORPHAN1"), ip_address=None
        )

    # The Stripe code was created but must not stay usable without a DB row.
    assert [p.active for p in stripe.promotion_codes.values()] == [False]
    stored = (
        await db_session.execute(select(PromoCode).where(PromoCode.code == "ORPHAN1"))
    ).scalar_one_or_none()
    assert stored is None


async def test_create_stripe_promo_maps_stripe_duplicate_code_to_conflict(
    db_session: AsyncSession,
) -> None:
    from app.core.exceptions import BadRequestException, PromoCodeAlreadyExistsException
    from app.integrations.stripe import MockStripeClient

    class DuplicateCodeStripe(MockStripeClient):
        async def create_promotion_code(self, **kwargs: object) -> object:  # type: ignore[override]
            raise BadRequestException("A promotion code with code 'DUP1' already exists.")

    admin, svc = await _admin_and_service(db_session, "adm-dup-1", DuplicateCodeStripe())

    with pytest.raises(PromoCodeAlreadyExistsException):
        await svc.create_promo(admin=admin, payload=_stripe_promo_payload("DUP1"), ip_address=None)


async def test_update_stripe_promo_restores_stripe_state_when_commit_fails(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    from unittest.mock import AsyncMock

    from app.integrations.stripe import MockStripeClient

    stripe = MockStripeClient()
    admin, svc = await _admin_and_service(db_session, "adm-restore-1", stripe)
    created = await svc.create_promo(
        admin=admin, payload=_stripe_promo_payload("RESTORE1"), ip_address=None
    )
    monkeypatch.setattr(svc._audit, "record", AsyncMock(side_effect=RuntimeError("db down")))

    with pytest.raises(RuntimeError, match="db down"):
        await svc.update_promo(
            admin=admin,
            promo_id=created.id,
            payload=AdminUpdatePromoRequest(isActive=False, reason="Pause for restore test"),
            ip_address=None,
        )
    # Stripe was paused first; the failed commit must switch it back on.
    assert [p.active for p in stripe.promotion_codes.values()] == [True]

    # The rollback expired the session's objects; a new request would load them afresh.
    await db_session.refresh(admin)
    # Re-sending the current value changes nothing in Stripe, so a failure restores nothing.
    with pytest.raises(RuntimeError, match="db down"):
        await svc.update_promo(
            admin=admin,
            promo_id=created.id,
            payload=AdminUpdatePromoRequest(isActive=True, reason="Same value restore test"),
            ip_address=None,
        )
    assert [p.active for p in stripe.promotion_codes.values()] == [True]
