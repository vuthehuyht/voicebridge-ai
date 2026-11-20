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

import html
import logging
from enum import StrEnum
from typing import Any

import redis.asyncio as aioredis
from redis.exceptions import RedisError

from app.integrations.ses import SesClient, get_ses_client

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


def _render_template(event: NotificationEvent, context: dict[str, Any]) -> tuple[str, str, str]:
    """Render (subject, html_body, text_body), escaping HTML only for the HTML body."""
    raw = {k: ("" if v is None else str(v)) for k, v in context.items()}

    if event == NotificationEvent.AUTH_OTP_OR_RESET:
        code = raw.get("otpCode", "")
        subject = "Your verification code"
        text = f"Your verification code is: {code}. Do not share this code with anyone."
    elif event == NotificationEvent.PAYMENT_SUCCEEDED:
        item = raw.get("itemName", "Credit Purchase")
        credits = raw.get("creditsGranted", "0")
        receipt_url = raw.get("receiptUrl", "").strip()
        subject = f"Payment confirmed: {item}"
        receipt_suffix = f" Receipt: {receipt_url}" if receipt_url else ""
        text = f"Your payment for {item} succeeded (+{credits} Cr).{receipt_suffix}"
    elif event == NotificationEvent.VIETQR_RENEWAL_REMINDER:
        plan_name = raw.get("planName", "Subscription")
        days_left = raw.get("daysLeft", "1")
        period_end = raw.get("periodEnd", "")
        subject = f"Renewal reminder: {plan_name} expires in {days_left} day(s)"
        text = (
            f"Your VietQR {plan_name} plan will expire in {days_left} day(s) ({period_end}). "
            "Renew now to keep your plan benefits and monthly credits."
        )
    elif event == NotificationEvent.STRIPE_PAST_DUE:
        plan_name = raw.get("planName", "Subscription")
        grace_days = raw.get("graceDays", "3")
        subject = f"Action required: {plan_name} payment failed"
        text = (
            f"We could not renew your {plan_name} plan. Your benefits remain active for "
            f"{grace_days} days while we retry payment. Please update your card."
        )
    elif event == NotificationEvent.AUTO_TOPUP_FAILED:
        pack_code = raw.get("packCode", "PACK_S")
        subject = f"Auto Top-up failed for {pack_code}"
        text = (
            f"Automatic charge for {pack_code} failed and Auto Top-up has been paused. "
            "Please check your saved payment method."
        )
    elif event == NotificationEvent.PROMO_EXPIRING_SOON:
        promo_credits = raw.get("promoCredits", "0")
        expires_at = raw.get("expiresAt", "")
        subject = f"Your {promo_credits} Promo Credits expire soon"
        text = (
            f"You have {promo_credits} Promo Credits expiring on {expires_at}. "
            "Use them before expiration; your purchased Top-up Credits never expire."
        )
    elif event == NotificationEvent.TRANSCRIPT_READY:
        room_title = raw.get("roomTitle", "Translation Session")
        subject = f"Transcript ready: {room_title}"
        text = f"Your multilingual transcript package for '{room_title}' is ready to download."
    elif event == NotificationEvent.AI_SUMMARY_READY:
        room_title = raw.get("roomTitle", "Translation Session")
        subject = f"AI Meeting Summary ready: {room_title}"
        text = f"Your AI Meeting Summary for '{room_title}' is now ready to view."
    else:
        raise ValueError(f"Unsupported notification event: {event}")

    clean_subject = _sanitize_header(subject)
    html_body = f"<html><body><p>{html.escape(text)}</p></body></html>"
    return clean_subject, html_body, text


class NotificationService:
    """Dispatches transactional notifications via SES with optional Redis deduplication."""

    def __init__(
        self,
        ses_client: SesClient | None = None,
        redis_client: aioredis.Redis | None = None,
    ) -> None:
        self._ses_override = ses_client
        self.redis = redis_client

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
        subject, html_body, text_body = _render_template(event, context or {})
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
