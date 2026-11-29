"""SES Notification Matrix Service (8 Business Events) with Redis Deduplication.

Handles transactional email rendering and idempotent delivery for:
1. AUTH_OTP_OR_RESET
2. PAYMENT_SUCCEEDED
3. VIETQR_RENEWAL_REMINDER (T-7 / T-3 / T-1)
4. STRIPE_PAST_DUE (3-day Grace Period)
5. AUTO_TOPUP_FAILED
6. PROMO_EXPIRING_SOON (T-3)
7. TRANSCRIPT_READY
8. AI_SUMMARY_READY
"""

import logging
from enum import StrEnum
from typing import Any

import redis.asyncio as aioredis
from redis.exceptions import RedisError

from app.core.config import get_settings
from app.integrations.ses import SesClient, get_ses_client
from app.services import email_templates

logger = logging.getLogger(__name__)


class NotificationEvent(StrEnum):
    """Canonical 8 notification events defined in DOC-01-BRD Section 6.5."""

    AUTH_OTP_OR_RESET = "AUTH_OTP_OR_RESET"
    PAYMENT_SUCCEEDED = "PAYMENT_SUCCEEDED"
    VIETQR_RENEWAL_REMINDER = "VIETQR_RENEWAL_REMINDER"
    STRIPE_PAST_DUE = "STRIPE_PAST_DUE"
    AUTO_TOPUP_FAILED = "AUTO_TOPUP_FAILED"
    PROMO_EXPIRING_SOON = "PROMO_EXPIRING_SOON"
    TRANSCRIPT_READY = "TRANSCRIPT_READY"
    AI_SUMMARY_READY = "AI_SUMMARY_READY"


def _sanitize_header(value: str) -> str:
    """Strip CR/LF characters to prevent email header injection in subject lines."""
    return value.replace("\r", " ").replace("\n", " ").strip()


def _render_template(
    event: NotificationEvent, context: dict[str, Any], app_url: str = ""
) -> tuple[str, str, str]:
    """Render (subject, html_body, text_body) from the event's Jinja2 email template."""
    raw = {k: ("" if v is None else str(v)) for k, v in context.items()}
    rendered = email_templates.render_email(event.value, raw, app_url)
    return _sanitize_header(rendered.subject), rendered.html_body, rendered.text_body


class NotificationService:
    """Dispatches transactional notifications via SES with optional Redis deduplication."""

    def __init__(
        self,
        ses_client: SesClient | None = None,
        redis_client: aioredis.Redis | None = None,
        app_url: str | None = None,
    ) -> None:
        self._ses_override = ses_client
        self.redis = redis_client
        # Base for CTA links (billing/dashboard); the same origin Stripe redirects to.
        self._app_url = app_url

    def _ses(self) -> SesClient:
        return self._ses_override or get_ses_client()

    async def send(
        self,
        event: NotificationEvent,
        to_email: str,
        context: dict[str, Any] | None = None,
        *,
        dedup_key: str | None = None,
        dedup_ttl_seconds: int = 86400,
    ) -> bool:
        """Send an email notification; returns False if skipped by Redis deduplication."""
        redis_dedup_key = f"notif:sent:{dedup_key}" if dedup_key else None

        if redis_dedup_key is not None and self.redis is not None:
            try:
                acquired = await self.redis.set(
                    redis_dedup_key, "1", ex=dedup_ttl_seconds, nx=True
                )
                if not acquired:
                    return False
            except RedisError as exc:
                logger.warning("Notification dedup check failed for %s: %s", redis_dedup_key, exc)

        clean_to_email = _sanitize_header(to_email)
        app_url = (
            self._app_url
            if self._app_url is not None
            else get_settings().stripe.frontend_base_url
        )
        subject, html_body, text_body = _render_template(event, context or {}, app_url)
        try:
            await self._ses().send_email(
                to_email=clean_to_email,
                subject=subject,
                html_body=html_body,
                text_body=text_body,
            )
        except Exception:
            # Release the dedup lock so a subsequent sweep or retry can attempt delivery again.
            if redis_dedup_key is not None and self.redis is not None:
                try:
                    await self.redis.delete(redis_dedup_key)
                except RedisError as redis_exc:
                    logger.warning(
                        "Failed to clear notification dedup key %s: %s",
                        redis_dedup_key,
                        redis_exc,
                    )
            raise

        return True
