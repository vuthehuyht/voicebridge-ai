"""Repository queries for System Admin Promo Codes & Campaign Stats (ADM-05 / FR-608)."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import func, literal, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import noload

from app.models.wallet import PromoCode, PromoRedemption, WalletPromoGrant
from app.utils.credits import TWO_DP, ZERO_CREDITS
from app.utils.time import ensure_utc


def _escape_like(term: str) -> str:
    """Escape SQL LIKE wildcard characters (\\, %, _) for literal substring matching."""
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _extract_grant_code(
    source_reference: str | None,
    host_id: str,
    valid_codes: set[str],
) -> str | None:
    """Extract exact promo code from `promo_{CODE}_{hostId}` without prefix collisions."""
    if not source_reference:
        return None
    prefix = "promo_"
    suffix = f"_{host_id}"
    if not (source_reference.startswith(prefix) and source_reference.endswith(suffix)):
        return None
    if len(source_reference) <= len(prefix) + len(suffix):
        return None
    candidate = source_reference[len(prefix) : -len(suffix)]
    return candidate if candidate in valid_codes else None


class AdminPromoRepository:
    """Data-access layer for promo_codes and campaign effectiveness aggregation."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def list_promos(
        self,
        *,
        q: str | None = None,
        is_active: bool | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[PromoCode], int]:
        """Return paginated promo codes filtered by escaped substring and active status."""
        filters: list[Any] = []
        if q and q.strip():
            escaped = _escape_like(q.strip())
            filters.append(PromoCode.code.ilike(f"%{escaped}%", escape="\\"))
        if is_active is not None:
            filters.append(PromoCode.is_active == is_active)

        count_stmt = select(func.count(PromoCode.id))
        if filters:
            count_stmt = count_stmt.where(*filters)
        total = int((await self.session.execute(count_stmt)).scalar_one() or 0)

        rows_stmt = select(PromoCode).options(noload(PromoCode.redemptions))
        if filters:
            rows_stmt = rows_stmt.where(*filters)
        rows_stmt = (
            rows_stmt.order_by(PromoCode.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        items = list((await self.session.execute(rows_stmt)).scalars().all())
        return items, total

    async def get_by_id(self, promo_id: str, *, for_update: bool = False) -> PromoCode | None:
        """Fetch a promo code by UUID string, optionally locking the row FOR UPDATE."""
        try:
            parsed_uuid = uuid.UUID(promo_id.strip())
        except ValueError:
            return None
        stmt = (
            select(PromoCode)
            .options(noload(PromoCode.redemptions))
            .where(PromoCode.id == parsed_uuid)
        )
        if for_update:
            stmt = stmt.with_for_update().execution_options(populate_existing=True)
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_by_code(self, code: str) -> PromoCode | None:
        """Fetch a promo code by exact normalized uppercase code."""
        cleaned = code.strip().upper()
        stmt = (
            select(PromoCode)
            .options(noload(PromoCode.redemptions))
            .where(PromoCode.code == cleaned)
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def create_promo(self, promo: PromoCode) -> PromoCode:
        """Persist a new PromoCode row and flush to obtain generated PK."""
        self.session.add(promo)
        await self.session.flush()
        return promo

    async def get_campaign_stats_by_codes(
        self,
        codes: list[str],
        now: datetime,
    ) -> dict[str, dict[str, Decimal]]:
        """Aggregate granted, consumed, active remaining, and expired credits per promo code."""
        if not codes:
            return {}

        normalized_now = ensure_utc(now)
        unique_codes = list(dict.fromkeys(codes))
        code_set = set(unique_codes)
        stats: dict[str, dict[str, Decimal]] = {
            code: {
                "total_granted": ZERO_CREDITS,
                "consumed": ZERO_CREDITS,
                "active_remaining": ZERO_CREDITS,
                "expired": ZERO_CREDITS,
            }
            for code in unique_codes
        }

        redemption_stmt = (
            select(PromoCode.code, func.coalesce(func.sum(PromoRedemption.credit_amount), 0))
            .join(PromoRedemption, PromoRedemption.promo_code_id == PromoCode.id)
            .where(PromoCode.code.in_(unique_codes))
            .group_by(PromoCode.code)
        )
        redemption_totals: dict[str, Decimal] = {}
        for code_val, total_val in (await self.session.execute(redemption_stmt)).all():
            redemption_totals[str(code_val)] = Decimal(total_val or 0).quantize(
                TWO_DP, rounding=ROUND_HALF_UP
            )

        grant_filters = [
            WalletPromoGrant.source_reference
            == (literal(f"promo_{c}_") + WalletPromoGrant.host_id)
            for c in unique_codes
        ]
        grants_stmt = select(WalletPromoGrant).where(or_(*grant_filters))
        grant_initial_totals: dict[str, Decimal] = dict.fromkeys(unique_codes, ZERO_CREDITS)
        for grant in (await self.session.execute(grants_stmt)).scalars().all():
            matched_code = _extract_grant_code(grant.source_reference, grant.host_id, code_set)
            if matched_code is None:
                continue
            grant_initial_totals[matched_code] += Decimal(grant.initial_credits or 0)
            stats[matched_code]["expired"] += Decimal(grant.expired_credits or 0)
            rem = Decimal(grant.remaining_credits or 0)
            if ensure_utc(grant.expires_at) > normalized_now:
                stats[matched_code]["active_remaining"] += rem
            else:
                stats[matched_code]["expired"] += rem

        for code in unique_codes:
            granted = max(
                grant_initial_totals[code].quantize(TWO_DP, rounding=ROUND_HALF_UP),
                redemption_totals.get(code, ZERO_CREDITS),
            )
            active_rem = stats[code]["active_remaining"].quantize(TWO_DP, rounding=ROUND_HALF_UP)
            expired = stats[code]["expired"].quantize(TWO_DP, rounding=ROUND_HALF_UP)
            consumed = max(ZERO_CREDITS, granted - active_rem - expired)
            stats[code] = {
                "total_granted": granted,
                "consumed": consumed,
                "active_remaining": active_rem,
                "expired": expired,
            }
        return stats
