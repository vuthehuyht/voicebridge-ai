"""Unit tests for CloudWatch Embedded Metric Format (EMF) emitter."""

import io
import json
import logging
import uuid
from collections.abc import Iterator
from typing import Any

import pytest

from app.core.logging_config import METRICS_LOGGER_NAME, MetricsStdoutHandler, configure_logging
from app.core.metrics import (
    METRIC_ACTIVE_ROOMS,
    METRIC_BILLING_ERRORS,
    METRIC_E2E_LATENCY,
    METRIC_TOTAL_LISTENERS,
    MetricsEmitter,
    get_metrics_emitter,
    reset_metrics_emitter,
    set_metrics_emitter,
)


@pytest.fixture(autouse=True)
def _restore_metrics_emitter() -> Iterator[None]:
    reset_metrics_emitter()
    yield
    reset_metrics_emitter()


def test_emit_latency_writes_valid_emf_payload_and_clamps_negative() -> None:
    captured: list[dict[str, Any]] = []
    emitter = MetricsEmitter(
        enabled=True,
        namespace="VoiceBridgeAI",
        environment="production",
        sink=captured.append,
    )

    emitter.emit_latency(METRIC_E2E_LATENCY, -12.345, properties={"roomId": "rm_1"})
    emitter.emit_latency(METRIC_E2E_LATENCY, 42.5678, properties={"roomId": "rm_2"})

    assert len(captured) == 2
    first = captured[0]
    assert first["Environment"] == "production"
    assert first["roomId"] == "rm_1"
    assert first[METRIC_E2E_LATENCY] == 0.0
    aws_meta = first["_aws"]
    assert isinstance(aws_meta["Timestamp"], int)
    metric_def = aws_meta["CloudWatchMetrics"][0]
    assert metric_def["Namespace"] == "VoiceBridgeAI"
    assert metric_def["Dimensions"] == [["Environment"]]
    assert metric_def["Metrics"] == [{"Name": METRIC_E2E_LATENCY, "Unit": "Milliseconds"}]

    assert captured[1][METRIC_E2E_LATENCY] == 42.57


def test_emit_batch_and_disabled_noop() -> None:
    captured: list[dict[str, Any]] = []
    disabled = MetricsEmitter(
        enabled=False,
        namespace="VoiceBridgeAI",
        environment="test",
        sink=captured.append,
    )
    disabled.emit_count(METRIC_BILLING_ERRORS, 1)
    assert captured == []

    enabled = MetricsEmitter(
        enabled=True,
        namespace="VoiceBridgeAI",
        environment="dev",
        sink=captured.append,
    )
    enabled.emit_batch(
        [
            (METRIC_ACTIVE_ROOMS, 3, "Count"),
            (METRIC_TOTAL_LISTENERS, 47, "Count"),
        ],
        timestamp_ms=1_700_000_000_000,
    )
    assert len(captured) == 1
    payload = captured[0]
    assert payload["_aws"]["Timestamp"] == 1_700_000_000_000
    assert payload[METRIC_ACTIVE_ROOMS] == 3
    assert payload[METRIC_TOTAL_LISTENERS] == 47
    assert payload["_aws"]["CloudWatchMetrics"][0]["Metrics"] == [
        {"Name": METRIC_ACTIVE_ROOMS, "Unit": "Count"},
        {"Name": METRIC_TOTAL_LISTENERS, "Unit": "Count"},
    ]


def test_emitter_writes_raw_json_line_to_metrics_logger() -> None:
    metrics_logger = logging.getLogger(METRICS_LOGGER_NAME)
    saved_state = (
        metrics_logger.level,
        metrics_logger.propagate,
        list(metrics_logger.handlers),
    )
    buf = io.StringIO()
    configure_logging("INFO")
    handler = next(h for h in metrics_logger.handlers if isinstance(h, MetricsStdoutHandler))
    original_stream = handler.setStream(buf)
    try:
        emitter = MetricsEmitter(
            enabled=True,
            namespace="VoiceBridgeAI",
            environment="dev",
        )
        emitter.emit_count(
            METRIC_BILLING_ERRORS,
            2,
            properties={"stage": "tick", "requestId": uuid.UUID(int=1)},
        )
    finally:
        if original_stream is not None:
            handler.setStream(original_stream)
        metrics_logger.setLevel(saved_state[0])
        metrics_logger.propagate = saved_state[1]
        metrics_logger.handlers[:] = saved_state[2]

    line = buf.getvalue().strip()
    parsed = json.loads(line)
    assert parsed["Environment"] == "dev"
    assert parsed["stage"] == "tick"
    assert parsed["requestId"] == str(uuid.UUID(int=1))
    assert parsed[METRIC_BILLING_ERRORS] == 2


def test_emitter_ignores_non_finite_values() -> None:
    captured: list[dict[str, Any]] = []
    emitter = MetricsEmitter(
        enabled=True,
        namespace="VoiceBridgeAI",
        environment="dev",
        sink=captured.append,
    )
    emitter.emit_latency(METRIC_E2E_LATENCY, float("nan"))
    emitter.emit_latency(METRIC_E2E_LATENCY, float("inf"))
    emitter.emit_batch([(METRIC_ACTIVE_ROOMS, float("nan"), "Count")])
    assert captured == []


def test_set_and_reset_metrics_emitter() -> None:
    custom = MetricsEmitter(
        enabled=True,
        namespace="Custom",
        environment="dev",
        sink=lambda _: None,
    )
    set_metrics_emitter(custom)
    assert get_metrics_emitter() is custom

    reset_metrics_emitter()
    default_emitter = get_metrics_emitter()
    assert default_emitter is not custom
    assert default_emitter.enabled is False
