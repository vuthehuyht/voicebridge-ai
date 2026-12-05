"""Amazon SES Email Integration with Offline Mock Support.

Wraps transactional email delivery via aioboto3 (non-blocking) for production
and provides an in-memory MockSesClient for local/test environments.
"""

import logging
import os
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass

import aioboto3
from botocore.exceptions import BotoCoreError, ClientError

from app.core.config import get_settings
from app.core.exceptions import BadGatewayException

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class SentEmail:
    """Record of an email dispatched through MockSesClient."""

    message_id: str
    to_email: str
    sender_email: str
    subject: str
    html_body: str
    text_body: str


class SesClient(ABC):
    """Interface for transactional email delivery via Amazon SES."""

    @abstractmethod
    async def send_email(
        self,
        *,
        to_email: str,
        subject: str,
        html_body: str,
        text_body: str,
    ) -> str:
        """Send an email and return the provider message ID."""


class MockSesClient(SesClient):
    """In-memory offline SES client for local development and pytest suites."""

    def __init__(self, sender_email: str | None = None) -> None:
        self.sender_email = sender_email or get_settings().ses.sender_email
        self.sent_emails: list[SentEmail] = []

    async def send_email(
        self,
        *,
        to_email: str,
        subject: str,
        html_body: str,
        text_body: str,
    ) -> str:
        message_id = f"mock-ses-{uuid.uuid4().hex[:12]}"
        self.sent_emails.append(
            SentEmail(
                message_id=message_id,
                to_email=to_email,
                sender_email=self.sender_email,
                subject=subject,
                html_body=html_body,
                text_body=text_body,
            )
        )
        logger.info(
            "Mock SES sent email '%s' to %s (id=%s)",
            subject,
            _mask_email(to_email),
            message_id,
        )
        return message_id


def _mask_email(email: str) -> str:
    """Mask email local-part so PII is not written in plaintext to application logs."""
    local, sep, domain = email.partition("@")
    if not sep or not local or not domain:
        return "***"
    return f"{local[0]}***@{domain}"


class AwsSesClient(SesClient):
    """Production Amazon SES client using aioboto3."""

    def __init__(
        self,
        *,
        sender_email: str,
        region: str = "ap-southeast-1",
        aws_access_key_id: str | None = None,
        aws_secret_access_key: str | None = None,
        aws_session_token: str | None = None,
        endpoint_url: str | None = None,
    ) -> None:
        self.sender_email = sender_email
        self.region = region
        self.endpoint_url = endpoint_url
        session_kwargs: dict[str, str] = {"region_name": region}
        if aws_access_key_id and aws_secret_access_key:
            session_kwargs["aws_access_key_id"] = aws_access_key_id
            session_kwargs["aws_secret_access_key"] = aws_secret_access_key
            if aws_session_token:
                session_kwargs["aws_session_token"] = aws_session_token
        self.session = aioboto3.Session(**session_kwargs)

    async def send_email(
        self,
        *,
        to_email: str,
        subject: str,
        html_body: str,
        text_body: str,
    ) -> str:
        async with self.session.client(
            "ses",
            region_name=self.region,
            endpoint_url=self.endpoint_url,
        ) as client:
            try:
                response = await client.send_email(
                    Source=self.sender_email,
                    Destination={"ToAddresses": [to_email]},
                    Message={
                        "Subject": {"Data": subject, "Charset": "UTF-8"},
                        "Body": {
                            "Text": {"Data": text_body, "Charset": "UTF-8"},
                            "Html": {"Data": html_body, "Charset": "UTF-8"},
                        },
                    },
                )
            except (ClientError, BotoCoreError) as exc:
                masked = _mask_email(to_email)
                redacted_exc = str(exc).replace(to_email, masked)
                logger.error("Amazon SES send_email failed for %s: %s", masked, redacted_exc)
                raise BadGatewayException("Email delivery service error") from exc

        return str(response.get("MessageId", ""))


_ses_instance: SesClient | None = None


def get_ses_client() -> SesClient:
    """Retrieve singleton SesClient (returns MockSesClient in local/test environments)."""
    global _ses_instance
    if _ses_instance is None:
        settings = get_settings()
        if not settings.app.is_local:
            _ses_instance = AwsSesClient(
                sender_email=settings.ses.sender_email,
                region=settings.aws_region,
                aws_access_key_id=settings.aws_access_key_id,
                aws_secret_access_key=settings.aws_secret_access_key,
                aws_session_token=os.getenv("AWS_SESSION_TOKEN"),
                endpoint_url=settings.aws_endpoint_url,
            )
        else:
            _ses_instance = MockSesClient(sender_email=settings.ses.sender_email)
    return _ses_instance


def set_ses_client(client: SesClient) -> None:
    """Explicitly override SES client for test dependency injection."""
    global _ses_instance
    _ses_instance = client
