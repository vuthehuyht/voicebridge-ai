"""Unit tests for AdminPricingService (`app.services.admin_pricing_service`)."""

from __future__ import annotations

import json
from decimal import Decimal

import fakeredis.aioredis
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import CreditPackNotFoundException, PlanNotFoundException
from app.models.admin import AdminAuditLog, PricingConfig
from app.models.user import User
from app.repositories.admin_repository import AdminRepository
from app.repositories.plan_repository import PlanRepository
from app.schemas.entitlements import PlanEntitlements
from app.schemas.requests.admin_pricing import (
    AdminUpdateCreditPackRequest,
    AdminUpdatePlanRequest,
    AdminUpdatePricingConfigRequest,
)
from app.services.admin_audit_service import AdminAuditService
from app.services.admin_pricing_service import (
    PRICING_ACTIVE_REDIS_KEY,
    AdminPricingService,
    resolve_active_billing_config,
)


def _build_service(
    db_session: AsyncSession,
    redis_client: fakeredis.aioredis.FakeRedis,
) -> AdminPricingService:
    return AdminPricingService(
        plan_repo=PlanRepository(session=db_session),
        admin_repo=AdminRepository(session=db_session),
        audit_service=AdminAuditService(admin_repo=AdminRepository(session=db_session)),
        redis_client=redis_client,
    )


