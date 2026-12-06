"""Unit tests for EntitlementGuard (app.services.entitlement_guard)."""

import fakeredis.aioredis
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import UpgradeRequiredException
from app.models.plan import Subscription
from app.models.user import User
from app.repositories.plan_repository import PlanRepository
from app.services.entitlement_guard import EntitlementGuard


async def test_entitlement_guard_caches_in_redis_and_invalidates(
    db_session: AsyncSession,
) -> None:
    plan_repo = PlanRepository(session=db_session)
    await plan_repo.seed_default_catalog()
    free_plan = await plan_repo.get_plan_by_code("FREE")
    pro_plan = await plan_repo.get_plan_by_code("PRO")
    assert free_plan is not None and pro_plan is not None

    user = User(id="host-ent-cache", email="ent_cache@example.com")
    db_session.add(user)
    await db_session.flush()

    sub = await plan_repo.create_subscription(
        Subscription(host_id=user.id, plan_id=free_plan.id, status="ACTIVE")
    )

    fake_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    guard = EntitlementGuard(plan_repo=plan_repo, redis_client=fake_redis)

    # First read populates Redis cache
    resolved = await guard.get_entitlements(user.id)
    assert resolved.plan_code == "FREE"
    assert await fake_redis.get(f"host:{user.id}:entitlements") is not None

    # Update DB to PRO; cached value still returns FREE until invalidated
    sub.plan_id = pro_plan.id
    await db_session.flush()
    cached_resolved = await guard.get_entitlements(user.id)
    assert cached_resolved.plan_code == "FREE"

    # After invalidation, guard picks up PRO
    await guard.invalidate(user.id)
    fresh_resolved = await guard.get_entitlements(user.id)
    assert fresh_resolved.plan_code == "PRO"
    assert fresh_resolved.entitlements.allow_tts is True
    await fake_redis.aclose()


async def test_entitlement_guard_enforces_tier_gates_with_required_plan(
    db_session: AsyncSession,
) -> None:
    plan_repo = PlanRepository(session=db_session)
    await plan_repo.seed_default_catalog()
    free_plan = await plan_repo.get_plan_by_code("FREE")
    ent_plan = await plan_repo.get_plan_by_code("ENTERPRISE")
    assert free_plan is not None and ent_plan is not None

    u_free = User(id="host-ent-free", email="ent_free@example.com")
    u_ent = User(id="host-ent-enterprise", email="ent_enterprise@example.com")
    db_session.add_all([u_free, u_ent])
    await db_session.flush()

    await plan_repo.create_subscription(Subscription(host_id=u_free.id, plan_id=free_plan.id))
    await plan_repo.create_subscription(Subscription(host_id=u_ent.id, plan_id=ent_plan.id))

    guard = EntitlementGuard(plan_repo=plan_repo, redis_client=None)

    with pytest.raises(UpgradeRequiredException) as exc_mode:
        await guard.require_room_mode(u_free.id, "BROADCAST")
    assert exc_mode.value.details["requiredPlan"] == "PRO"

    with pytest.raises(UpgradeRequiredException) as exc_tts:
        await guard.require_feature(u_free.id, "allowTts")
    assert exc_tts.value.details["requiredPlan"] == "PRO"

    with pytest.raises(UpgradeRequiredException) as exc_auto:
        await guard.require_feature(u_free.id, "allowAutoTopup")
    assert exc_auto.value.details["requiredPlan"] == "BUSINESS"

    with pytest.raises(UpgradeRequiredException) as exc_langs:
        await guard.require_limit(u_free.id, "maxTargetLangs", 4)
    assert exc_langs.value.details["requiredPlan"] == "BUSINESS"

    with pytest.raises(UpgradeRequiredException) as exc_listeners:
        await guard.require_limit(u_free.id, "maxListeners", 500)
    assert exc_listeners.value.details["requiredPlan"] == "ENTERPRISE"

    with pytest.raises(UpgradeRequiredException) as exc_fmt:
        await guard.require_export_format(u_free.id, "srt")
    assert exc_fmt.value.details["requiredPlan"] == "BUSINESS"

    with pytest.raises(UpgradeRequiredException) as exc_sum_src:
        await guard.require_ai_summary(u_free.id, multilingual=False)
    assert exc_sum_src.value.details["requiredPlan"] == "PRO"

    with pytest.raises(UpgradeRequiredException) as exc_sum_multi:
        await guard.require_ai_summary(u_free.id, multilingual=True)
    assert exc_sum_multi.value.details["requiredPlan"] == "BUSINESS"

    with pytest.raises(UpgradeRequiredException) as exc_brand:
        await guard.require_branding_level(u_free.id, "WHITE_LABEL")
    assert exc_brand.value.details["requiredPlan"] == "ENTERPRISE"

    # ENTERPRISE passes all checks
    await guard.require_room_mode(u_ent.id, "BROADCAST")
    await guard.require_feature(u_ent.id, "allowAutoTopup")
    await guard.require_limit(u_ent.id, "maxListeners", 1000)
    await guard.require_export_format(u_ent.id, "csv")
    await guard.require_ai_summary(u_ent.id, multilingual=True)
    await guard.require_branding_level(u_ent.id, "WHITE_LABEL")
    await guard.require_analytics_level(u_ent.id, "DETAILED_PDF")


