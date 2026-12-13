"""Business logic for System Admin Promo Codes CRUD & Analytics (ADM-05 / FR-608)."""

from __future__ import annotations

import logging
import math
import uuid
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy.exc import IntegrityError

from app.core.exceptions import (
    AppException,
    PromoCodeAlreadyExistsException,
    PromoCodeNotFoundException,
    PromoCodeStripeSyncException,
    PromoCodeTypeMismatchException,
    PromoMaxRedemptionsBelowUsedException,
)
from app.integrations.stripe import BaseStripeClient, get_stripe_client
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
from app.utils.credits import HUNDRED, TWO_DP, ZERO_CREDITS, usd_to_cents
from app.utils.time import ensure_utc

logger = logging.getLogger(__name__)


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
        promo_type=promo.promo_type,
        credit_amount=float(credit_amt),
        discount_type=promo.discount_type,
        discount_value=float(promo.discount_value) if promo.discount_value is not None else None,
        applies_to=promo.applies_to,
        min_amount_usd=float(promo.min_amount_usd) if promo.min_amount_usd is not None else None,
        duration=promo.duration,
        duration_in_months=promo.duration_in_months,
        stripe_coupon_id=promo.stripe_coupon_id,
        stripe_promotion_code_id=promo.stripe_promotion_code_id,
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
        "promoType": promo.promo_type,
        "creditAmount": str(Decimal(promo.credit_amount).quantize(TWO_DP, rounding=ROUND_HALF_UP)),
        "discountType": promo.discount_type,
        "discountValue": str(promo.discount_value) if promo.discount_value is not None else None,
        "appliesTo": promo.applies_to,
        "minAmountUsd": str(promo.min_amount_usd) if promo.min_amount_usd is not None else None,
        "duration": promo.duration,
        "durationInMonths": promo.duration_in_months,
        "stripeCouponId": promo.stripe_coupon_id,
        "stripePromotionCodeId": promo.stripe_promotion_code_id,
        "maxRedemptions": promo.max_redemptions,
        "expiresAt": promo.expires_at.isoformat() if promo.expires_at else None,
        "isActive": promo.is_active,
    }


