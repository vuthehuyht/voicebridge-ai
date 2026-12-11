"""Business logic for System Admin Promo Codes CRUD & Analytics (ADM-05 / FR-608)."""

from __future__ import annotations

import math
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy.exc import IntegrityError

from app.core.exceptions import (
    PromoCodeAlreadyExistsException,
    PromoCodeNotFoundException,
    PromoMaxRedemptionsBelowUsedException,
)
from app.models.user import User
from app.models.wallet import PromoCode
from app.repositories.admin_promo_repository import AdminPromoRepository
from app.schemas.requests.admin_promos import AdminCreatePromoRequest, AdminUpdatePromoRequest
from app.schemas.responses.admin_promos import (
    AdminPromoCampaignStats,
    AdminPromoItem,
    AdminPromoListResponse,
)
from app.services.admin_audit_service import AdminAuditService
from app.utils.credits import HUNDRED, TWO_DP, ZERO_CREDITS
from app.utils.time import ensure_utc


def _build_promo_stats(raw: dict[str, Decimal] | None) -> AdminPromoCampaignStats:
    if not raw:
        return AdminPromoCampaignStats(
            total_credits_granted=0.0,
            consumed_credits=0.0,
            active_remaining_credits=0.0,
            expired_credits=0.0,
            utilization_rate_pct=0.0,
        )
    granted = raw["total_granted"]
    consumed = raw["consumed"]
    utilization = (
        float(((consumed * HUNDRED) / granted).quantize(TWO_DP, rounding=ROUND_HALF_UP))
        if granted > ZERO_CREDITS
        else 0.0
    )
    return AdminPromoCampaignStats(
        total_credits_granted=float(granted),
        consumed_credits=float(consumed),
        active_remaining_credits=float(raw["active_remaining"]),
        expired_credits=float(raw["expired"]),
        utilization_rate_pct=utilization,
    )


def _map_promo(promo: PromoCode, raw_stats: dict[str, Decimal] | None) -> AdminPromoItem:
    credit_amt = Decimal(promo.credit_amount).quantize(TWO_DP, rounding=ROUND_HALF_UP)
    return AdminPromoItem(
        id=str(promo.id),
        code=promo.code,
        credit_amount=float(credit_amt),
        max_redemptions=promo.max_redemptions,
        redemptions_count=promo.redemptions_count,
        expires_at=promo.expires_at,
        is_active=promo.is_active,
        created_at=promo.created_at,
        stats=_build_promo_stats(raw_stats),
    )


def _promo_snapshot(promo: PromoCode) -> dict[str, Any]:
    return {
        "code": promo.code,
        "creditAmount": str(Decimal(promo.credit_amount).quantize(TWO_DP, rounding=ROUND_HALF_UP)),
        "maxRedemptions": promo.max_redemptions,
        "expiresAt": promo.expires_at.isoformat() if promo.expires_at else None,
        "isActive": promo.is_active,
    }


class AdminPromoService:
    """Manage promotional credit codes and aggregate redemption/utilization analytics."""

    def __init__(
        self,
        *,
        promo_repo: AdminPromoRepository,
        audit_service: AdminAuditService,
    ) -> None:
        self._promo_repo = promo_repo
        self._audit = audit_service

    async def list_promos(
        self,
        *,
        q: str | None = None,
        is_active: bool | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> AdminPromoListResponse:
        """Return paginated promo codes with live grant consumption & expiry metrics."""
        promos, total = await self._promo_repo.list_promos(
            q=q, is_active=is_active, page=page, page_size=page_size
        )
        stats_map = await self._promo_repo.get_campaign_stats_by_codes(
            [p.code for p in promos], now=datetime.now(UTC)
        )
        total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 1
        return AdminPromoListResponse(
            items=[_map_promo(p, stats_map.get(p.code)) for p in promos],
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        )

    async def create_promo(
        self,
        *,
        admin: User,
        payload: AdminCreatePromoRequest,
        ip_address: str | None,
    ) -> AdminPromoItem:
        """Create a new promo code with normalized uppercase code and audit trail."""
        normalized_code = payload.code.strip().upper()
        existing = await self._promo_repo.get_by_code(normalized_code)
        if existing is not None:
            raise PromoCodeAlreadyExistsException(f"Promo code '{normalized_code}' already exists.")

        promo = PromoCode(
            code=normalized_code,
            credit_amount=payload.credit_amount.quantize(TWO_DP, rounding=ROUND_HALF_UP),
            max_redemptions=payload.max_redemptions,
            redemptions_count=0,
            expires_at=ensure_utc(payload.expires_at) if payload.expires_at is not None else None,
            is_active=payload.is_active,
        )
        try:
            await self._promo_repo.create_promo(promo)
        except IntegrityError as exc:
            await self._promo_repo.session.rollback()
            raise PromoCodeAlreadyExistsException(
                f"Promo code '{normalized_code}' already exists."
            ) from exc

        await self._audit.record(
            admin_id=admin.id,
            action="PROMO_CREATE",
            target_type="PROMO_CODE",
            target_id=promo.code,
            reason=payload.reason,
            before_state=None,
            after_state=_promo_snapshot(promo),
            ip_address=ip_address,
        )
        await self._promo_repo.session.commit()
        await self._promo_repo.session.refresh(promo)
        return _map_promo(promo, None)

    async def update_promo(
        self,
        *,
        admin: User,
        promo_id: str,
        payload: AdminUpdatePromoRequest,
        ip_address: str | None,
    ) -> AdminPromoItem:
        """Update a promo code's amount, limit, expiry, or active flag under row lock."""
        promo = await self._promo_repo.get_by_id(promo_id, for_update=True)
        if promo is None:
            raise PromoCodeNotFoundException()

        if (
            payload.max_redemptions is not None
            and payload.max_redemptions < promo.redemptions_count
        ):
            raise PromoMaxRedemptionsBelowUsedException(
                f"maxRedemptions ({payload.max_redemptions}) cannot be less than "
                f"redemptionsCount ({promo.redemptions_count})."
            )

        before_state = _promo_snapshot(promo)
        if payload.credit_amount is not None:
            promo.credit_amount = payload.credit_amount.quantize(TWO_DP, rounding=ROUND_HALF_UP)
        if payload.max_redemptions is not None:
            promo.max_redemptions = payload.max_redemptions
        if payload.clear_expires_at:
            promo.expires_at = None
        elif payload.expires_at is not None:
            promo.expires_at = ensure_utc(payload.expires_at)
        if payload.is_active is not None:
            promo.is_active = payload.is_active

        await self._audit.record(
            admin_id=admin.id,
            action="PROMO_UPDATE",
            target_type="PROMO_CODE",
            target_id=promo.code,
            reason=payload.reason,
            before_state=before_state,
            after_state=_promo_snapshot(promo),
            ip_address=ip_address,
        )
        await self._promo_repo.session.commit()
        await self._promo_repo.session.refresh(promo)

        stats_map = await self._promo_repo.get_campaign_stats_by_codes(
            [promo.code], now=datetime.now(UTC)
        )
        return _map_promo(promo, stats_map.get(promo.code))
