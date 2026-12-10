"""Process logging setup: ship `app.*` logs to stdout and keep secrets out of server logs."""

import logging
import re
import sys

APP_LOGGER_NAME = "app"
METRICS_LOGGER_NAME = "app.metrics"
# uvicorn writes HTTP access lines to `uvicorn.access` and WebSocket handshake lines
# ("WebSocket /ws/v1/...?token=..." [accepted]) to `uvicorn.error`.
UVICORN_LOGGER_NAMES = ("uvicorn.access", "uvicorn.error")
REDACTED = "<redacted>"
LOG_FORMAT = "%(levelname)s: %(name)s: %(message)s"

# Browsers cannot set headers on a WebSocket handshake, so the WS routes take the JWT as a
# `?token=` query parameter. uvicorn logs the full path, which would leak it to CloudWatch.
_SECRET_QUERY_PARAM = re.compile(
    r"(?P<key>[?&](?:token|access_token|id_token|refresh_token)=)[^&\s\"']+",
    re.IGNORECASE,
)
# Public share links put the raw bearer-like token in the URL path.
_SHARE_LINK_PATH = re.compile(r"(/api/v1/shared/)[^/?\s\"']+")


def redact_query_secrets(text: str) -> str:
    """Replace token-like query parameter values and `/api/v1/shared/<token>` segments."""
    redacted = _SECRET_QUERY_PARAM.sub(rf"\g<key>{REDACTED}", text)
    return _SHARE_LINK_PATH.sub(rf"\g<1>{REDACTED}", redacted)


class RedactQuerySecretsFilter(logging.Filter):
    """Redact token query parameters from a record's message template and string args."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = redact_query_secrets(record.msg)
        if isinstance(record.args, tuple):
            record.args = tuple(
                redact_query_secrets(arg) if isinstance(arg, str) else arg for arg in record.args
            )
        return True


class AppStdoutHandler(logging.StreamHandler):  # type: ignore[type-arg]
    """Stdout handler owned by `configure_logging`, so repeated calls never add a second one."""

    def __init__(self) -> None:
        super().__init__(sys.stdout)
        self.setFormatter(logging.Formatter(LOG_FORMAT))
        self.addFilter(RedactQuerySecretsFilter())


class MetricsStdoutHandler(logging.StreamHandler):  # type: ignore[type-arg]
    """Raw stdout handler for CloudWatch EMF JSON lines without log-level prefixes."""

    def __init__(self) -> None:
        super().__init__(sys.stdout)
        self.setFormatter(logging.Formatter("%(message)s"))


def configure_logging(level: str) -> None:
    """Idempotently wire `app.*` loggers to stdout and attach the redaction filter to uvicorn.

    Without a handler, `app.*` records fall through to Python's last-resort handler, which
    drops everything below WARNING, so INFO lines never reached CloudWatch.
    """
    app_logger = logging.getLogger(APP_LOGGER_NAME)
    app_logger.setLevel(level.upper())
    if not any(isinstance(handler, AppStdoutHandler) for handler in app_logger.handlers):
        app_logger.addHandler(AppStdoutHandler())

    metrics_logger = logging.getLogger(METRICS_LOGGER_NAME)
    metrics_logger.setLevel(logging.INFO)
    metrics_logger.propagate = False
    if not any(isinstance(handler, MetricsStdoutHandler) for handler in metrics_logger.handlers):
        metrics_logger.addHandler(MetricsStdoutHandler())

    for name in UVICORN_LOGGER_NAMES:
        uvicorn_logger = logging.getLogger(name)
        if not any(isinstance(f, RedactQuerySecretsFilter) for f in uvicorn_logger.filters):
            uvicorn_logger.addFilter(RedactQuerySecretsFilter())
