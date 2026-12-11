"""Unit tests for AdminRepository queries and aggregations."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.admin import AdminAuditLog, PricingConfig
from app.models.plan import CreditLedger
from app.models.room import Room, RoomTranscript, UsageLedger
from app.models.user import User
from app.models.wallet import PaymentTransaction
from app.repositories.admin_repository import AdminRepository


async def test_admin_repository_pricing_and_audit_queries(db_session: AsyncSession) -> None:
    admin = User(id="adm-repo-1", email="adm-repo@example.com", role="ADMIN", status="ACTIVE")
    db_session.add(admin)
    await db_session.flush()

    v1 = PricingConfig(version=1, is_active=False, reason="Old")
    v2 = PricingConfig(version=2, is_active=True, reason="Current", usd_to_vnd_rate=26000)
    db_session.add_all([v1, v2])
    await db_session.flush()

    repo = AdminRepository(session=db_session)
    active = await repo.get_active_pricing_config()
    assert active is not None
    assert active.version == 2
    assert active.usd_to_vnd_rate == 26000

    versions = await repo.list_pricing_configs()
    assert [cfg.version for cfg in versions] == [2, 1]

    now = datetime.now(UTC)
    await repo.append_audit_log(
        AdminAuditLog(
            admin_id=admin.id,
            action="SUSPEND_HOST",
            target_type="USER",
            target_id="host-1",
            reason="Fraud investigation",
            created_at=now - timedelta(hours=1),
        )
    )
    await repo.append_audit_log(
        AdminAuditLog(
            admin_id=admin.id,
            action="ADJUST_WALLET",
            target_type="WALLET",
            target_id="host-1",
            reason="Incident refund",
            created_at=now,
        )
    )
    await db_session.commit()

    rows, total = await repo.list_audit_logs(action="SUSPEND_HOST")
    assert total == 1
    assert len(rows) == 1
    assert rows[0].target_id == "host-1"


async def test_admin_repository_financial_and_activity_aggregations(
    db_session: AsyncSession,
) -> None:
    now = datetime.now(UTC)
    start = now - timedelta(days=7)
    end = now + timedelta(minutes=1)

    host1 = User(id="host-agg-1", email="h1@example.com", role="HOST", status="ACTIVE")
    host2 = User(id="host-agg-2", email="h2@example.com", role="HOST", status="ACTIVE")
    suspended = User(id="host-susp", email="hs@example.com", role="HOST", status="SUSPENDED")
    admin = User(id="adm-agg", email="adm-agg@example.com", role="ADMIN", status="ACTIVE")
    db_session.add_all([host1, host2, suspended, admin])
    await db_session.flush()

    room = Room(
        id="rm-agg-1",
        host_id=host1.id,
        room_code="RMAGG1",
        title="Agg Room",
        source_language="en-US",
        target_languages=["vi-VN"],
        host_token_hash="hash-agg-1",
        status="ACTIVE",
        created_at=now - timedelta(hours=2),
        started_at=now - timedelta(hours=1),
    )
    db_session.add(room)
    await db_session.flush()

    db_session.add(
        UsageLedger(
            room_id=room.id,
            interval_index=0,
            start_time=now - timedelta(seconds=15),
            end_time=now,
            duration_seconds=Decimal("15.00"),
            audio_seconds=Decimal("10.00"),
            stt_cost=Decimal("0.004000"),
            mt_cost=Decimal("0.001500"),
            tts_cost=Decimal("0.002000"),
            fanout_cost=Decimal("0.000500"),
            total_cost=Decimal("0.008000"),
            credits_deducted=Decimal("1.20"),
            created_at=now - timedelta(minutes=5),
        )
    )
    db_session.add(
        RoomTranscript(
            room_id=room.id,
            summary_status="READY",
            summary_cost_usd=Decimal("0.0125"),
            updated_at=now - timedelta(minutes=3),
        )
    )
    db_session.add(
        CreditLedger(
            host_id=host2.id,
            event_type="AI_SUMMARY",
            reference_id="rm-old",
            description="Summary charge",
            credits_delta=Decimal("-15.00"),
            bucket_breakdown={"plan": 15.0},
            balance_after=Decimal("100.00"),
            created_at=now - timedelta(minutes=10),
        )
    )
    db_session.add(
        PaymentTransaction(
            host_id=host1.id,
            transaction_id="tx-ok",
            type="TOP_UP",
            provider="STRIPE",
            amount=Decimal("1000.0000"),
            credits_granted=Decimal("1000.00"),
            status="SUCCEEDED",
            metadata_json={"amountUsd": "10.00"},
            completed_at=now - timedelta(minutes=2),
        )
    )
    db_session.add(
        PaymentTransaction(
            host_id=host1.id,
            transaction_id="tx-pending",
            type="TOP_UP",
            provider="STRIPE",
            amount=Decimal("1000.0000"),
            credits_granted=Decimal("1000.00"),
            status="PENDING",
            metadata_json={"amountUsd": "10.00"},
        )
    )
    await db_session.commit()

    repo = AdminRepository(session=db_session)
    txs = await repo.list_succeeded_payment_transactions(start, end)
    assert [tx.transaction_id for tx in txs] == ["tx-ok"]

    cogs = await repo.aggregate_usage_cogs(start, end)
    assert cogs == {
        "stt": Decimal("0.004000"),
        "mt": Decimal("0.001500"),
        "tts": Decimal("0.002000"),
        "fanout": Decimal("0.000500"),
    }
    assert await repo.sum_summary_cogs(start, end) == Decimal("0.0125")
    assert await repo.count_active_hosts_since(now - timedelta(days=1), end) == 2
    assert await repo.count_total_active_hosts() == 2

    # SQL credit_ledger aggregation & purged summary COGS retention:
    # finish_summary sets summary_completed_at; later scrub & updated_at bump must keep COGS
    # in its original period even after summary_status becomes DELETED.
    from app.repositories.room_repository import RoomRepository

    room_repo = RoomRepository(session=db_session)
    transcript = await room_repo.get_transcript_by_room_id(room.id)
    assert transcript is not None
    await room_repo.finish_summary(
        transcript,
        s3_key="transcripts/rm-agg-1/summary/g1.json",
        cost_usd=Decimal("0.0125"),
    )
    await room_repo.scrub_transcripts_by_room_ids([room.id])
    await db_session.commit()

    assert await repo.sum_summary_cogs(start, end) == Decimal("0.0125")
    grouped = await repo.aggregate_credit_ledger(start, end)
    assert grouped == [("AI_SUMMARY", False, Decimal("-15.00"))]


async def test_admin_repo_pricing_version_rollover_and_lock(db_session: AsyncSession) -> None:
    from app.models.admin import PricingConfig

    repo = AdminRepository(session=db_session)
    assert await repo.get_max_pricing_version() == 0

    await repo.lock_pricing_config_updates()
    v1 = await repo.create_pricing_config(
        PricingConfig(version=1, is_active=True, usd_to_vnd_rate=25500, reason="Seed")
    )
    assert v1.version == 1
    assert await repo.get_max_pricing_version() == 1

    await repo.deactivate_active_pricing_configs()
    v2 = await repo.create_pricing_config(
        PricingConfig(version=2, is_active=True, usd_to_vnd_rate=26000, reason="Rollover")
    )
    await db_session.commit()

    assert v2.version == 2
    active = await repo.get_active_pricing_config()
    assert active is not None and active.version == 2
    history = await repo.list_pricing_configs()
    assert [(h.version, h.is_active) for h in history] == [(2, True), (1, False)]
