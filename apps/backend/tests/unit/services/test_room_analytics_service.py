"""Unit tests for RoomAnalyticsService (app.services.room_analytics_service)."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import fakeredis.aioredis
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import RoomNotFoundException, UpgradeRequiredException
from app.models.plan import Subscription
from app.models.room import Room, UsageLedger
from app.models.user import User
from app.repositories.plan_repository import PlanRepository
from app.repositories.wallet_repository import WalletRepository
from app.services.analytics_pdf_service import AnalyticsPdfService
from app.services.entitlement_guard import EntitlementGuard
from app.services.room_analytics_service import RoomAnalyticsService


async def _seed_host_room_and_ledgers(
    db_session: AsyncSession,
    *,
    host_id: str,
    plan_code: str,
    room_id: str,
    legacy_only: bool = False,
) -> tuple[RoomAnalyticsService, fakeredis.aioredis.FakeRedis]:
    plan_repo = PlanRepository(db_session)
    await plan_repo.seed_default_catalog()
    plan = await plan_repo.get_plan_by_code(plan_code)
    assert plan is not None

    t0 = datetime(2026, 12, 11, 10, 0, tzinfo=UTC)
    db_session.add(User(id=host_id, email=f"{host_id}@example.com", role="HOST", status="ACTIVE"))
    await db_session.flush()
    db_session.add(
        Subscription(
            host_id=host_id,
            plan_id=plan.id,
            status="ACTIVE",
            payment_provider="SYSTEM",
            cancel_at_period_end=False,
        )
    )
    db_session.add(
        Room(
            id=room_id,
            host_id=host_id,
            room_code=f"rc-{room_id[-6:]}",
            title="Analytics Test Room",
            source_language="vi-VN",
            target_languages=["en-US", "ja-JP"],
            status="ENDED",
            host_token_hash="hash-an",
            total_duration_sec=30,
            total_credits_used=Decimal("6.00"),
            started_at=t0,
            ended_at=t0 + timedelta(seconds=30),
        )
    )
    db_session.add_all(
        [
            UsageLedger(
                room_id=room_id,
                interval_index=1,
                start_time=t0,
                end_time=t0 + timedelta(seconds=15),
                duration_seconds=Decimal("15.00"),
                listener_seconds=45,
                peak_listeners=0 if legacy_only else 4,
                language_listener_seconds={} if legacy_only else {"en-US": 30, "ja-JP": 15},
                audio_seconds=Decimal("10.00"),
                total_cost=Decimal("0.005000"),
                credits_deducted=Decimal("3.00"),
                deducted_breakdown={"promo": "3.00", "plan": "0.00", "topup": "0.00"},
            ),
            UsageLedger(
                room_id=room_id,
                interval_index=2,
                start_time=t0 + timedelta(seconds=15),
                end_time=t0 + timedelta(seconds=30),
                duration_seconds=Decimal("15.00"),
                listener_seconds=30,
                peak_listeners=0 if legacy_only else 2,
                language_listener_seconds={} if legacy_only else {"en-US": 30},
                audio_seconds=Decimal("10.00"),
                total_cost=Decimal("0.005000"),
                credits_deducted=Decimal("3.00"),
                deducted_breakdown={"promo": "0.00", "plan": "3.00", "topup": "0.00"},
            ),
        ]
    )
    await db_session.commit()

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    guard = EntitlementGuard(plan_repo=plan_repo, redis_client=redis)
    service = RoomAnalyticsService(
        wallet_repo=WalletRepository(db_session),
        entitlement_guard=guard,
    )
    return service, redis


async def test_get_room_analytics_hides_detailed_series_for_basic_tier(
    db_session: AsyncSession,
) -> None:
    service, redis = await _seed_host_room_and_ledgers(
        db_session, host_id="host-an-pro", plan_code="PRO", room_id="rm-an-pro"
    )
    result = await service.get_room_analytics("host-an-pro", "rm-an-pro")

    assert result.analytics_level == "BASIC"
    assert result.has_detailed_analytics is False
    assert result.can_export_csv is False
    assert result.can_export_pdf is False
    assert result.peak_listeners == 4
    assert result.avg_listeners == 2.5
    assert result.credit_breakdown.total_credits == Decimal("6.00")
    assert len(result.intervals) == 2
    assert result.timeline == []
    assert result.language_distribution == []
    await redis.aclose()


async def test_get_room_analytics_detailed_csv_and_legacy_fallback(
    db_session: AsyncSession,
) -> None:
    service, redis = await _seed_host_room_and_ledgers(
        db_session,
        host_id="host-an-biz",
        plan_code="BUSINESS",
        room_id="rm-an-biz",
        legacy_only=True,
    )
    result = await service.get_room_analytics("host-an-biz", "rm-an-biz")

    assert result.analytics_level == "DETAILED_CSV"
    assert result.has_detailed_analytics is True
    assert result.can_export_csv is True
    assert result.can_export_pdf is False
    # Legacy row 1: ceil(45 / 15) = 3; row 2: ceil(30 / 15) = 2
    assert result.peak_listeners == 3
    assert [pt.elapsed_seconds for pt in result.timeline] == [0, 15]
    assert result.language_distribution == []
    await redis.aclose()


async def test_export_csv_and_pdf_entitlement_gates_and_sanitized_filenames(
    db_session: AsyncSession,
) -> None:
    pro_service, pro_redis = await _seed_host_room_and_ledgers(
        db_session, host_id="host-an-gate-pro", plan_code="PRO", room_id="rm-gate-pro"
    )
    with pytest.raises(UpgradeRequiredException):
        await pro_service.export_analytics_csv("host-an-gate-pro", "rm-gate-pro")
    await pro_redis.aclose()

    biz_service, biz_redis = await _seed_host_room_and_ledgers(
        db_session, host_id="host-an-gate-biz", plan_code="BUSINESS", room_id="rm-gate-biz"
    )
    csv_bytes, csv_name = await biz_service.export_analytics_csv("host-an-gate-biz", "rm-gate-biz")
    assert csv_bytes.startswith(b"\xef\xbb\xbf")
    assert b"Analytics Test Room" in csv_bytes
    assert b"Summary,Promo Credits,3.00" in csv_bytes
    assert b"Summary,Plan Credits,3.00" in csv_bytes
    assert b"Summary,Top-up Credits,0.00" in csv_bytes
    assert b"en-US,60,80.0" in csv_bytes
    assert csv_name == "session-analytics-rc-te-biz.csv"
    with pytest.raises(UpgradeRequiredException):
        await biz_service.export_analytics_pdf(
            "host-an-gate-biz", "rm-gate-biz", pdf_service=AnalyticsPdfService()
        )
    await biz_redis.aclose()

    ent_service, ent_redis = await _seed_host_room_and_ledgers(
        db_session, host_id="host-an-gate-ent", plan_code="ENTERPRISE", room_id="rm-gate-ent"
    )
    pdf_bytes, pdf_name = await ent_service.export_analytics_pdf(
        "host-an-gate-ent", "rm-gate-ent", pdf_service=AnalyticsPdfService()
    )
    assert pdf_bytes.startswith(b"%PDF-")
    assert pdf_name == "session-analytics-rc-te-ent.pdf"
    await ent_redis.aclose()


async def test_get_room_analytics_raises_not_found_for_other_host_or_missing_room(
    db_session: AsyncSession,
) -> None:
    service, redis = await _seed_host_room_and_ledgers(
        db_session, host_id="host-an-owner", plan_code="PRO", room_id="rm-an-owner"
    )
    with pytest.raises(RoomNotFoundException):
        await service.get_room_analytics("other-host", "rm-an-owner")
    with pytest.raises(RoomNotFoundException):
        await service.get_room_analytics("host-an-owner", "missing-room")
    await redis.aclose()


async def test_export_csv_neutralizes_formula_injection_and_quantizes_timeline(
    db_session: AsyncSession,
) -> None:
    service, redis = await _seed_host_room_and_ledgers(
        db_session, host_id="host-an-csv-inj", plan_code="BUSINESS", room_id="rm-csv-inj"
    )
    from sqlalchemy import select

    room = (await db_session.execute(select(Room).where(Room.id == "rm-csv-inj"))).scalar_one()
    room.title = "=CMD|'/C calc'!A0"
    await db_session.commit()

    analytics = await service.get_room_analytics("host-an-csv-inj", "rm-csv-inj")
    assert str(analytics.timeline[0].duration_seconds) == "15.00"
    assert str(analytics.timeline[0].credits_deducted) == "3.00"

    csv_bytes, _ = await service.export_analytics_csv("host-an-csv-inj", "rm-csv-inj")
    assert b"'=CMD|'/C calc'!A0" in csv_bytes
    await redis.aclose()
