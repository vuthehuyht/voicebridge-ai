"""Unit tests for AdminHostService (`app.services.admin_host_service`)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import AsyncMock

import fakeredis.aioredis
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import (
    AdminInvalidStatusTransitionException,
    AdminSelfActionForbiddenException,
    AdminTranscriptNotFailedException,
    ShareLinkNotFoundException,
    UserNotFoundException,
)
from app.models.admin import AdminAuditLog
from app.models.plan import CreditLedger, Plan, Subscription
from app.models.room import Room, RoomTranscript, TranscriptShareLink
from app.models.user import User, UserProfile
from app.models.wallet import Wallet
from app.repositories.admin_host_repository import AdminHostRepository
from app.repositories.admin_repository import AdminRepository
from app.repositories.plan_repository import PlanRepository
from app.repositories.room_repository import RoomRepository
from app.repositories.wallet_repository import WalletRepository
from app.schemas.requests.admin_hosts import (
    AdminHostStatusRequest,
    AdminHostSubscriptionRequest,
    AdminWalletAdjustRequest,
)
from app.services import token_blocklist
from app.services.admin_audit_service import AdminAuditService
from app.services.admin_host_service import AdminHostService
from app.services.entitlement_guard import EntitlementGuard
from app.services.wallet_service import WalletService


def _build_service(
    db_session: AsyncSession,
    redis_client: fakeredis.aioredis.FakeRedis,
    *,
    room_service: AsyncMock | None = None,
) -> AdminHostService:
    plan_repo = PlanRepository(session=db_session)
    wallet_repo = WalletRepository(session=db_session)
    entitlement_guard = EntitlementGuard(plan_repo=plan_repo, redis_client=redis_client)
    wallet_service = WalletService(
        wallet_repo=wallet_repo,
        plan_repo=plan_repo,
        entitlement_guard=entitlement_guard,
        redis_client=redis_client,
    )
    return AdminHostService(
        host_repo=AdminHostRepository(session=db_session),
        plan_repo=plan_repo,
        wallet_repo=wallet_repo,
        room_repo=RoomRepository(session=db_session),
        wallet_service=wallet_service,
        entitlement_guard=entitlement_guard,
        room_service=room_service or AsyncMock(),
        audit_service=AdminAuditService(admin_repo=AdminRepository(session=db_session)),
        redis_client=redis_client,
    )


async def test_host_status_suspend_guards_revokes_and_ends_rooms(
    db_session: AsyncSession,
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    room_service = AsyncMock()
    service = _build_service(db_session, redis, room_service=room_service)

    admin = User(id="adm-1", email="adm@example.com", role="ADMIN", status="ACTIVE")
    host = User(id="hst-1", email="hst@example.com", role="HOST", status="ACTIVE")
    deleted = User(id="hst-del", email="del@example.com", role="HOST", status="DELETED")
    db_session.add_all([admin, host, deleted])
    await db_session.flush()
    db_session.add(
        Room(
            id="rm-live-1",
            host_id=host.id,
            room_code="RMLV1",
            title="Live",
            mode="BROADCAST",
            source_language="en-US",
            target_languages=["vi-VN"],
            status="ACTIVE",
            host_token_hash="tok-live-1",
        )
    )
    await db_session.commit()

    # Self-suspend blocked
    with pytest.raises(AdminSelfActionForbiddenException):
        await service.update_host_status(
            admin=admin,
            host_id=admin.id,
            payload=AdminHostStatusRequest(status="SUSPENDED", reason="Self test"),
            ip_address="1.2.3.4",
        )

    # Deleted account can still be inspected in 360° view, but status update is blocked
    deleted_detail = await service.get_host_360(deleted.id)
    assert deleted_detail.status == "DELETED"

    with pytest.raises(AdminInvalidStatusTransitionException, match="change status"):
        await service.update_host_status(
            admin=admin,
            host_id=deleted.id,
            payload=AdminHostStatusRequest(status="ACTIVE", reason="Restore test"),
            ip_address="1.2.3.4",
        )

    # Missing user -> 404
    with pytest.raises(UserNotFoundException):
        await service.get_host_360("nonexistent-host")

    # Suspend host -> revokes Redis token blocklist + ends open room + writes audit log
    resp = await service.update_host_status(
        admin=admin,
        host_id=host.id,
        payload=AdminHostStatusRequest(status="SUSPENDED", reason="Abuse detected"),
        ip_address="1.2.3.4",
    )
    assert resp.status == "SUSPENDED"
    assert resp.ended_room_ids == ["rm-live-1"]
    assert (
        await token_blocklist.is_revoked(redis, token="dummy-tok", subject=host.id, issued_at=0)
        is True
    )
    room_service.transition_state.assert_awaited_once()

    logs = (await db_session.execute(select(AdminAuditLog))).scalars().all()
    assert len(logs) == 1
    assert logs[0].action == "HOST_STATUS_UPDATE"
    assert logs[0].reason == "Abuse detected"


async def test_assign_subscription_and_adjust_wallet_buckets(
    db_session: AsyncSession,
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    service = _build_service(db_session, redis)

    admin = User(id="adm-2", email="adm2@example.com", role="ADMIN", status="ACTIVE")
    host = User(id="hst-2", email="hst2@example.com", role="HOST", status="ACTIVE")
    ent_plan = (
        await db_session.execute(select(Plan).where(Plan.code == "ENTERPRISE"))
    ).scalar_one_or_none()
    if ent_plan is None:
        ent_plan = Plan(
            code="ENTERPRISE",
            name="Enterprise",
            price_usd=Decimal("499.00"),
            monthly_credits=Decimal("2500.00"),
            topup_bonus_pct=15,
            entitlements={"maxConcurrentListeners": 1000},
            is_active=True,
            sort_order=4,
        )
        db_session.add(ent_plan)
    db_session.add_all([admin, host])
    await db_session.flush()
    db_session.add_all(
        [
            UserProfile(user_id=host.id, full_name="Host Two"),
            Wallet(host_id=host.id, topup_credits=Decimal("100.00")),
        ]
    )
    await db_session.commit()

    # Seed entitlement cache key to verify invalidation
    await redis.set(f"host:{host.id}:entitlements", "{}")

    sub_resp = await service.assign_subscription(
        admin=admin,
        host_id=host.id,
        payload=AdminHostSubscriptionRequest(
            planCode="ENTERPRISE",
            durationDays=90,
            grantMonthlyCredits=True,
            reason="Signed B2B contract #12",
        ),
        ip_address="10.0.0.1",
    )
    assert sub_resp.plan_code == "ENTERPRISE"
    assert sub_resp.payment_provider == "MANUAL_B2B"
    expected_monthly = float(ent_plan.monthly_credits)
    assert sub_resp.credits_granted == expected_monthly
    assert await redis.get(f"host:{host.id}:entitlements") is None

    # Positive PROMO adjust + negative PLAN adjust
    credit_resp = await service.adjust_wallet(
        admin=admin,
        host_id=host.id,
        payload=AdminWalletAdjustRequest(
            bucket="PROMO",
            creditsDelta=Decimal("300.00"),
            expiresDays=15,
            reason="Goodwill SLA credit",
        ),
        ip_address="10.0.0.1",
    )
    assert credit_resp.promo_credits == 300.0
    assert credit_resp.total_credits == expected_monthly + 400.0

    debit_resp = await service.adjust_wallet(
        admin=admin,
        host_id=host.id,
        payload=AdminWalletAdjustRequest(
            bucket="PLAN",
            creditsDelta=Decimal("-500.00"),
            reason="Revert duplicate grant",
        ),
        ip_address="10.0.0.1",
    )
    assert debit_resp.plan_credits == expected_monthly - 500.0
    assert debit_resp.total_credits == expected_monthly - 100.0

    ledgers = (await db_session.execute(select(CreditLedger))).scalars().all()
    assert len(ledgers) == 3
    assert all(row.event_type == "ADMIN_ADJUSTMENT" for row in ledgers)
    assert len(credit_resp.ledger_id) == 36
    assert len(debit_resp.ledger_id) == 36

    by_id = {str(row.id): row for row in ledgers}
    assert "+300.00 PROMO" in by_id[credit_resp.ledger_id].description
    assert by_id[credit_resp.ledger_id].bucket_breakdown["promo"] == "300.00"
    assert "-500.00 PLAN" in by_id[debit_resp.ledger_id].description
    assert by_id[debit_resp.ledger_id].bucket_breakdown["plan"] == "-500.00"

    sub_row = (
        await db_session.execute(select(Subscription).where(Subscription.host_id == host.id))
    ).scalar_one()
    assert sub_row.payment_provider == "MANUAL_B2B"
    assert sub_row.external_subscription_id is None

    deleted = User(id="hst-del-2", email="del2@example.com", role="HOST", status="DELETED")
    db_session.add(deleted)
    await db_session.flush()
    db_session.add(Wallet(host_id=deleted.id))
    await db_session.commit()

    with pytest.raises(AdminInvalidStatusTransitionException):
        await service.assign_subscription(
            admin=admin,
            host_id=deleted.id,
            payload=AdminHostSubscriptionRequest(
                planCode="ENTERPRISE",
                durationDays=30,
                reason="Should fail",
            ),
            ip_address="10.0.0.1",
        )

    with pytest.raises(AdminInvalidStatusTransitionException):
        await service.adjust_wallet(
            admin=admin,
            host_id=deleted.id,
            payload=AdminWalletAdjustRequest(
                bucket="TOPUP",
                creditsDelta=Decimal("10.00"),
                reason="Should fail",
            ),
            ip_address="10.0.0.1",
        )


async def test_retry_export_and_revoke_share_link(db_session: AsyncSession) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    service = _build_service(db_session, redis)
    now = datetime.now(UTC)

    admin = User(id="adm-3", email="adm3@example.com", role="ADMIN", status="ACTIVE")
    host = User(id="hst-3", email="hst3@example.com", role="HOST", status="ACTIVE")
    db_session.add_all([admin, host])
    await db_session.flush()

    room = Room(
        id="rm-rescue-1",
        host_id=host.id,
        room_code="RMRSC1",
        title="Rescue Room",
        mode="BROADCAST",
        source_language="en-US",
        target_languages=["vi-VN"],
        status="ENDED",
        host_token_hash="tok-rescue-1",
    )
    db_session.add(room)
    await db_session.flush()

    transcript = RoomTranscript(
        room_id=room.id,
        export_status="FAILED",
        export_attempts=3,
        export_error="Transient S3 503",
    )
    link = TranscriptShareLink(
        room_id=room.id,
        created_by=host.id,
        token_hash="b" * 64,
        token_hint="xyz98765",
        expires_at=now + timedelta(days=3),
    )
    db_session.add_all([transcript, link])
    await db_session.commit()

    retry_resp = await service.retry_room_export(
        admin=admin,
        room_id=room.id,
        reason="S3 recovered",
        ip_address="127.0.0.1",
    )
    assert retry_resp.export_status == "PENDING"

    # Retrying when not FAILED raises 409
    with pytest.raises(AdminTranscriptNotFailedException):
        await service.retry_room_export(
            admin=admin,
            room_id=room.id,
            reason="Second try",
            ip_address="127.0.0.1",
        )

    with pytest.raises(ShareLinkNotFoundException):
        await service.revoke_share_link(
            admin=admin,
            link_id="not-a-uuid",
            reason="Invalid UUID",
            ip_address="127.0.0.1",
        )

    revoke_resp = await service.revoke_share_link(
        admin=admin,
        link_id=str(link.id),
        reason="Link leaked publicly",
        ip_address="127.0.0.1",
    )
    assert revoke_resp.link_id == str(link.id)
    assert revoke_resp.revoked_at is not None
