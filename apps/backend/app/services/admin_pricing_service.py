"""Business logic for System Admin Plans, Credit Packs & Dynamic Pricing (ADM-03 / FR-606)."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

import redis.asyncio as aioredis
from redis.exceptions import RedisError

from app.core.config import BillingConfig, get_settings
from app.core.exceptions import CreditPackNotFoundException, PlanNotFoundException
from app.models.admin import PricingConfig
from app.models.plan import CreditPack, Plan
from app.models.user import User
from app.repositories.admin_repository import AdminRepository
from app.repositories.plan_repository import PlanRepository
from app.schemas.requests.admin_pricing import (
    AdminUpdateCreditPackRequest,
    AdminUpdatePlanRequest,
    AdminUpdatePricingConfigRequest,
)
from app.schemas.responses.admin_pricing import (
    AdminCreditPackItem,
    AdminCreditPackListResponse,
    AdminPlanItem,
    AdminPlanListResponse,
    AdminPricingConfigItem,
    AdminPricingResponse,
)
from app.services.admin_audit_service import AdminAuditService
from app.utils.credits import TWO_DP

logger = logging.getLogger(__name__)

PRICING_ACTIVE_REDIS_KEY = "pricing:active"
FOUR_DP = Decimal("0.0001")
SIX_DP = Decimal("0.000001")


def _decimal_override(
    raw: Any, fallback: Decimal, *, strictly_positive: bool = False
) -> Decimal:
    if raw is None:
        return fallback
    try:
        val = Decimal(str(raw))
    except (InvalidOperation, ValueError, TypeError):
        return fallback
    if not val.is_finite():
        return fallback
    if strictly_positive and val <= Decimal("0"):
        return fallback
    if not strictly_positive and val < Decimal("0"):
        return fallback
    return val


def _apply_pricing_dict(base: BillingConfig, data: dict[str, Any]) -> BillingConfig:
    return base.model_copy(
        update={
            "base_credits_per_min": _decimal_override(
                data.get("baseCreditsPerMin"),
                base.base_credits_per_min,
                strictly_positive=True,
            ),
            "extra_lang_credits_per_min": _decimal_override(
                data.get("extraLangCreditsPerMin"), base.extra_lang_credits_per_min
            ),
            "stt_cogs_usd_per_min": _decimal_override(
                data.get("sttCogsUsdPerMin"), base.stt_cogs_usd_per_min
            ),
            "mt_cogs_usd_per_1k_chars": _decimal_override(
                data.get("mtCogsUsdPer1kChars"), base.mt_cogs_usd_per_1k_chars
            ),
            "tts_cogs_usd_per_1k_chars": _decimal_override(
                data.get("ttsCogsUsdPer1kChars"), base.tts_cogs_usd_per_1k_chars
            ),
            "fanout_cogs_usd_per_100_min": _decimal_override(
                data.get("fanoutCogsUsdPer100Min"), base.fanout_cogs_usd_per_100_min
            ),
        }
    )


async def resolve_active_billing_config(
    redis_client: aioredis.Redis | None,
    admin_repo: AdminRepository | None = None,
) -> BillingConfig:
    """Resolve active room billing rates from Redis cache, falling back to DB then Settings."""
    base = get_settings().billing
    if redis_client is not None:
        try:
            cached = await redis_client.get(PRICING_ACTIVE_REDIS_KEY)
            if cached:
                data = json.loads(cached)
                if isinstance(data, dict):
                    return _apply_pricing_dict(base, data)
        except (RedisError, ValueError, TypeError):
            pass

    if admin_repo is not None:
        active = await admin_repo.get_active_pricing_config()
        if active is not None:
            mapped = AdminPricingService._map_pricing(active)
            payload = mapped.model_dump(by_alias=True, mode="json")
            if redis_client is not None:
                try:
                    await redis_client.set(PRICING_ACTIVE_REDIS_KEY, json.dumps(payload))
                except RedisError:
                    pass
            return _apply_pricing_dict(base, payload)

    return base


class AdminPricingService:
    """Manage plans, entitlements cache invalidation, credit packs, and versioned pricing."""

    def __init__(
        self,
        *,
        plan_repo: PlanRepository,
        admin_repo: AdminRepository,
        audit_service: AdminAuditService,
        redis_client: aioredis.Redis,
    ) -> None:
        self._plan_repo = plan_repo
        self._admin_repo = admin_repo
        self._audit = audit_service
        self._redis = redis_client

    async def list_plans(self) -> AdminPlanListResponse:
        """Return all fixed subscription plans ordered by sort_order."""
        plans = await self._plan_repo.list_all_plans()
        return AdminPlanListResponse(items=[self._map_plan(p) for p in plans])

    async def update_plan(
        self,
        *,
        admin: User,
        code: str,
        payload: AdminUpdatePlanRequest,
        ip_address: str | None,
    ) -> AdminPlanItem:
        """Update a plan's pricing/entitlements, record audit log, and purge Redis caches."""
        plan = await self._plan_repo.get_plan_by_code(code.strip().upper())
        if plan is None:
            raise PlanNotFoundException(f"Plan '{code}' not found.")

        before_state: dict[str, Any] = {
            "name": plan.name,
            "priceUsd": str(plan.price_usd),
            "monthlyCredits": str(plan.monthly_credits),
            "topupBonusPct": plan.topup_bonus_pct,
            "stripePriceId": plan.stripe_price_id,
            "isActive": plan.is_active,
            "entitlements": dict(plan.entitlements),
        }

        plan.name = payload.name.strip()
        plan.price_usd = payload.price_usd.quantize(TWO_DP, rounding=ROUND_HALF_UP)
        plan.monthly_credits = payload.monthly_credits.quantize(TWO_DP, rounding=ROUND_HALF_UP)
        plan.topup_bonus_pct = payload.topup_bonus_pct
        plan.stripe_price_id = payload.stripe_price_id.strip() if payload.stripe_price_id else None
        plan.is_active = payload.is_active
        plan.entitlements = payload.entitlements.model_dump(by_alias=True)

        await self._audit.record(
            admin_id=admin.id,
            action="PLAN_UPDATE",
            target_type="PLAN",
            target_id=plan.code,
            reason=payload.reason,
            before_state=before_state,
            after_state={
                "name": plan.name,
                "priceUsd": str(plan.price_usd),
                "monthlyCredits": str(plan.monthly_credits),
                "topupBonusPct": plan.topup_bonus_pct,
                "stripePriceId": plan.stripe_price_id,
                "isActive": plan.is_active,
                "entitlements": dict(plan.entitlements),
            },
            ip_address=ip_address,
        )
        await self._plan_repo.session.commit()
        await self._plan_repo.session.refresh(plan)

        await self._invalidate_all_entitlement_caches()
        return self._map_plan(plan)

    async def list_credit_packs(self) -> AdminCreditPackListResponse:
        """Return all top-up credit packs ordered by sort_order."""
        packs = await self._plan_repo.list_all_credit_packs()
        return AdminCreditPackListResponse(items=[self._map_pack(pack) for pack in packs])

    async def update_credit_pack(
        self,
        *,
        admin: User,
        code: str,
        payload: AdminUpdateCreditPackRequest,
        ip_address: str | None,
    ) -> AdminCreditPackItem:
        """Update a top-up credit pack and record an immutable audit log entry."""
        pack = await self._plan_repo.get_credit_pack_by_code(code.strip().upper())
        if pack is None:
            raise CreditPackNotFoundException(f"Credit pack '{code}' not found.")

        before_state = {
            "name": pack.name,
            "priceUsd": str(pack.price_usd),
            "baseCredits": str(pack.base_credits),
            "stripePriceId": pack.stripe_price_id,
            "isActive": pack.is_active,
        }

        pack.name = payload.name.strip()
        pack.price_usd = payload.price_usd.quantize(TWO_DP, rounding=ROUND_HALF_UP)
        pack.base_credits = payload.base_credits.quantize(TWO_DP, rounding=ROUND_HALF_UP)
        pack.stripe_price_id = payload.stripe_price_id.strip() if payload.stripe_price_id else None
        pack.is_active = payload.is_active

        await self._audit.record(
            admin_id=admin.id,
            action="CREDIT_PACK_UPDATE",
            target_type="CREDIT_PACK",
            target_id=pack.code,
            reason=payload.reason,
            before_state=before_state,
            after_state={
                "name": pack.name,
                "priceUsd": str(pack.price_usd),
                "baseCredits": str(pack.base_credits),
                "stripePriceId": pack.stripe_price_id,
                "isActive": pack.is_active,
            },
            ip_address=ip_address,
        )
        await self._plan_repo.session.commit()
        await self._plan_repo.session.refresh(pack)
        return self._map_pack(pack)

    async def get_pricing(self, *, history_limit: int = 20) -> AdminPricingResponse:
        """Return active pricing configuration and version history."""
        active = await self._admin_repo.get_active_pricing_config()
        history = await self._admin_repo.list_pricing_configs(limit=history_limit)
        return AdminPricingResponse(
            active=self._map_pricing(active) if active is not None else None,
            history=[self._map_pricing(item) for item in history],
        )

    async def update_pricing(
        self,
        *,
        admin: User,
        payload: AdminUpdatePricingConfigRequest,
        ip_address: str | None,
    ) -> AdminPricingResponse:
        """Create a new active PricingConfig version, archive previous, and sync Redis."""
        await self._admin_repo.lock_pricing_config_updates()
        previous = await self._admin_repo.get_active_pricing_config()
        before_state = (
            self._map_pricing(previous).model_dump(by_alias=True, mode="json")
            if previous is not None
            else None
        )

        next_version = (await self._admin_repo.get_max_pricing_version()) + 1
        await self._admin_repo.deactivate_active_pricing_configs()

        now = datetime.now(UTC)
        base_rate = (
            payload.base_credits_per_min
            if payload.base_credits_per_min is not None
            else (
                Decimal(previous.base_credits_per_min)
                if previous is not None
                else Decimal("5.00")
            )
        )
        extra_lang_rate = (
            payload.extra_lang_credits_per_min
            if payload.extra_lang_credits_per_min is not None
            else (
                Decimal(previous.extra_lang_credits_per_min)
                if previous is not None
                else Decimal("2.00")
            )
        )
        new_config = PricingConfig(
            version=next_version,
            is_active=True,
            base_credits_per_min=base_rate.quantize(FOUR_DP, rounding=ROUND_HALF_UP),
            extra_lang_credits_per_min=extra_lang_rate.quantize(
                FOUR_DP, rounding=ROUND_HALF_UP
            ),
            stt_credits_per_min=payload.stt_credits_per_min.quantize(
                FOUR_DP, rounding=ROUND_HALF_UP
            ),
            mt_credits_per_1k_chars=payload.mt_credits_per_1k_chars.quantize(
                FOUR_DP, rounding=ROUND_HALF_UP
            ),
            tts_credits_per_1k_chars=payload.tts_credits_per_1k_chars.quantize(
                FOUR_DP, rounding=ROUND_HALF_UP
            ),
            listener_credits_per_100_min=payload.listener_credits_per_100_min.quantize(
                FOUR_DP, rounding=ROUND_HALF_UP
            ),
            ai_summary_pro_credits=payload.ai_summary_pro_credits.quantize(
                TWO_DP, rounding=ROUND_HALF_UP
            ),
            ai_summary_business_credits=payload.ai_summary_business_credits.quantize(
                TWO_DP, rounding=ROUND_HALF_UP
            ),
            stt_cogs_usd_per_min=payload.stt_cogs_usd_per_min.quantize(
                SIX_DP, rounding=ROUND_HALF_UP
            ),
            mt_cogs_usd_per_1k_chars=payload.mt_cogs_usd_per_1k_chars.quantize(
                SIX_DP, rounding=ROUND_HALF_UP
            ),
            tts_cogs_usd_per_1k_chars=payload.tts_cogs_usd_per_1k_chars.quantize(
                SIX_DP, rounding=ROUND_HALF_UP
            ),
            fanout_cogs_usd_per_100_min=payload.fanout_cogs_usd_per_100_min.quantize(
                SIX_DP, rounding=ROUND_HALF_UP
            ),
            usd_to_vnd_rate=payload.usd_to_vnd_rate,
            effective_from=now,
            created_by=admin.id,
            reason=payload.reason.strip(),
            created_at=now,
        )
        await self._admin_repo.create_pricing_config(new_config)

        mapped_new = self._map_pricing(new_config)
        await self._audit.record(
            admin_id=admin.id,
            action="PRICING_CONFIG_UPDATE",
            target_type="PRICING_CONFIG",
            target_id=f"v{next_version}",
            reason=payload.reason,
            before_state=before_state,
            after_state=mapped_new.model_dump(by_alias=True, mode="json"),
            ip_address=ip_address,
        )
        await self._admin_repo.session.commit()

        await self._sync_active_pricing_to_redis(mapped_new)
        return await self.get_pricing()

    async def _invalidate_all_entitlement_caches(self) -> None:
        try:
            # Delete per-key to avoid Cluster Mode CROSSSLOT on multi-key DEL.
            async for raw_key in self._redis.scan_iter(match="host:*:entitlements"):
                key = raw_key.decode() if isinstance(raw_key, bytes) else str(raw_key)
                await self._redis.delete(key)
        except RedisError as exc:
            logger.warning("Failed to invalidate entitlement cache keys: %s", exc)

    async def _sync_active_pricing_to_redis(self, item: AdminPricingConfigItem) -> None:
        try:
            await self._redis.set(
                PRICING_ACTIVE_REDIS_KEY,
                json.dumps(item.model_dump(by_alias=True, mode="json")),
            )
        except RedisError as exc:
            logger.warning("Failed to sync active pricing config to Redis: %s", exc)

    @staticmethod
    def _map_plan(plan: Plan) -> AdminPlanItem:
        return AdminPlanItem(
            id=str(plan.id),
            code=plan.code,
            name=plan.name,
            price_usd=float(plan.price_usd),
            monthly_credits=float(plan.monthly_credits),
            topup_bonus_pct=plan.topup_bonus_pct,
            entitlements=dict(plan.entitlements),
            stripe_price_id=plan.stripe_price_id,
            is_active=plan.is_active,
            sort_order=plan.sort_order,
            updated_at=plan.updated_at,
        )

    @staticmethod
    def _map_pack(pack: CreditPack) -> AdminCreditPackItem:
        return AdminCreditPackItem(
            id=str(pack.id),
            code=pack.code,
            name=pack.name,
            price_usd=float(pack.price_usd),
            base_credits=float(pack.base_credits),
            stripe_price_id=pack.stripe_price_id,
            is_active=pack.is_active,
            sort_order=pack.sort_order,
            updated_at=pack.updated_at,
        )

    @staticmethod
    def _map_pricing(config: PricingConfig) -> AdminPricingConfigItem:
        return AdminPricingConfigItem(
            id=str(config.id),
            version=config.version,
            is_active=config.is_active,
            base_credits_per_min=float(config.base_credits_per_min),
            extra_lang_credits_per_min=float(config.extra_lang_credits_per_min),
            stt_credits_per_min=float(config.stt_credits_per_min),
            mt_credits_per_1k_chars=float(config.mt_credits_per_1k_chars),
            tts_credits_per_1k_chars=float(config.tts_credits_per_1k_chars),
            listener_credits_per_100_min=float(config.listener_credits_per_100_min),
            ai_summary_pro_credits=float(config.ai_summary_pro_credits),
            ai_summary_business_credits=float(config.ai_summary_business_credits),
            stt_cogs_usd_per_min=float(config.stt_cogs_usd_per_min),
            mt_cogs_usd_per_1k_chars=float(config.mt_cogs_usd_per_1k_chars),
            tts_cogs_usd_per_1k_chars=float(config.tts_cogs_usd_per_1k_chars),
            fanout_cogs_usd_per_100_min=float(config.fanout_cogs_usd_per_100_min),
            usd_to_vnd_rate=config.usd_to_vnd_rate,
            effective_from=config.effective_from,
            created_by=config.created_by,
            reason=config.reason,
            created_at=config.created_at,
        )