class AdminPromoService:
    """Manage promotional credit and Stripe discount codes with analytics."""

    def __init__(
        self,
        *,
        promo_repo: AdminPromoRepository,
        audit_service: AdminAuditService,
        stripe_client: BaseStripeClient | None = None,
    ) -> None:
        self._promo_repo = promo_repo
        self._audit = audit_service
        self._stripe = stripe_client or get_stripe_client()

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

    async def _provision_stripe_promo(
        self,
        *,
        code: str,
        payload: AdminCreatePromoRequest,
        expires_at: datetime | None,
    ) -> tuple[str, str]:
        """Create a bounded Stripe Coupon and PromotionCode, wrapping upstream failures."""
        sync_key = uuid.uuid4().hex[:12]
        percent_off = (
            payload.discount_value.quantize(TWO_DP, rounding=ROUND_HALF_UP)
            if payload.discount_type == "PERCENT" and payload.discount_value is not None
            else None
        )
        amount_off_cents = (
            usd_to_cents(payload.discount_value)
            if payload.discount_type == "AMOUNT_USD" and payload.discount_value is not None
            else None
        )
        try:
            coupon = await self._stripe.create_coupon(
                percent_off=percent_off,
                amount_off_cents=amount_off_cents,
                duration=payload.duration,
                duration_in_months=payload.duration_in_months,
                name=f"VB {code}",
                idempotency_key=f"adm_cpn_{code}_{sync_key}",
            )
            promo_code = await self._stripe.create_promotion_code(
                coupon_id=coupon.id,
                code=code,
                max_redemptions=payload.max_redemptions,
                expires_at=expires_at,
                active=payload.is_active,
                idempotency_key=f"adm_pcode_{code}_{sync_key}",
            )
        except AppException as exc:
            # Stripe keeps active codes unique; a clash means another admin just created it.
            if "already exists" in exc.message.lower():
                raise PromoCodeAlreadyExistsException(
                    f"Promo code '{code}' already exists."
                ) from exc
            raise PromoCodeStripeSyncException(
                f"Failed to create Stripe promotion code '{code}': {exc.message}"
            ) from exc
        return coupon.id, promo_code.id

    async def _set_stripe_promo_active_best_effort(
        self, promotion_code_id: str, *, active: bool
    ) -> None:
        """Compensate Stripe after a DB failure; never masks the original error."""
        try:
            await self._stripe.set_promotion_code_active(promotion_code_id, active=active)
        except Exception as cleanup_exc:  # noqa: BLE001
            logger.warning(
                "Failed to set Stripe promotion code %s active=%s during rollback: %s",
                promotion_code_id,
                active,
                cleanup_exc,
            )

    async def create_promo(
        self,
        *,
        admin: User,
        payload: AdminCreatePromoRequest,
        ip_address: str | None,
    ) -> AdminPromoItem:
        """Create a new promo code (CREDIT_GRANT or STRIPE_DISCOUNT) with audit trail."""
        normalized_code = payload.code.strip().upper()
        existing = await self._promo_repo.get_by_code(normalized_code)
        if existing is not None:
            raise PromoCodeAlreadyExistsException(f"Promo code '{normalized_code}' already exists.")

        expires_at = ensure_utc(payload.expires_at) if payload.expires_at is not None else None
        stripe_coupon_id: str | None = None
        stripe_promotion_code_id: str | None = None
        if payload.promo_type == "STRIPE_DISCOUNT":
            stripe_coupon_id, stripe_promotion_code_id = await self._provision_stripe_promo(
                code=normalized_code, payload=payload, expires_at=expires_at
            )

        credit_amount = (
            payload.credit_amount.quantize(TWO_DP, rounding=ROUND_HALF_UP)
            if payload.promo_type == "CREDIT_GRANT" and payload.credit_amount is not None
            else ZERO_CREDITS
        )
        promo = PromoCode(
            code=normalized_code,
            promo_type=payload.promo_type,
            credit_amount=credit_amount,
            discount_type=(
                payload.discount_type if payload.promo_type == "STRIPE_DISCOUNT" else None
            ),
            discount_value=(
                payload.discount_value.quantize(TWO_DP, rounding=ROUND_HALF_UP)
                if payload.promo_type == "STRIPE_DISCOUNT" and payload.discount_value is not None
                else None
            ),
            applies_to=payload.applies_to if payload.promo_type == "STRIPE_DISCOUNT" else None,
            min_amount_usd=(
                payload.min_amount_usd.quantize(TWO_DP, rounding=ROUND_HALF_UP)
                if payload.promo_type == "STRIPE_DISCOUNT" and payload.min_amount_usd is not None
                else None
            ),
            duration=payload.duration if payload.promo_type == "STRIPE_DISCOUNT" else None,
            duration_in_months=(
                payload.duration_in_months if payload.promo_type == "STRIPE_DISCOUNT" else None
            ),
            stripe_coupon_id=stripe_coupon_id,
            stripe_promotion_code_id=stripe_promotion_code_id,
            max_redemptions=payload.max_redemptions,
            redemptions_count=0,
            expires_at=expires_at,
            is_active=payload.is_active,
        )
        try:
            await self._promo_repo.create_promo(promo)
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
        except BaseException as exc:
            # Any DB failure (not only a duplicate) leaves the Stripe code orphaned and active,
            # which would also block re-creating the same code later.
            await self._promo_repo.session.rollback()
            if stripe_promotion_code_id:
                await self._set_stripe_promo_active_best_effort(
                    stripe_promotion_code_id, active=False
                )
            if isinstance(exc, IntegrityError):
                raise PromoCodeAlreadyExistsException(
                    f"Promo code '{normalized_code}' already exists."
                ) from exc
            raise
        await self._promo_repo.session.refresh(promo)
        return _map_promo(promo, None)

    @staticmethod
    def _guard_stripe_promo_update(
        promo: PromoCode, payload: AdminUpdatePromoRequest
    ) -> None:
        if promo.promo_type != "STRIPE_DISCOUNT":
            return
        if payload.credit_amount is not None:
            raise PromoCodeTypeMismatchException(
                "creditAmount cannot be set on STRIPE_DISCOUNT promo codes"
            )
        immutable_changed = (
            (
                payload.max_redemptions is not None
                and payload.max_redemptions != promo.max_redemptions
            )
            or payload.expires_at is not None
            or payload.clear_expires_at
        )
        if immutable_changed:
            raise PromoCodeTypeMismatchException(
                "Stripe does not allow editing maxRedemptions or expiresAt after creation; "
                "toggle isActive or create a new promo code instead"
            )

    async def _apply_active_flag(self, promo: PromoCode, is_active: bool) -> bool | None:
        """Set is_active (syncing Stripe first) and return the Stripe state to restore on failure.

        Returns None when Stripe was not changed, so a failed commit needs no compensation.
        """
        restore: bool | None = None
        if promo.promo_type == "STRIPE_DISCOUNT" and promo.stripe_promotion_code_id:
            try:
                await self._stripe.set_promotion_code_active(
                    promo.stripe_promotion_code_id, active=is_active
                )
            except AppException as exc:
                raise PromoCodeStripeSyncException(
                    f"Failed to update Stripe promotion code status: {exc.message}"
                ) from exc
            if is_active != promo.is_active:
                restore = promo.is_active
        promo.is_active = is_active
        return restore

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

        self._guard_stripe_promo_update(promo, payload)
        before_state = _promo_snapshot(promo)
        if payload.credit_amount is not None:
            promo.credit_amount = payload.credit_amount.quantize(TWO_DP, rounding=ROUND_HALF_UP)
        if payload.max_redemptions is not None:
            promo.max_redemptions = payload.max_redemptions
        if payload.clear_expires_at:
            promo.expires_at = None
        elif payload.expires_at is not None:
            promo.expires_at = ensure_utc(payload.expires_at)
        # Read before a rollback expires the row; touching it afterwards would lazy-load.
        stripe_promotion_code_id = promo.stripe_promotion_code_id
        stripe_restore_active: bool | None = None
        if payload.is_active is not None:
            stripe_restore_active = await self._apply_active_flag(promo, payload.is_active)

        try:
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
        except BaseException:
            await self._promo_repo.session.rollback()
            if stripe_restore_active is not None and stripe_promotion_code_id:
                await self._set_stripe_promo_active_best_effort(
                    stripe_promotion_code_id, active=stripe_restore_active
                )
            raise
        await self._promo_repo.session.refresh(promo)

        stats_map = await self._promo_repo.get_campaign_stats_by_codes(
            [promo.code], now=datetime.now(UTC)
        )
        return _map_promo(promo, stats_map.get(promo.code))