async def test_update_plan_and_pack_invalidates_entitlement_caches(
    db_session: AsyncSession,
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    plan_repo = PlanRepository(session=db_session)
    await plan_repo.seed_default_catalog()

    admin = User(id="adm-pr-1", email="admpr1@example.com", role="ADMIN", status="ACTIVE")
    db_session.add(admin)
    await db_session.commit()

    # Seed host entitlement cache keys
    await redis.set("host:h1:entitlements", "{}")
    await redis.set("host:h2:entitlements", "{}")
    await redis.set("unrelated:key", "keep")

    service = _build_service(db_session, redis)
    updated_plan = await service.update_plan(
        admin=admin,
        code="PRO",
        payload=AdminUpdatePlanRequest(
            name="Pro Updated",
            priceUsd=Decimal("24.00"),
            monthlyCredits=Decimal("2000.00"),
            topupBonusPct=10,
            isActive=True,
            entitlements=PlanEntitlements(maxListeners=150, allowTts=True),
            reason="Launch Pro+ promo",
        ),
        ip_address="127.0.0.1",
    )
    assert updated_plan.name == "Pro Updated"
    assert updated_plan.price_usd == 24.0
    assert updated_plan.entitlements["maxListeners"] == 150
    assert await redis.get("host:h1:entitlements") is None
    assert await redis.get("host:h2:entitlements") is None
    assert await redis.get("unrelated:key") == "keep"

    with pytest.raises(PlanNotFoundException):
        await service.update_plan(
            admin=admin,
            code="UNKNOWN",
            payload=AdminUpdatePlanRequest(
                name="X",
                priceUsd=Decimal("1"),
                monthlyCredits=Decimal("1"),
                topupBonusPct=0,
                isActive=True,
                entitlements=PlanEntitlements(),
                reason="Missing plan",
            ),
            ip_address="127.0.0.1",
        )

    updated_pack = await service.update_credit_pack(
        admin=admin,
        code="PACK_S",
        payload=AdminUpdateCreditPackRequest(
            name="Starter Pack",
            priceUsd=Decimal("12.00"),
            baseCredits=Decimal("1200.00"),
            isActive=True,
            reason="Reprice Pack S",
        ),
        ip_address="127.0.0.1",
    )
    assert updated_pack.name == "Starter Pack"
    assert updated_pack.base_credits == 1200.0

    with pytest.raises(CreditPackNotFoundException):
        await service.update_credit_pack(
            admin=admin,
            code="PACK_NONE",
            payload=AdminUpdateCreditPackRequest(
                name="None",
                priceUsd=Decimal("10"),
                baseCredits=Decimal("100"),
                isActive=True,
                reason="Missing pack",
            ),
            ip_address="127.0.0.1",
        )


async def test_update_pricing_versions_config_and_syncs_redis(
    db_session: AsyncSession,
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    admin = User(id="adm-pr-2", email="admpr2@example.com", role="ADMIN", status="ACTIVE")
    v1 = PricingConfig(
        version=1,
        is_active=True,
        usd_to_vnd_rate=25500,
        reason="Initial seed",
    )
    db_session.add_all([admin, v1])
    await db_session.commit()

    service = _build_service(db_session, redis)
    res = await service.update_pricing(
        admin=admin,
        payload=AdminUpdatePricingConfigRequest(
            sttCreditsPerMin=Decimal("6.0000"),
            mtCreditsPer1kChars=Decimal("3.8000"),
            ttsCreditsPer1kChars=Decimal("4.5000"),
            listenerCreditsPer100Min=Decimal("0.6000"),
            aiSummaryProCredits=Decimal("15.00"),
            aiSummaryBusinessCredits=Decimal("25.00"),
            sttCogsUsdPerMin=Decimal("0.025000"),
            mtCogsUsdPer1kChars=Decimal("0.015000"),
            ttsCogsUsdPer1kChars=Decimal("0.017000"),
            fanoutCogsUsdPer100Min=Decimal("0.002000"),
            usdToVndRate=26000,
            reason="Adjust FX rate to 26000",
        ),
        ip_address="10.0.0.5",
    )

    assert res.active is not None
    assert res.active.version == 2
    assert res.active.is_active is True
    assert res.active.usd_to_vnd_rate == 26000
    assert len(res.history) == 2
    assert res.history[1].version == 1
    assert res.history[1].is_active is False

    cached_raw = await redis.get(PRICING_ACTIVE_REDIS_KEY)
    assert cached_raw is not None
    cached = json.loads(cached_raw)
    assert cached["version"] == 2
    assert cached["usdToVndRate"] == 26000

    logs = (await db_session.execute(select(AdminAuditLog))).scalars().all()
    assert len(logs) == 1
    assert logs[0].action == "PRICING_CONFIG_UPDATE"


async def test_resolve_active_billing_config_reads_redis_and_falls_back(
    db_session: AsyncSession,
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    admin_repo = AdminRepository(session=db_session)

    # 1. Empty Redis & empty DB -> Settings defaults
    default_cfg = await resolve_active_billing_config(redis, admin_repo)
    assert default_cfg.base_credits_per_min == Decimal("5.00")
    assert default_cfg.extra_lang_credits_per_min == Decimal("2.00")

    # 2. DB fallback when Redis misses (and warms Redis)
    db_session.add(
        PricingConfig(
            version=1,
            is_active=True,
            base_credits_per_min=Decimal("8.0000"),
            extra_lang_credits_per_min=Decimal("3.0000"),
            reason="DB active pricing",
        )
    )
    await db_session.commit()
    from_db = await resolve_active_billing_config(redis, admin_repo)
    assert from_db.base_credits_per_min == Decimal("8.0000")
    assert from_db.extra_lang_credits_per_min == Decimal("3.0000")
    assert await redis.get(PRICING_ACTIVE_REDIS_KEY) is not None

    # 3. Corrupt / out-of-range values in Redis fall back safely
    await redis.set(
        PRICING_ACTIVE_REDIS_KEY,
        json.dumps({"baseCreditsPerMin": "NaN", "extraLangCreditsPerMin": -5}),
    )
    sanitized = await resolve_active_billing_config(redis, admin_repo)
    assert sanitized.base_credits_per_min == Decimal("5.00")
    assert sanitized.extra_lang_credits_per_min == Decimal("2.00")

    # 4. Valid Redis override
    await redis.set(
        PRICING_ACTIVE_REDIS_KEY,
        json.dumps({"baseCreditsPerMin": 6.5, "extraLangCreditsPerMin": 2.5}),
    )
    overridden = await resolve_active_billing_config(redis, admin_repo)
    assert overridden.base_credits_per_min == Decimal("6.5")
    assert overridden.extra_lang_credits_per_min == Decimal("2.5")
    await redis.aclose()


async def test_update_pricing_preserves_room_rates_when_omitted(
    db_session: AsyncSession,
) -> None:
    admin = User(id="adm-preserve", email="adm-preserve@example.com", role="ADMIN", status="ACTIVE")
    db_session.add(admin)
    db_session.add(
        PricingConfig(
            version=1,
            is_active=True,
            base_credits_per_min=Decimal("7.5000"),
            extra_lang_credits_per_min=Decimal("2.5000"),
            reason="Initial custom rate",
        )
    )
    await db_session.commit()

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    svc = _build_service(db_session, redis)
    res = await svc.update_pricing(
        admin=admin,
        payload=AdminUpdatePricingConfigRequest(
            sttCreditsPerMin=Decimal("5.5"),
            mtCreditsPer1kChars=Decimal("3.5"),
            ttsCreditsPer1kChars=Decimal("4.0"),
            listenerCreditsPer100Min=Decimal("0.5"),
            aiSummaryProCredits=Decimal("15"),
            aiSummaryBusinessCredits=Decimal("25"),
            sttCogsUsdPerMin=Decimal("0.024"),
            mtCogsUsdPer1kChars=Decimal("0.015"),
            ttsCogsUsdPer1kChars=Decimal("0.016"),
            fanoutCogsUsdPer100Min=Decimal("0.002"),
            usdToVndRate=26000,
            reason="FX only update",
        ),
        ip_address=None,
    )
    assert res.active is not None
    assert res.active.base_credits_per_min == 7.5
    assert res.active.extra_lang_credits_per_min == 2.5
    await redis.aclose()
