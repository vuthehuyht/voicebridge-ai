"""CloudWatch Embedded Metric Format (EMF) emitter for realtime observability (FR-603)."""

from __future__ import annotations

import json
import logging
import math
import time
from collections.abc import Callable
from typing import Any

from app.core.config import get_settings
from app.core.logging_config import METRICS_LOGGER_NAME

METRIC_STT_LATENCY = "SttLatencyMs"
METRIC_MT_LATENCY = "MtLatencyMs"
METRIC_TTS_LATENCY = "TtsLatencyMs"
METRIC_E2E_LATENCY = "EndToEndLatencyMs"
METRIC_ACTIVE_ROOMS = "ActiveRoomsCount"
METRIC_TOTAL_LISTENERS = "TotalListenersCount"
METRIC_BILLING_ERRORS = "BillingDeductionErrorsCount"

_metrics_logger = logging.getLogger(METRICS_LOGGER_NAME)
logger = logging.getLogger(__name__)


class MetricsEmitter:
    """Emit CloudWatch EMF v0 JSON lines to stdout without blocking the event loop."""

    def __init__(
        self,
        *,
        enabled: bool,
        namespace: str,
        environment: str,
        sink: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        self._enabled = enabled
        self._namespace = namespace
        self._environment = environment
        self._sink = sink

    @property
    def enabled(self) -> bool:
        """Whether EMF emission is active."""
        return self._enabled

    def emit_latency(
        self,
        name: str,
        duration_ms: float,
        *,
        properties: dict[str, Any] | None = None,
    ) -> None:
        """Emit a single latency metric in milliseconds (clamped >= 0.0)."""
        if not math.isfinite(duration_ms):
            return
        value = round(max(0.0, duration_ms), 2)
        self.emit_batch([(name, value, "Milliseconds")], properties=properties)

    def emit_count(
        self,
        name: str,
        count: int | float = 1,
        *,
        properties: dict[str, Any] | None = None,
    ) -> None:
        """Emit a single count/gauge metric."""
        self.emit_batch([(name, count, "Count")], properties=properties)

    def emit_batch(
        self,
        metrics: list[tuple[str, float | int, str]],
        *,
        properties: dict[str, Any] | None = None,
        timestamp_ms: int | None = None,
    ) -> None:
        """Emit one or more metrics sharing the Environment dimension in a single EMF line."""
        if not self._enabled or not metrics:
            return
        finite_metrics = [
            (name, value, unit)
            for name, value, unit in metrics
            if isinstance(value, (int, float))
            and not isinstance(value, bool)
            and math.isfinite(value)
        ]
        if not finite_metrics:
            return
        ts = int(time.time() * 1000) if timestamp_ms is None else timestamp_ms
        payload: dict[str, Any] = {
            "_aws": {
                "Timestamp": ts,
                "CloudWatchMetrics": [
                    {
                        "Namespace": self._namespace,
                        "Dimensions": [["Environment"]],
                        "Metrics": [
                            {"Name": name, "Unit": unit}
                            for name, _value, unit in finite_metrics
                        ],
                    }
                ],
            },
            "Environment": self._environment,
        }
        if properties:
            for key, val in properties.items():
                if key not in ("_aws", "Environment"):
                    payload[key] = val
        for name, value, _unit in finite_metrics:
            payload[name] = value

        if self._sink is not None:
            self._sink(payload)
            return
        try:
            serialized = json.dumps(payload, separators=(",", ":"), default=str, allow_nan=False)
        except (TypeError, ValueError) as exc:
            logger.warning("Failed to serialize EMF metrics payload: %s", exc)
            return
        _metrics_logger.info(serialized)


_emitter: MetricsEmitter | None = None


def get_metrics_emitter() -> MetricsEmitter:
    """Return the process-wide EMF metrics emitter singleton."""
    global _emitter
    if _emitter is None:
        settings = get_settings()
        _emitter = MetricsEmitter(
            enabled=settings.metrics.enabled,
            namespace=settings.metrics.namespace,
            environment=settings.env,
        )
    return _emitter


def set_metrics_emitter(emitter: MetricsEmitter | None) -> None:
    """Override the process-wide emitter (intended for unit tests)."""
    global _emitter
    _emitter = emitter


def reset_metrics_emitter() -> None:
    """Clear the cached emitter so settings or test overrides take effect cleanly."""
    global _emitter
    _emitter = None