async def test_require_export_format_allows_snapshot_after_downgrade(
    db_session: AsyncSession,
) -> None:
    plan_repo = PlanRepository(session=db_session)
    await plan_repo.seed_default_catalog()
    free_plan = await plan_repo.get_plan_by_code("FREE")
    pro_plan = await plan_repo.get_plan_by_code("PRO")
    assert free_plan is not None and pro_plan is not None

    u_free = User(id="host-fmt-free-snap", email="fmt_free_snap@example.com")
    u_pro = User(id="host-fmt-pro-snap", email="fmt_pro_snap@example.com")
    db_session.add_all([u_free, u_pro])
    await db_session.flush()
    await plan_repo.create_subscription(
        Subscription(host_id=u_free.id, plan_id=free_plan.id, status="ACTIVE")
    )
    await plan_repo.create_subscription(
        Subscription(host_id=u_pro.id, plan_id=pro_plan.id, status="ACTIVE")
    )

    guard = EntitlementGuard(plan_repo=plan_repo, redis_client=None)
    # Current plan allows txt (PRO)
    resolved_pro = await guard.require_export_format(u_pro.id, "txt", granted_at_end=None)
    assert resolved_pro.plan_code == "PRO"

    # Downgraded FREE host still allowed when format is in END_ROOM snapshot (normalized)
    resolved_free = await guard.require_export_format(u_free.id, "srt", granted_at_end=[" SRT "])
    assert resolved_free.plan_code == "FREE"

    # Missing from both current plan and snapshot -> UpgradeRequiredException
    with pytest.raises(UpgradeRequiredException) as exc:
        await guard.require_export_format(u_free.id, "srt", granted_at_end=None)
    assert exc.value.details["requiredPlan"] == "BUSINESS"
    assert exc.value.details["format"] == "srt"


async def test_entitlement_guard_redis_outage_fallback_and_cancelled_status(
    db_session: AsyncSession,
) -> None:
    from unittest.mock import AsyncMock

    from redis.exceptions import ConnectionError as RedisConnectionError

    plan_repo = PlanRepository(session=db_session)
    pro_plan = await plan_repo.get_plan_by_code("PRO")
    assert pro_plan is not None

    u_pro = User(id="host-ent-redis-down", email="ent_rdown@example.com")
    u_cancelled = User(id="host-ent-cancelled", email="ent_cancel@example.com")
    db_session.add_all([u_pro, u_cancelled])
    await db_session.flush()

    await plan_repo.create_subscription(
        Subscription(host_id=u_pro.id, plan_id=pro_plan.id, status="ACTIVE")
    )
    await plan_repo.create_subscription(
        Subscription(host_id=u_cancelled.id, plan_id=pro_plan.id, status="CANCELLED")
    )

    broken_redis = AsyncMock()
    broken_redis.get.side_effect = RedisConnectionError("Redis down")
    broken_redis.set.side_effect = RedisConnectionError("Redis down")
    broken_redis.delete.side_effect = RedisConnectionError("Redis down")

    guard = EntitlementGuard(plan_repo=plan_repo, redis_client=broken_redis)
    resolved_pro = await guard.get_entitlements(u_pro.id)
    assert resolved_pro.plan_code == "PRO"
    await guard.invalidate(u_pro.id)

    # CANCELLED subscription falls back to FREE entitlements
    resolved_cancelled = await guard.get_entitlements(u_cancelled.id)
    assert resolved_cancelled.plan_code == "FREE"
    assert resolved_cancelled.entitlements.allow_tts is False

    # Unknown feature key raises ValueError instead of silently asking for ENTERPRISE
    with pytest.raises(ValueError, match="Unknown boolean entitlement feature"):
        await guard.require_feature(u_pro.id, "nonExistentFlag")


async def test_require_limit_rejects_removed_vocabulary_limits(
    db_session: AsyncSession,
) -> None:
    guard = EntitlementGuard(plan_repo=PlanRepository(session=db_session), redis_client=None)

    for removed_key in ("maxCustomVocabs", "maxTermsPerVocab"):
        with pytest.raises(ValueError, match="Unknown numeric entitlement limit"):
            await guard.require_limit("host-any", removed_key, 1)
