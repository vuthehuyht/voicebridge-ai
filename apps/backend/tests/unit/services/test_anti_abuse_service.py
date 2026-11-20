"""Unit tests for AntiAbuseService (app.services.anti_abuse_service)."""

import fakeredis.aioredis
import pytest

from app.core.exceptions import TooManyRequestsException, ValidationException
from app.services.anti_abuse_service import DISPOSABLE_DOMAINS_REDIS_KEY, AntiAbuseService


async def test_anti_abuse_blocks_builtin_and_redis_disposable_domains() -> None:
    fake_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    service = AntiAbuseService(redis_client=fake_redis)

    # Built-in disposable domain blocked
    with pytest.raises(ValidationException) as exc_builtin:
        await service.check_email_allowed("spammer@mailinator.com")
    assert exc_builtin.value.error_code == "DISPOSABLE_EMAIL_BLOCKED"

    # Dynamic Redis-managed domain blocked
    await fake_redis.sadd(DISPOSABLE_DOMAINS_REDIS_KEY, "custom-burner.xyz")
    with pytest.raises(ValidationException) as exc_dynamic:
        await service.check_email_allowed("user@custom-burner.xyz")
    assert exc_dynamic.value.error_code == "DISPOSABLE_EMAIL_BLOCKED"

    # Legitimate domain allowed
    await service.check_email_allowed("founder@company.vn")
    await fake_redis.aclose()


async def test_anti_abuse_ip_rate_limit_and_slot_release() -> None:
    fake_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    service = AntiAbuseService(
        redis_client=fake_redis,
        max_attempts_per_ip=2,
        window_seconds=3600,
    )

    slot1 = await service.acquire_register_ip_slot("203.0.113.10")
    slot2 = await service.acquire_register_ip_slot("203.0.113.10")
    assert slot1 is not None and slot2 is not None

    with pytest.raises(TooManyRequestsException) as exc:
        await service.acquire_register_ip_slot("203.0.113.10")
    assert isinstance(exc.value.details, dict)
    assert exc.value.details["retryAfter"] >= 1

    # Releasing one slot frees capacity again
    await service.release_register_ip_slot("203.0.113.10", slot2)
    slot3 = await service.acquire_register_ip_slot("203.0.113.10")
    assert slot3 is not None
    await fake_redis.aclose()


async def test_anti_abuse_redis_outage_behavior() -> None:
    from unittest.mock import AsyncMock, MagicMock

    from redis.exceptions import ConnectionError as RedisConnectionError

    from app.core.exceptions import ServiceUnavailableException

    broken_redis = AsyncMock()
    broken_redis.sismember.side_effect = RedisConnectionError("Redis down")
    broken_redis.pipeline = MagicMock(side_effect=RedisConnectionError("Redis down"))

    service = AntiAbuseService(redis_client=broken_redis)

    # Email domain check degrades gracefully to built-in list when Redis is down
    await service.check_email_allowed("ok@company.vn")
    with pytest.raises(ValidationException):
        await service.check_email_allowed("spam@mailinator.com")

    # IP rate-limit fails closed with 503 when Redis is unreachable
    with pytest.raises(ServiceUnavailableException):
        await service.acquire_register_ip_slot("203.0.113.55")
