import io
import logging
from collections.abc import Iterator

import pytest

from app.core.logging_config import (
    APP_LOGGER_NAME,
    METRICS_LOGGER_NAME,
    UVICORN_LOGGER_NAMES,
    AppStdoutHandler,
    MetricsStdoutHandler,
    RedactQuerySecretsFilter,
    configure_logging,
    redact_query_secrets,
)

JWT = "eyJraWQiOiJhYmMifQ.eyJzdWIiOiIxMjMifQ.c2lnbmF0dXJl"


@pytest.fixture
def restore_loggers() -> Iterator[None]:
    """Undo configure_logging() side effects on the process-wide loggers."""
    names = (APP_LOGGER_NAME, METRICS_LOGGER_NAME, *UVICORN_LOGGER_NAMES)
    saved = {
        name: (
            logging.getLogger(name).level,
            list(logging.getLogger(name).handlers),
            list(logging.getLogger(name).filters),
        )
        for name in names
    }
    yield
    for name, (level, handlers, filters) in saved.items():
        target = logging.getLogger(name)
        target.setLevel(level)
        target.handlers[:] = handlers
        target.filters[:] = filters


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (
            f"/ws/v1/rooms/rm_1/ingest?token={JWT}",
            "/ws/v1/rooms/rm_1/ingest?token=<redacted>",
        ),
        (
            f"/ws/v1/rooms/rm_1/subscribe?lang=en-US&token={JWT}&x=1",
            "/ws/v1/rooms/rm_1/subscribe?lang=en-US&token=<redacted>&x=1",
        ),
        (f"/cb?access_token={JWT}", "/cb?access_token=<redacted>"),
        (f'"WebSocket /x?TOKEN={JWT}" [accepted]', '"WebSocket /x?TOKEN=<redacted>" [accepted]'),
        ("/api/v1/rooms/rm_1/transcripts?lang=en-US", "/api/v1/rooms/rm_1/transcripts?lang=en-US"),
        ("/api/v1/x?mytoken=keep", "/api/v1/x?mytoken=keep"),
        (
            "/api/v1/shared/secret-share-token-abc",
            "/api/v1/shared/<redacted>",
        ),
        (
            "/api/v1/shared/secret-share-token-abc/transcripts?lang=vi-VN",
            "/api/v1/shared/<redacted>/transcripts?lang=vi-VN",
        ),
        (
            "/api/v1/shared/secret-share-token-abc/summary",
            "/api/v1/shared/<redacted>/summary",
        ),
        (
            "/api/v1/shared/secret-share-token-abc/export?format=txt",
            "/api/v1/shared/<redacted>/export?format=txt",
        ),
    ],
)
def test_redact_query_secrets(raw: str, expected: str) -> None:
    assert redact_query_secrets(raw) == expected


def test_filter_redacts_uvicorn_websocket_record_args() -> None:
    record = logging.LogRecord(
        name="uvicorn.error",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg='%s - "WebSocket %s" [accepted]',
        args=("1.2.3.4:0", f"/ws/v1/rooms/rm_1/ingest?token={JWT}"),
        exc_info=None,
    )

    assert RedactQuerySecretsFilter().filter(record) is True
    message = record.getMessage()
    assert JWT not in message
    assert message == '1.2.3.4:0 - "WebSocket /ws/v1/rooms/rm_1/ingest?token=<redacted>" [accepted]'


def test_filter_keeps_non_string_args() -> None:
    record = logging.LogRecord(
        name="uvicorn.access",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg='%s - "%s %s HTTP/%s" %d',
        args=("1.2.3.4:0", "GET", f"/x?token={JWT}", "1.1", 200),
        exc_info=None,
    )

    RedactQuerySecretsFilter().filter(record)
    assert record.args == ("1.2.3.4:0", "GET", "/x?token=<redacted>", "1.1", 200)


@pytest.mark.usefixtures("restore_loggers")
def test_configure_logging_ships_app_info_logs_to_stdout() -> None:
    configure_logging("info")
    handler = next(
        h for h in logging.getLogger(APP_LOGGER_NAME).handlers if isinstance(h, AppStdoutHandler)
    )
    buffer = io.StringIO()
    original_stream = handler.setStream(buffer)
    try:
        logging.getLogger("app.ws.v1.ingest").info("Audio ingest WS connected for room %s", "rm_1")
        logging.getLogger("app.ws.v1.ingest").debug("below the configured level")
    finally:
        if original_stream is not None:
            handler.setStream(original_stream)

    assert buffer.getvalue() == "INFO: app.ws.v1.ingest: Audio ingest WS connected for room rm_1\n"


@pytest.mark.usefixtures("restore_loggers")
def test_configure_logging_is_idempotent_and_filters_uvicorn() -> None:
    configure_logging("INFO")
    configure_logging("WARNING")

    app_logger = logging.getLogger(APP_LOGGER_NAME)
    assert app_logger.level == logging.WARNING
    assert sum(isinstance(h, AppStdoutHandler) for h in app_logger.handlers) == 1
    for name in UVICORN_LOGGER_NAMES:
        filters = logging.getLogger(name).filters
        assert sum(isinstance(f, RedactQuerySecretsFilter) for f in filters) == 1


@pytest.mark.usefixtures("restore_loggers")
def test_configure_logging_redacts_tokens_in_uvicorn_output(
    caplog: pytest.LogCaptureFixture,
) -> None:
    configure_logging("INFO")
    uvicorn_error = logging.getLogger("uvicorn.error")
    uvicorn_error.addHandler(caplog.handler)
    try:
        with caplog.at_level(logging.INFO, logger="uvicorn.error"):
            uvicorn_error.info(
                '%s - "WebSocket %s" [accepted]', "1.2.3.4:0", f"/ws/v1/x/ingest?token={JWT}"
            )
    finally:
        uvicorn_error.removeHandler(caplog.handler)

    assert JWT not in caplog.text
    assert "token=<redacted>" in caplog.text


@pytest.mark.usefixtures("restore_loggers")
def test_configure_logging_isolates_metrics_logger_with_raw_formatter() -> None:
    configure_logging("WARNING")
    configure_logging("INFO")

    metrics_logger = logging.getLogger(METRICS_LOGGER_NAME)
    assert metrics_logger.propagate is False
    assert sum(isinstance(h, MetricsStdoutHandler) for h in metrics_logger.handlers) == 1
    handler = next(h for h in metrics_logger.handlers if isinstance(h, MetricsStdoutHandler))
    buf = io.StringIO()
    original_stream = handler.setStream(buf)
    try:
        metrics_logger.info('{"_aws":{"Timestamp":1}}')
    finally:
        if original_stream is not None:
            handler.setStream(original_stream)
    assert buf.getvalue() == '{"_aws":{"Timestamp":1}}\n'
