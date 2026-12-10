"""Unit tests for AdminStatsService (revenue, COGS, margin alert, DAU/MAU, Redis fallback)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock

import fakeredis.aioredis
import pytest
from redis.exceptions import RedisError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import InvalidAdminDateRangeException
from app.models.plan import CreditLedger
from app.models.room import Room, RoomTranscript, UsageLedger
from app.models.user import User
from app.models.wallet import PaymentTransaction
from app.repositories.admin_repository import AdminRepository
from app.repositories.room_repository import RoomRepository
from app.services.admin_stats_service import AdminStatsService, resolve_period_window
from app.services.listener_presence import listeners_key


def test_resolve_period_window_validates_custom_ranges() -> None:
    now = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)
    d_start, d_end = resolve_period_window("day", None, None, now=now)
    assert (d_end - d_start) == timedelta(days=1)

    w_start, w_end = resolve_period_window("week", None, None, now=now)
    assert (w_end - w_start) == timedelta(days=7)

    m_start, m_end = resolve_period_window("month", None, None, now=now)
    assert (m_end - m_start) == timedelta(days=30)

    with pytest.raises(InvalidAdminDateRangeException):
        resolve_period_window("custom", None, now, now=now)

    with pytest.raises(InvalidAdminDateRangeException):
        resolve_period_window("custom", now, now, now=now)

    with pytest.raises(InvalidAdminDateRangeException):
        resolve_period_window(
            "custom",
            now - timedelta(days=400),
            now,
            now=now,
        )


async def test_admin_stats_service_computes_overview_and_low_margin_alert(
    db_session: AsyncSession,
) -> None:
    now = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)
    host = User(id="host-stats-1", email="hs1@example.com", role="HOST", status="ACTIVE")
    db_session.add(host)
    await db_session.flush()

    room = Room(
        id="rm-stats-1",
        host_id=host.id,
        room_code="RMST01",
        title="Stats Room",
        source_language="en-US",
        target_languages=["vi-VN"],
        host_token_hash="hash-stats-1",
        status="ACTIVE",
        created_at=now - timedelta(hours=2),
    )
    db_session.add(room)
    await db_session.flush()

    db_session.add_all(
        [
            PaymentTransaction(
                host_id=host.id,
                transaction_id="tx-sub",
                type="SUBSCRIPTION",
                provider="STRIPE",
                amount=Decimal("2000.00"),
                credits_granted=Decimal("2000.00"),
                status="SUCCEEDED",
                metadata_json={"amountUsd": "59.00"},
                completed_at=now - timedelta(days=1),
            ),
            PaymentTransaction(
                host_id=host.id,
                transaction_id="tx-topup",
                type="TOP_UP",
                provider="VIETQR",
                amount=Decimal("3000.00"),
                credits_granted=Decimal("3000.00"),
                status="SUCCEEDED",
                metadata_json={"amountUsd": "30.00"},
                completed_at=now - timedelta(hours=10),
            ),
            PaymentTransaction(
                host_id=host.id,
                transaction_id="tx-refund",
                type="REFUND",
                provider="STRIPE",
                amount=Decimal("-900.00"),
                credits_granted=Decimal("0.00"),
                status="SUCCEEDED",
                metadata_json={"amountUsd": "9.00"},
                completed_at=now - timedelta(hours=5),
            ),
        ]
    )
    db_session.add_all(
        [
            CreditLedger(
                host_id=host.id,
                event_type="GRANT_PLAN",
                reference_id="tx-sub",
                description="Plan grant",
                credits_delta=Decimal("2000.00"),
                bucket_breakdown={"plan": 2000.0},
                balance_after=Decimal("2000.00"),
                created_at=now - timedelta(days=1),
            ),
            CreditLedger(
                host_id=host.id,
                event_type="ROOM_USAGE",
                reference_id=room.id,
                description="Room usage",
                credits_delta=Decimal("-450.00"),
                bucket_breakdown={"plan": -450.0},
                balance_after=Decimal("1550.00"),
                created_at=now - timedelta(hours=1),
            ),
            CreditLedger(
                host_id=host.id,
                event_type="CREDIT_EXPIRED",
                reference_id="exp-1",
                description="Expired",
                credits_delta=Decimal("-100.00"),
                bucket_breakdown={"promo": -100.0},
                balance_after=Decimal("1450.00"),
                created_at=now - timedelta(hours=1),
            ),
        ]
    )
    # High COGS ($45.00 vs $80.00 net revenue -> 43.75% margin < 55% threshold)
    db_session.add(
        UsageLedger(
            room_id=room.id,
            interval_index=0,
            start_time=now - timedelta(minutes=2),
            end_time=now - timedelta(minutes=1),
            duration_seconds=Decimal("60.00"),
            audio_seconds=Decimal("60.00"),
            stt_cost=Decimal("20.000000"),
            mt_cost=Decimal("10.000000"),
            tts_cost=Decimal("10.000000"),
            fanout_cost=Decimal("2.000000"),
            total_cost=Decimal("42.000000"),
            credits_deducted=Decimal("450.00"),
            created_at=now - timedelta(minutes=1),
        )
    )
    db_session.add(
        RoomTranscript(
            room_id=room.id,
            summary_status="READY",
            summary_cost_usd=Decimal("3.0000"),
            updated_at=now - timedelta(minutes=1),
        )
    )
    await db_session.commit()

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    await redis.zadd(
        listeners_key(room.id),
        {"l1": now.timestamp() - 10, "l2": now.timestamp() - 200},
    )

    service = AdminStatsService(
        admin_repo=AdminRepository(session=db_session),
        room_repo=RoomRepository(session=db_session),
        redis_client=redis,
    )
    overview = await service.get_overview(period="month", now=now)
    await redis.aclose()

    assert overview.revenue.subscription_usd == 59.0
    assert overview.revenue.topup_usd == 30.0
    assert overview.revenue.refund_usd == 9.0
    assert overview.revenue.total_usd == 80.0
    assert overview.revenue.by_provider.stripe_usd == 50.0
    assert overview.revenue.by_provider.vietqr_usd == 30.0
    assert overview.revenue.transaction_count == 3

    assert overview.credits.granted == 2000.0
    assert overview.credits.consumed == 450.0
    assert overview.credits.expired == 100.0
    assert overview.credits.net_delta == 1450.0

    assert overview.cogs.total_usd == 45.0
    assert overview.margin.gross_profit_usd == 35.0
    assert overview.margin.gross_margin_pct == 43.75
    assert overview.margin.is_low_margin_alert is True

    assert overview.operations.active_rooms_count == 1
    assert overview.operations.total_listeners_online == 1
    assert overview.operations.dau == 1
    assert overview.operations.mau == 1
    assert overview.operations.total_active_hosts == 1


async def test_admin_stats_service_handles_zero_revenue_and_redis_error(
    db_session: AsyncSession,
) -> None:
    now = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)
    host = User(id="host-stats-2", email="hs2@example.com", role="HOST", status="ACTIVE")
    db_session.add(host)
    await db_session.flush()
    room = Room(
        id="rm-stats-2",
        host_id=host.id,
        room_code="RMST02",
        title="Redis Err Room",
        source_language="en-US",
        target_languages=["vi-VN"],
        host_token_hash="hash-stats-2",
        status="ACTIVE",
    )
    db_session.add(room)
    await db_session.commit()

    broken_redis = MagicMock()
    pipe = MagicMock()
    pipe.zcount = MagicMock()
    pipe.execute = AsyncMock(side_effect=RedisError("Redis down"))
    pipe_cm = AsyncMock()
    pipe_cm.__aenter__.return_value = pipe
    pipe_cm.__aexit__.return_value = None
    broken_redis.pipeline.return_value = pipe_cm

    service = AdminStatsService(
        admin_repo=AdminRepository(session=db_session),
        room_repo=RoomRepository(session=db_session),
        redis_client=broken_redis,
    )
    overview = await service.get_overview(period="day", now=now)

    assert overview.revenue.total_usd == 0.0
    assert overview.margin.gross_margin_pct is None
    assert overview.margin.is_low_margin_alert is False
    assert overview.operations.active_rooms_count == 1
    assert overview.operations.total_listeners_online is None


async def test_admin_stats_service_handles_non_finite_amount_clawbacks_and_margin_boundary(
    db_session: AsyncSession,
) -> None:
    now = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)
    host = User(id="host-stats-3", email="hs3@example.com", role="HOST", status="ACTIVE")
    db_session.add(host)
    await db_session.flush()

    room = Room(
        id="rm-stats-3",
        host_id=host.id,
        room_code="RMST03",
        title="Boundary Room",
        source_language="en-US",
        target_languages=["vi-VN"],
        host_token_hash="hash-stats-3",
        status="ENDED",
    )
    db_session.add(room)
    await db_session.flush()

    db_session.add_all(
        [
            PaymentTransaction(
                host_id=host.id,
                transaction_id="tx-nan",
                type="TOP_UP",
                provider="STRIPE",
                amount=Decimal("100.00"),
                credits_granted=Decimal("100.00"),
                status="SUCCEEDED",
                metadata_json={"amountUsd": "NaN"},
                completed_at=now - timedelta(minutes=5),
            ),
            PaymentTransaction(
                host_id=host.id,
                transaction_id="tx-boundary",
                type="TOP_UP",
                provider="STRIPE",
                amount=Decimal("10000.00"),
                credits_granted=Decimal("10000.00"),
                status="SUCCEEDED",
                metadata_json={"amountUsd": "100.00"},
                completed_at=now - timedelta(minutes=5),
            ),
        ]
    )
    # 54.996% -> quantizes to 55.00% -> must NOT raise low margin alert.
    db_session.add(
        UsageLedger(
            room_id=room.id,
            interval_index=0,
            start_time=now - timedelta(minutes=2),
            end_time=now - timedelta(minutes=1),
            duration_seconds=Decimal("60.00"),
            audio_seconds=Decimal("60.00"),
            stt_cost=Decimal("45.004000"),
            mt_cost=Decimal("0.000000"),
            tts_cost=Decimal("0.000000"),
            fanout_cost=Decimal("0.000000"),
            total_cost=Decimal("45.004000"),
            credits_deducted=Decimal("0.00"),
            created_at=now - timedelta(minutes=1),
        )
    )
    db_session.add_all(
        [
            CreditLedger(
                host_id=host.id,
                event_type="GRANT_TOPUP",
                reference_id="tx-boundary",
                description="Top-up",
                credits_delta=Decimal("1000.00"),
                bucket_breakdown={"topup": 1000.0},
                balance_after=Decimal("1000.00"),
                created_at=now - timedelta(minutes=5),
            ),
            CreditLedger(
                host_id=host.id,
                event_type="ADMIN_ADJUSTMENT",
                reference_id="adj-1",
                description="Clawback",
                credits_delta=Decimal("-200.00"),
                bucket_breakdown={"topup": -200.0},
                balance_after=Decimal("800.00"),
                created_at=now - timedelta(minutes=4),
            ),
            CreditLedger(
                host_id=host.id,
                event_type="ROOM_USAGE",
                reference_id=room.id,
                description="Usage",
                credits_delta=Decimal("-50.00"),
                bucket_breakdown={"topup": -50.0},
                balance_after=Decimal("750.00"),
                created_at=now - timedelta(minutes=3),
            ),
        ]
    )
    await db_session.commit()

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    service = AdminStatsService(
        admin_repo=AdminRepository(session=db_session),
        room_repo=RoomRepository(session=db_session),
        redis_client=redis,
    )
    overview = await service.get_overview(period="day", now=now)
    await redis.aclose()

    assert overview.revenue.total_usd == 100.0
    assert overview.margin.gross_margin_pct == 55.0
    assert overview.margin.is_low_margin_alert is False
    assert overview.credits.granted == 800.0
    assert overview.credits.consumed == 50.0
    assert overview.credits.expired == 0.0
    assert overview.credits.net_delta == 750.0
