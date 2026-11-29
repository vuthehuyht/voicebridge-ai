"""Unit tests for 8-event NotificationService (app.services.notification_service)."""

import fakeredis.aioredis
import pytest

from app.core.exceptions import BadGatewayException
from app.integrations.ses import MockSesClient, SesClient
from app.services.notification_service import NotificationEvent, NotificationService


class _FailingSesClient(SesClient):
    async def send_email(
        self,
        *,
        to_email: str,
        subject: str,
        html_body: str,
        text_body: str,
    ) -> str:
        raise BadGatewayException("SES outage")


async def test_notification_service_renders_all_8_events_and_deduplicates() -> None:
    ses = MockSesClient()
    fake_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    service = NotificationService(ses_client=ses, redis_client=fake_redis)

    for event in NotificationEvent:
        sent = await service.send(
            event,
            "host@example.com",
            {
                "otpCode": "123456",
                "itemName": "PRO Plan",
                "creditsGranted": "1800.00",
                "planName": "Pro",
                "daysLeft": 3,
                "periodEnd": "2026-12-01",
                "graceDays": 3,
                "packCode": "PACK_M",
                "promoCredits": "200.00",
                "expiresAt": "2026-12-01",
                "roomTitle": "Cloud Summit",
            },
            dedup_key=f"evt:{event.value}:host-1",
        )
        assert sent is True

    assert len(ses.sent_emails) == 8

    # Re-sending with same dedup_key is skipped
    skipped = await service.send(
        NotificationEvent.VIETQR_RENEWAL_REMINDER,
        "host@example.com",
        {"planName": "Pro", "daysLeft": 3},
        dedup_key=f"evt:{NotificationEvent.VIETQR_RENEWAL_REMINDER.value}:host-1",
    )
    assert skipped is False
    assert len(ses.sent_emails) == 8
    await fake_redis.aclose()


async def test_notification_service_releases_dedup_key_on_ses_failure() -> None:
    fake_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    failing_service = NotificationService(ses_client=_FailingSesClient(), redis_client=fake_redis)

    with pytest.raises(BadGatewayException):
        await failing_service.send(
            NotificationEvent.PROMO_EXPIRING_SOON,
            "host@example.com",
            {"promoCredits": "100.00"},
            dedup_key="retry-me",
        )

    assert await fake_redis.get("notif:sent:retry-me") is None

    # Subsequent retry succeeds once SES recovers
    ses = MockSesClient()
    recovered_service = NotificationService(ses_client=ses, redis_client=fake_redis)
    assert (
        await recovered_service.send(
            NotificationEvent.PROMO_EXPIRING_SOON,
            "host@example.com",
            {"promoCredits": "100.00"},
            dedup_key="retry-me",
        )
        is True
    )
    assert len(ses.sent_emails) == 1
    await fake_redis.aclose()


async def test_notification_service_escapes_html_only_and_sanitizes_subject() -> None:
    ses = MockSesClient()
    service = NotificationService(ses_client=ses)

    await service.send(
        NotificationEvent.TRANSCRIPT_READY,
        "host@example.com",
        {"roomTitle": "Q&A <Live>\r\nInjected"},
    )
    assert len(ses.sent_emails) == 1
    sent = ses.sent_emails[0]
    assert "\r" not in sent.subject and "\n" not in sent.subject
    assert "Q&A" in sent.subject
    assert "Q&A" in sent.text_body
    assert "Q&amp;A &lt;Live&gt;" in sent.html_body


async def test_notification_service_renders_branded_payment_email_with_app_links() -> None:
    ses = MockSesClient()
    service = NotificationService(ses_client=ses, app_url="https://app.example.com")

    await service.send(
        NotificationEvent.PAYMENT_SUCCEEDED,
        "host@example.com",
        {"purchaseType": "PLAN", "planName": "Pro", "creditsGranted": "1.800 Cr"},
    )

    sent = ses.sent_emails[0]
    assert sent.subject == "Nâng cấp thành công: gói Pro đã được kích hoạt"
    assert 'href="https://app.example.com/dashboard/billing"' in sent.html_body
    assert "+1.800 Cr" in sent.text_body
