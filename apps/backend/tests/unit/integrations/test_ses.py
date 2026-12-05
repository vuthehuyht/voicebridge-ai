"""Unit tests for Amazon SES integration (app.integrations.ses)."""

from app.integrations.ses import MockSesClient, get_ses_client, set_ses_client


async def test_mock_ses_client_records_sent_emails() -> None:
    client = MockSesClient(sender_email="noreply@example.com")
    set_ses_client(client)

    assert get_ses_client() is client
    msg_id = await client.send_email(
        to_email="host@example.com",
        subject="Welcome",
        html_body="<p>Hello</p>",
        text_body="Hello",
    )
    assert msg_id.startswith("mock-ses-")
    assert len(client.sent_emails) == 1
    assert client.sent_emails[0].to_email == "host@example.com"
    assert client.sent_emails[0].sender_email == "noreply@example.com"


async def test_aws_ses_client_send_email_success_and_error() -> None:
    from unittest.mock import AsyncMock, MagicMock

    import pytest
    from botocore.exceptions import ClientError

    from app.core.exceptions import BadGatewayException
    from app.integrations.ses import AwsSesClient

    aws_client = AwsSesClient(sender_email="noreply@example.com", region="ap-southeast-1")

    mock_boto = AsyncMock()
    mock_boto.send_email.return_value = {"MessageId": "ses-msg-999"}
    cm = MagicMock()
    cm.__aenter__.return_value = mock_boto
    cm.__aexit__.return_value = None
    aws_client.session.client = MagicMock(return_value=cm)

    msg_id = await aws_client.send_email(
        to_email="host@example.com",
        subject="Hello",
        html_body="<p>Hi</p>",
        text_body="Hi",
    )
    assert msg_id == "ses-msg-999"

    mock_boto.send_email.side_effect = ClientError(
        {"Error": {"Code": "MessageRejected", "Message": "Rejected bob@example.com"}},
        "SendEmail",
    )
    with pytest.raises(BadGatewayException):
        await aws_client.send_email(
            to_email="host@example.com",
            subject="Hello",
            html_body="<p>Hi</p>",
            text_body="Hi",
        )


def test_sesclient_is_abstract_and_implemented_by_every_client() -> None:
    # The ABC contract makes a missing method fail at instantiation instead of mid-request.
    import inspect

    import pytest

    from app.integrations.ses import AwsSesClient, MockSesClient, SesClient

    with pytest.raises(TypeError):
        SesClient()  # type: ignore[abstract]
    for impl in (MockSesClient, AwsSesClient):
        assert issubclass(impl, SesClient)
        assert not inspect.isabstract(impl)


async def test_ses_clients_mask_recipient_email_in_logs(caplog: object) -> None:
    import logging
    from unittest.mock import AsyncMock, MagicMock

    import pytest
    from botocore.exceptions import ClientError

    from app.core.exceptions import BadGatewayException
    from app.integrations.ses import AwsSesClient

    assert isinstance(caplog, pytest.LogCaptureFixture)
    caplog.set_level(logging.INFO)

    mock_client = MockSesClient(sender_email="noreply@example.com")
    await mock_client.send_email(
        to_email="alice@example.com",
        subject="Welcome",
        html_body="<p>Hi</p>",
        text_body="Hi",
    )
    assert "alice@example.com" not in caplog.text
    assert "a***@example.com" in caplog.text

    caplog.clear()
    aws_client = AwsSesClient(sender_email="noreply@example.com", region="ap-southeast-1")
    mock_boto = AsyncMock()
    mock_boto.send_email.side_effect = ClientError(
        {"Error": {"Code": "MessageRejected", "Message": "Rejected bob@example.com"}},
        "SendEmail",
    )
    cm = MagicMock()
    cm.__aenter__.return_value = mock_boto
    cm.__aexit__.return_value = None
    aws_client.session.client = MagicMock(return_value=cm)

    with pytest.raises(BadGatewayException):
        await aws_client.send_email(
            to_email="bob@example.com",
            subject="Hello",
            html_body="<p>Hi</p>",
            text_body="Hi",
        )
    assert "bob@example.com" not in caplog.text
    assert "b***@example.com" in caplog.text
