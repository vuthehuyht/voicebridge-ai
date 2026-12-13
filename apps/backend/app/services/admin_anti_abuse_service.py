"""Business logic for System Admin Anti-Abuse management (FR-605)."""

from __future__ import annotations

import ipaddress
import re
import uuid
from datetime import UTC, datetime

import redis.asyncio as aioredis

from app.core.config import get_settings
from app.core.exceptions import (
    DeletedAccountCooldownNotFoundException,
    ValidationException,
)
from app.models.user import User
from app.repositories.admin_host_repository import AdminHostRepository
from app.repositories.user_repository import hash_email
from app.schemas.requests.admin_hosts import AdminAntiAbuseDomainsRequest
from app.schemas.responses.admin_hosts import (
    AdminAntiAbuseDomainsResponse,
    AdminDeletedCooldownItem,
    AdminDeletedCooldownListResponse,
    AdminRateLimitIpItem,
    AdminRateLimitListResponse,
)
from app.services.admin_audit_service import AdminAuditService
from app.services.anti_abuse_service import (
    BUILTIN_DISPOSABLE_DOMAINS,
    DISPOSABLE_DOMAINS_REDIS_KEY,
)
from app.utils.time import ensure_utc

_DOMAIN_PATTERN = re.compile(
    r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$"
)
_REGISTER_IP_PREFIX = "anti_abuse:register_ip:"


