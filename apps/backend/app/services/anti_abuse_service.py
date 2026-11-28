"""Anti-Abuse Controls for FREE Account Registration (FR-101.4).

Blocks disposable email domains (built-in list + dynamic Redis Set override)
and enforces a per-IP sliding-window registration rate limit.
"""

import logging
import math
import time
import uuid

import redis.asyncio as aioredis
from redis.exceptions import RedisError

from app.core.config import get_settings
from app.core.exceptions import (
    ServiceUnavailableException,
    TooManyRequestsException,
    ValidationException,
)

logger = logging.getLogger(__name__)

DISPOSABLE_DOMAINS_REDIS_KEY = "anti_abuse:disposable_domains"

BUILTIN_DISPOSABLE_DOMAINS: frozenset[str] = frozenset(
    {
        "10minutemail.com",
        "10minutemail.net",
        "dispostable.com",
        "fakeinbox.com",
        "getnada.com",
        "grr.la",
        "guerrillamail.com",
        "guerrillamail.net",
        "guerrillamail.org",
        "guerrillamailblock.com",
        "maildrop.cc",
        "mailinator.com",
        "mailnesia.com",
        "mintemail.com",
        "mohmal.com",
        "sharklasers.com",
        "spam4.me",
        "temp-mail.org",
        "tempmail.com",
        "tempmailo.com",
        "throwawaymail.com",
        "trashmail.com",
        "yopmail.com",
        "yopmail.fr",
        "yopmail.net",
    }
)


class AntiAbuseService:
    """Guards FREE registration against disposable email abuse and IP farming."""

    def __init__(
        self,
        redis_client: aioredis.Redis | None = None,
        *,
        max_attempts_per_ip: int | None = None,
        window_seconds: int | None = None,
    ) -> None:
        settings = get_settings()
        self.redis = redis_client
        self.max_attempts_per_ip = (
            max_attempts_per_ip
            if max_attempts_per_ip is not None
            else settings.anti_abuse.register_ip_max_attempts
        )
        self.window_seconds = (
            window_seconds
            if window_seconds is not None
            else settings.anti_abuse.register_ip_window_seconds
        )

    @staticmethod
    def _extract_domain(email: str) -> str:
        parts = email.strip().lower().rsplit("@", 1)
        return parts[1] if len(parts) == 2 else ""

    @staticmethod
    def _domain_candidates(domain: str) -> list[str]:
        """Return exact domain and parent domains to catch subdomains like sub.mailinator.com."""
        labels = [label for label in domain.split(".") if label]
        if len(labels) < 2:
            return [domain] if domain else []
        return [".".join(labels[i:]) for i in range(len(labels) - 1)]

    async def check_email_allowed(self, email: str) -> None:
        """Reject emails from built-in or Redis-managed disposable email domains."""
        domain = self._extract_domain(email)
        if not domain:
            return

        candidates = self._domain_candidates(domain)
        if any(candidate in BUILTIN_DISPOSABLE_DOMAINS for candidate in candidates):
            raise ValidationException(
                "Disposable email addresses are not permitted for registration.",
                error_code="DISPOSABLE_EMAIL_BLOCKED",
                details={"domain": domain},
            )

        if self.redis is not None:
            try:
                for candidate in candidates:
                    is_blocked = await self.redis.sismember(DISPOSABLE_DOMAINS_REDIS_KEY, candidate)
                    if is_blocked:
                        raise ValidationException(
                            "Disposable email addresses are not permitted for registration.",
                            error_code="DISPOSABLE_EMAIL_BLOCKED",
                            details={"domain": domain},
                        )
            except RedisError as exc:
                # Fall back to built-in blocklist if Redis is momentarily unavailable.
                logger.warning("Failed to query Redis disposable domain blocklist: %s", exc)

    async def acquire_register_ip_slot(self, client_ip: str | None) -> str | None:
        """Record a registration attempt for client_ip using a Redis sliding window."""
        if not client_ip or self.redis is None:
            return None

        normalized_ip = client_ip.strip()
        if not normalized_ip:
            return None

        rate_key = f"anti_abuse:register_ip:{normalized_ip}"
        now = time.time()
        window_start = now - self.window_seconds
        member = f"{now:.6f}:{uuid.uuid4().hex}"

        try:
            async with self.redis.pipeline(transaction=True) as pipe:
                pipe.zremrangebyscore(rate_key, "-inf", window_start)
                pipe.zadd(rate_key, {member: now})
                pipe.zcard(rate_key)
                pipe.zrange(rate_key, 0, 0, withscores=True)
                pipe.expire(rate_key, self.window_seconds)
                _, _, attempt_count, oldest_entries, _ = await pipe.execute()

            if int(attempt_count) > self.max_attempts_per_ip:
                await self.redis.zrem(rate_key, member)
                if oldest_entries:
                    oldest_ts = float(oldest_entries[0][1])
                    retry_after = min(
                        self.window_seconds,
                        max(1, math.ceil(oldest_ts + self.window_seconds - now)),
                    )
                else:
                    retry_after = self.window_seconds
                raise TooManyRequestsException(
                    "Too many registration attempts from this IP address. "
                    f"Please try again in {retry_after} seconds.",
                    details={"retryAfter": retry_after},
                )
        except RedisError as exc:
            raise ServiceUnavailableException(
                "Rate limit store is temporarily unavailable"
            ) from exc

        return member

    async def release_register_ip_slot(self, client_ip: str | None, member: str | None) -> None:
        """Roll back an acquired IP registration slot if downstream sign-up fails."""
        if not client_ip or not member or self.redis is None:
            return
        rate_key = f"anti_abuse:register_ip:{client_ip.strip()}"
        try:
            await self.redis.zrem(rate_key, member)
        except RedisError as exc:
            logger.warning("Failed to roll back register IP rate-limit slot: %s", exc)
