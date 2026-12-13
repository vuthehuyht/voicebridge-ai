"""Unit tests for AdminAntiAbuseService (`app.services.admin_anti_abuse_service`)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import fakeredis.aioredis
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundException, ValidationException
from app.models.admin import AdminAuditLog
from app.models.user import DeletedAccountRecord, User
from app.repositories.admin_host_repository import AdminHostRepository
from app.repositories.admin_repository import AdminRepository
from app.repositories.user_repository import hash_email
from app.schemas.requests.admin_hosts import AdminAntiAbuseDomainsRequest
from app.services.admin_anti_abuse_service import AdminAntiAbuseService
from app.services.admin_audit_service import AdminAuditService
from app.utils.time import ensure_utc


def _build_service(
    db_session: AsyncSession,
    redis_client: fakeredis.aioredis.FakeRedis,
) -> AdminAntiAbuseService:
    return AdminAntiAbuseService(
        host_repo=AdminHostRepository(session=db_session),
        audit_service=AdminAuditService(admin_repo=AdminRepository(session=db_session)),
        redis_client=redis_client,
    )


async def test_manage_disposable_domains_and_rate_limits(db_session: AsyncSession) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    service = _build_service(db_session, redis)
    admin = User(id="adm-aa-1", email="admaa@example.com", role="ADMIN", status="ACTIVE")
    db_session.add(admin)
    await db_session.commit()

    # Invalid domain rejected
    with pytest.raises(ValidationException):
        await service.update_domains(
            admin=admin,
            payload=AdminAntiAbuseDomainsRequest(addDomains=["notadomain"], reason="Test bad"),
            ip_address="127.0.0.1",
        )

    updated = await service.update_domains(
        admin=admin,
        payload=AdminAntiAbuseDomainsRequest(
            addDomains=["@BurnerMail.ORG", "spam.example"],
            reason="Block new spam domains",
        ),
        ip_address="127.0.0.1",
    )
    assert "burnermail.org" in updated.custom_domains
    assert "spam.example" in updated.custom_domains
    assert "mailinator.com" in updated.builtin_domains

    removed = await service.update_domains(
        admin=admin,
        payload=AdminAntiAbuseDomainsRequest(
            removeDomains=["spam.example"],
            reason="False positive domain",
        ),
        ip_address="127.0.0.1",
    )
    assert removed.custom_domains == ["burnermail.org"]

    # Seed IP rate-limit bucket
    await redis.zadd("anti_abuse:register_ip:203.0.113.10", {"m1": 1.0, "m2": 2.0})
    await redis.expire("anti_abuse:register_ip:203.0.113.10", 3600)

    ips = await service.list_rate_limited_ips()
    assert len(ips.items) == 1
    assert ips.items[0].ip == "203.0.113.10"
    assert ips.items[0].attempts == 2

    with pytest.raises(ValidationException):
        await service.clear_rate_limited_ip(
            admin=admin,
            target_ip="invalid-ip",
            reason="Test invalid IP",
            ip_address="127.0.0.1",
        )

    await service.clear_rate_limited_ip(
        admin=admin,
        target_ip="203.0.113.10",
        reason="Corporate NAT false positive",
        ip_address="127.0.0.1",
    )
    assert (await service.list_rate_limited_ips()).items == []


async def test_list_and_clear_deleted_cooldowns(db_session: AsyncSession) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    service = _build_service(db_session, redis)
    now = datetime.now(UTC)

    admin = User(id="adm-aa-2", email="admaa2@example.com", role="ADMIN", status="ACTIVE")
    rec = DeletedAccountRecord(
        email_hash=hash_email("oops@example.com"),
        deleted_at=now - timedelta(days=1),
        re_register_allowed_at=now + timedelta(days=6),
        deletion_count=1,
    )
    db_session.add_all([admin, rec])
    await db_session.commit()

    listed = await service.list_deleted_cooldowns(email="oops@example.com")
    assert listed.total == 1
    assert listed.items[0].is_active is True

    with pytest.raises(NotFoundException):
        await service.clear_deleted_cooldown(
            admin=admin,
            record_id="not-a-uuid",
            reason="Missing",
            ip_address="127.0.0.1",
        )

    await service.clear_deleted_cooldown(
        admin=admin,
        record_id=str(rec.id),
        reason="User deleted account by mistake",
        ip_address="127.0.0.1",
    )

    refreshed = await db_session.get(DeletedAccountRecord, rec.id)
    assert refreshed is not None
    assert ensure_utc(refreshed.re_register_allowed_at) <= datetime.now(UTC)

    logs = (await db_session.execute(select(AdminAuditLog))).scalars().all()
    assert len(logs) == 1
    assert logs[0].action == "ANTI_ABUSE_COOLDOWN_CLEAR"


async def test_clear_rate_limited_ip_unnormalized_ipv6_avoids_crossslot(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    await redis.set("auth:register_ip:2001:db8::1", "3")
    await redis.set("auth:register_ip:2001:0db8::1", "1")
    service = _build_service(db_session, redis)

    admin = User(id="adm-aa-3", email="admaa3@example.com", role="ADMIN", status="ACTIVE")
    db_session.add(admin)
    await db_session.commit()

    exists_calls: list[tuple[str, ...]] = []
    delete_calls: list[tuple[str, ...]] = []
    orig_exists = redis.exists
    orig_delete = redis.delete

    async def spy_exists(*keys: str) -> int:
        exists_calls.append(keys)
        return int(await orig_exists(*keys))

    async def spy_delete(*keys: str) -> int:
        delete_calls.append(keys)
        return int(await orig_delete(*keys))

    monkeypatch.setattr(redis, "exists", spy_exists)
    monkeypatch.setattr(redis, "delete", spy_delete)

    await service.clear_rate_limited_ip(
        admin=admin,
        target_ip="2001:0db8::1",
        reason="Cluster single-key delete check",
        ip_address="127.0.0.1",
    )

    assert len(exists_calls) == 2
    assert all(len(call) == 1 for call in exists_calls)
    assert len(delete_calls) == 2
    assert all(len(call) == 1 for call in delete_calls)
    assert (await service.list_rate_limited_ips()).items == []