class AdminAntiAbuseService:
    """Manage disposable email domains, IP rate-limit buckets, and deleted-account cooldowns."""

    def __init__(
        self,
        *,
        host_repo: AdminHostRepository,
        audit_service: AdminAuditService,
        redis_client: aioredis.Redis,
    ) -> None:
        self._host_repo = host_repo
        self._audit = audit_service
        self._redis = redis_client

    async def get_domains(self) -> AdminAntiAbuseDomainsResponse:
        """Return built-in immutable domains and Redis-managed custom domains."""
        raw_custom = await self._redis.smembers(DISPOSABLE_DOMAINS_REDIS_KEY)
        custom = sorted(
            item.decode() if isinstance(item, bytes) else str(item) for item in raw_custom
        )
        return AdminAntiAbuseDomainsResponse(
            builtin_domains=sorted(BUILTIN_DISPOSABLE_DOMAINS),
            custom_domains=custom,
        )

    async def update_domains(
        self,
        *,
        admin: User,
        payload: AdminAntiAbuseDomainsRequest,
        ip_address: str | None,
    ) -> AdminAntiAbuseDomainsResponse:
        """Add or remove custom disposable email domains in Redis and record audit log."""
        add_list = [self._normalize_domain(d) for d in payload.add_domains if d.strip()]
        remove_list = [self._normalize_domain(d) for d in payload.remove_domains if d.strip()]

        before = await self.get_domains()
        projected = (set(before.custom_domains) | set(add_list)) - set(remove_list)
        after_custom = sorted(projected)

        await self._audit.record(
            admin_id=admin.id,
            action="ANTI_ABUSE_DOMAINS_UPDATE",
            target_type="ANTI_ABUSE",
            target_id="disposable_domains",
            reason=payload.reason,
            before_state={"customDomains": before.custom_domains},
            after_state={
                "added": add_list,
                "removed": remove_list,
                "customDomains": after_custom,
            },
            ip_address=ip_address,
        )
        await self._host_repo.session.commit()

        # Mutate Redis only after PostgreSQL audit commit succeeds.
        if add_list:
            await self._redis.sadd(DISPOSABLE_DOMAINS_REDIS_KEY, *add_list)
        if remove_list:
            await self._redis.srem(DISPOSABLE_DOMAINS_REDIS_KEY, *remove_list)
        return AdminAntiAbuseDomainsResponse(
            builtin_domains=before.builtin_domains,
            custom_domains=after_custom,
        )

    async def list_rate_limited_ips(self) -> AdminRateLimitListResponse:
        """Inspect active FREE registration IP rate-limit ZSETs in Redis."""
        settings = get_settings()
        max_attempts = settings.anti_abuse.register_ip_max_attempts
        items: list[AdminRateLimitIpItem] = []

        async for raw_key in self._redis.scan_iter(match=f"{_REGISTER_IP_PREFIX}*"):
            key = raw_key.decode() if isinstance(raw_key, bytes) else str(raw_key)
            ip_part = key.removeprefix(_REGISTER_IP_PREFIX)
            attempts = int(await self._redis.zcard(key) or 0)
            ttl = int(await self._redis.ttl(key) or 0)
            if attempts > 0 and ttl > 0:
                items.append(
                    AdminRateLimitIpItem(
                        ip=ip_part,
                        attempts=attempts,
                        max_attempts=max_attempts,
                        ttl_seconds=ttl,
                    )
                )

        items.sort(key=lambda item: item.attempts, reverse=True)
        return AdminRateLimitListResponse(items=items)

    async def clear_rate_limited_ip(
        self,
        *,
        admin: User,
        target_ip: str,
        reason: str,
        ip_address: str | None,
    ) -> None:
        """Delete the Redis rate-limit key for a normalized IP and record audit log."""
        try:
            normalized = str(ipaddress.ip_address(target_ip.strip()))
        except ValueError as exc:
            raise ValidationException(
                "Invalid IP address format.",
                error_code="VALIDATION_ERROR",
            ) from exc

        raw_stripped = target_ip.strip()
        rate_key = f"{_REGISTER_IP_PREFIX}{normalized}"
        raw_key = f"{_REGISTER_IP_PREFIX}{raw_stripped}"
        keys_to_delete = [rate_key] if raw_key == rate_key else [rate_key, raw_key]
        existed = 0
        for key in keys_to_delete:
            existed += int(await self._redis.exists(key) or 0)

        await self._audit.record(
            admin_id=admin.id,
            action="ANTI_ABUSE_IP_UNBLOCK",
            target_type="IP_RATE_LIMIT",
            target_id=normalized,
            reason=reason,
            before_state={"existed": existed > 0},
            after_state={"cleared": True},
            ip_address=ip_address,
        )
        await self._host_repo.session.commit()

        # Delete Redis rate-limit keys one by one so Cluster mode never hits CROSSSLOT.
        for key in keys_to_delete:
            await self._redis.delete(key)

    async def list_deleted_cooldowns(
        self,
        *,
        email: str | None = None,
        active_only: bool = True,
        page: int = 1,
        page_size: int = 20,
    ) -> AdminDeletedCooldownListResponse:
        """List deleted account cooldown records, optionally filtered by hashed email."""
        now = datetime.now(UTC)
        cleaned_email = (email or "").strip().lower()
        email_hash = hash_email(cleaned_email) if cleaned_email else None

        records, total = await self._host_repo.list_deleted_cooldowns(
            email_hash=email_hash,
            active_only=active_only,
            now=now,
            skip=(page - 1) * page_size,
            limit=page_size,
        )
        items = [
            AdminDeletedCooldownItem(
                id=str(rec.id),
                email_hash=rec.email_hash,
                deleted_at=rec.deleted_at,
                re_register_allowed_at=rec.re_register_allowed_at,
                deletion_count=rec.deletion_count,
                is_active=ensure_utc(rec.re_register_allowed_at) > now,
            )
            for rec in records
        ]
        return AdminDeletedCooldownListResponse(
            items=items,
            total=total,
            page=page,
            page_size=page_size,
        )

    async def clear_deleted_cooldown(
        self,
        *,
        admin: User,
        record_id: str,
        reason: str,
        ip_address: str | None,
    ) -> None:
        """Expire a 7-day re-registration cooldown early while preserving welcome-bonus guard."""
        try:
            parsed_id = uuid.UUID(record_id)
        except ValueError as exc:
            raise DeletedAccountCooldownNotFoundException() from exc

        record = await self._host_repo.get_deleted_cooldown_by_id(parsed_id)
        if record is None:
            raise DeletedAccountCooldownNotFoundException()

        now = datetime.now(UTC)
        before_allowed = ensure_utc(record.re_register_allowed_at).isoformat()
        if ensure_utc(record.re_register_allowed_at) > now:
            record.re_register_allowed_at = now

        await self._audit.record(
            admin_id=admin.id,
            action="ANTI_ABUSE_COOLDOWN_CLEAR",
            target_type="DELETED_ACCOUNT_COOLDOWN",
            target_id=str(record.id),
            reason=reason,
            before_state={"reRegisterAllowedAt": before_allowed},
            after_state={
                "reRegisterAllowedAt": ensure_utc(record.re_register_allowed_at).isoformat(),
            },
            ip_address=ip_address,
        )
        await self._host_repo.session.commit()

    @staticmethod
    def _normalize_domain(raw: str) -> str:
        domain = raw.strip().lower().lstrip("@")
        if not _DOMAIN_PATTERN.match(domain):
            raise ValidationException(
                f"Invalid disposable domain format: {raw}",
                error_code="VALIDATION_ERROR",
            )
        return domain
