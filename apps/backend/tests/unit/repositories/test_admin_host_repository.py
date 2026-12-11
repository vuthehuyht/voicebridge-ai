"""Unit tests for AdminHostRepository (`app.repositories.admin_host_repository`)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.plan import Plan, Subscription
from app.models.room import Room, RoomTranscript, TranscriptShareLink
from app.models.user import DeletedAccountRecord, User, UserProfile
from app.models.wallet import PaymentTransaction, Wallet, WalletPromoGrant
from app.repositories.admin_host_repository import AdminHostRepository
from app.repositories.user_repository import hash_email


async def test_list_hosts_filters_and_360_queries(db_session: AsyncSession) -> None:
    repo = AdminHostRepository(session=db_session)
    now = datetime.now(UTC)

    pro_plan = (
        await db_session.execute(select(Plan).where(Plan.code == "PRO"))
    ).scalar_one_or_none()
    if pro_plan is None:
        pro_plan = Plan(
            code="PRO",
            name="Pro",
            price_usd=Decimal("29.00"),
            monthly_credits=Decimal("1000.00"),
            topup_bonus_pct=5,
            entitlements={},
            is_active=True,
            sort_order=2,
        )
        db_session.add(pro_plan)
    free_plan = (
        await db_session.execute(select(Plan).where(Plan.code == "FREE"))
    ).scalar_one_or_none()
    if free_plan is None:
        free_plan = Plan(
            code="FREE",
            name="Free",
            price_usd=Decimal("0.00"),
            monthly_credits=Decimal("0.00"),
            topup_bonus_pct=0,
            entitlements={},
            is_active=True,
            sort_order=1,
        )
        db_session.add(free_plan)
    await db_session.flush()

    u1 = User(id="host-360-1", email="alice@acme.io", role="HOST", status="ACTIVE")
    u2 = User(id="host-360-2", email="bob@beta.io", role="HOST", status="SUSPENDED")
    db_session.add_all([u1, u2])
    await db_session.flush()

    db_session.add_all(
        [
            UserProfile(user_id=u1.id, full_name="Alice Nguyen"),
            UserProfile(user_id=u2.id, full_name="Bob Tran"),
            Subscription(host_id=u1.id, plan_id=pro_plan.id, status="ACTIVE"),
            Subscription(host_id=u2.id, plan_id=free_plan.id, status="ACTIVE"),
            Wallet(host_id=u1.id, topup_credits=Decimal("500.00")),
            WalletPromoGrant(
                host_id=u1.id,
                initial_credits=Decimal("100.00"),
                remaining_credits=Decimal("50.00"),
                expires_at=now + timedelta(days=10),
            ),
            PaymentTransaction(
                host_id=u1.id,
                transaction_id="tx-360-1",
                type="TOPUP",
                provider="STRIPE",
                amount=Decimal("10.0000"),
                credits_granted=Decimal("500.00"),
                status="SUCCEEDED",
            ),
        ]
    )
    room_active = Room(
        id="rm-360-active",
        host_id=u1.id,
        room_code="R360A",
        title="Active Session",
        mode="BROADCAST",
        source_language="en-US",
        target_languages=["vi-VN"],
        status="ACTIVE",
        host_token_hash="tok-360-a",
    )
    room_ended = Room(
        id="rm-360-ended",
        host_id=u1.id,
        room_code="R360E",
        title="Ended Session",
        mode="BROADCAST",
        source_language="en-US",
        target_languages=["vi-VN"],
        status="ENDED",
        host_token_hash="tok-360-e",
    )
    db_session.add_all([room_active, room_ended])
    await db_session.flush()

    db_session.add(
        RoomTranscript(
            room_id=room_ended.id,
            export_status="FAILED",
            export_error="S3 timeout",
        )
    )
    link = TranscriptShareLink(
        room_id=room_ended.id,
        created_by=u1.id,
        token_hash="a" * 64,
        token_hint="abcd1234",
        expires_at=now + timedelta(days=7),
    )
    db_session.add(link)
    await db_session.flush()

    items, total = await repo.list_hosts(search="alice", plan_code="PRO", status="ACTIVE")
    assert total == 1
    assert items[0].id == u1.id

    items_sus, total_sus = await repo.list_hosts(status="SUSPENDED")
    assert total_sus == 1
    assert items_sus[0].id == u2.id

    loaded = await repo.get_host_360(u1.id)
    assert loaded is not None
    assert loaded.profile is not None and loaded.profile.full_name == "Alice Nguyen"
    assert len(await repo.list_host_promo_grants(u1.id)) == 1
    assert len(await repo.list_host_recent_transactions(u1.id)) == 1

    rooms = await repo.list_host_recent_rooms_with_details(u1.id)
    assert len(rooms) == 2
    open_rooms = await repo.list_host_open_rooms(u1.id)
    assert [r.id for r in open_rooms] == [room_active.id]

    fetched_link = await repo.get_share_link_by_id(link.id)
    assert fetched_link is not None
    assert fetched_link.token_hint == "abcd1234"


async def test_deleted_cooldown_queries(db_session: AsyncSession) -> None:
    repo = AdminHostRepository(session=db_session)
    now = datetime.now(UTC)

    active_rec = DeletedAccountRecord(
        email_hash=hash_email("gone@example.com"),
        deleted_at=now - timedelta(days=1),
        re_register_allowed_at=now + timedelta(days=6),
        deletion_count=1,
    )
    expired_rec = DeletedAccountRecord(
        email_hash=hash_email("old@example.com"),
        deleted_at=now - timedelta(days=20),
        re_register_allowed_at=now - timedelta(days=13),
        deletion_count=1,
    )
    db_session.add_all([active_rec, expired_rec])
    await db_session.flush()

    active_items, active_total = await repo.list_deleted_cooldowns(active_only=True, now=now)
    assert active_total == 1
    assert active_items[0].id == active_rec.id

    filtered_items, filtered_total = await repo.list_deleted_cooldowns(
        email_hash=hash_email("old@example.com"),
        active_only=False,
        now=now,
    )
    assert filtered_total == 1
    assert filtered_items[0].id == expired_rec.id
    assert (await repo.get_deleted_cooldown_by_id(active_rec.id)) is not None
