"""Unit tests for MetricsReporterWorker (active rooms & online listeners gauges)."""

from collections.abc import Iterator
from typing import Any
from unittest.mock import AsyncMock, patch

import fakeredis.aioredis
import pytest
from redis.exceptions import RedisError

from app.core.config import MetricsConfig, Settings
from app.core.metrics import (
    METRIC_ACTIVE_ROOMS,
    METRIC_TOTAL_LISTENERS,
    MetricsEmitter,
    reset_metrics_emitter,
    set_metrics_emitter,
)
from app.services.listener_presence import listeners_key
from app.workers.metrics_reporter_worker import METRICS_GAUGE_LOCK_KEY, MetricsReporterWorker


class _DummySessionCtx:
    async def __aenter__(self) -> object:
        return object()

    async def __aexit__(self, *_args: object) -> None:
        return None


@pytest.fixture(autouse=True)
def _reset_emitter() -> Iterator[None]:
    reset_metrics_emitter()
    yield
    reset_metrics_emitter()


async def test_metrics_reporter_worker_emits_active_rooms_and_online_listeners() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    captured: list[dict[str, Any]] = []
    set_metrics_emitter(
        MetricsEmitter(
            enabled=True,
            namespace="VoiceBridgeAI",
            environment="dev",
            sink=captured.append,
        )
    )

    now = 1_700_000_000.0
    cutoff = now - 90
    await redis.zadd(
        listeners_key("rm_1"),
        {
            "l_active_1": now - 10,
            "l_active_2": now - 50,
            "l_boundary": cutoff,
            "l_stale": now - 120,
        },
    )
    await redis.zadd(listeners_key("rm_2"), {"l_active_3": now - 5})

    worker = MetricsReporterWorker(
        session_factory=lambda: _DummySessionCtx(),  # type: ignore[arg-type]
        redis_client=redis,
    )
    with (
        patch.object(
            Settings,
            "metrics",
            new=property(lambda _self: MetricsConfig(enabled=True, gauge_interval_seconds=60)),
        ),
        patch(
            "app.workers.metrics_reporter_worker.RoomRepository.list_active_room_hosts",
            new=AsyncMock(return_value=[("rm_1", "host_1"), ("rm_2", "host_2")]),
        ),
    ):
        summary = await worker.run_once(now_seconds=now)

    assert summary.skipped_lock_held is False
    assert summary.active_rooms == 2
    assert summary.total_listeners == 3
    assert len(captured) == 1
    assert captured[0][METRIC_ACTIVE_ROOMS] == 2
    assert captured[0][METRIC_TOTAL_LISTENERS] == 3
    await redis.aclose()


async def test_metrics_reporter_worker_skips_when_lock_held_or_disabled() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    captured: list[dict[str, Any]] = []
    set_metrics_emitter(
        MetricsEmitter(
            enabled=True,
            namespace="VoiceBridgeAI",
            environment="dev",
            sink=captured.append,
        )
    )
    await redis.set(METRICS_GAUGE_LOCK_KEY, "other-task", ex=60)

    worker = MetricsReporterWorker(
        session_factory=lambda: _DummySessionCtx(),  # type: ignore[arg-type]
        redis_client=redis,
    )
    with patch.object(
        Settings,
        "metrics",
        new=property(lambda _self: MetricsConfig(enabled=True, gauge_interval_seconds=60)),
    ):
        summary = await worker.run_once()
    assert summary.skipped_lock_held is True
    assert captured == []

    with patch.object(
        Settings,
        "metrics",
        new=property(lambda _self: MetricsConfig(enabled=False)),
    ):
        disabled_summary = await worker.run_once()
    assert disabled_summary.active_rooms == 0
    assert disabled_summary.skipped_lock_held is False
    assert captured == []
    await redis.aclose()


async def test_metrics_reporter_worker_handles_redis_errors_gracefully() -> None:
    broken_redis = AsyncMock()
    broken_redis.set.side_effect = RedisError("Redis unavailable")
    worker = MetricsReporterWorker(
        session_factory=lambda: _DummySessionCtx(),  # type: ignore[arg-type]
        redis_client=broken_redis,
    )
    with patch.object(
        Settings,
        "metrics",
        new=property(lambda _self: MetricsConfig(enabled=True)),
    ):
        summary = await worker.run_once()
    assert summary.skipped_lock_held is True


async def test_metrics_reporter_worker_omits_listeners_metric_on_pipeline_error() -> None:
    from unittest.mock import MagicMock

    captured: list[dict[str, Any]] = []
    set_metrics_emitter(
        MetricsEmitter(
            enabled=True,
            namespace="VoiceBridgeAI",
            environment="dev",
            sink=captured.append,
        )
    )
    pipe = MagicMock()
    pipe.zcount = MagicMock()
    pipe.execute = AsyncMock(side_effect=RedisError("Pipeline failed"))
    pipe_cm = AsyncMock()
    pipe_cm.__aenter__.return_value = pipe
    pipe_cm.__aexit__.return_value = None

    redis_client = MagicMock()
    redis_client.set = AsyncMock(return_value=True)
    redis_client.pipeline.return_value = pipe_cm

    worker = MetricsReporterWorker(
        session_factory=lambda: _DummySessionCtx(),  # type: ignore[arg-type]
        redis_client=redis_client,
    )
    with (
        patch.object(
            Settings,
            "metrics",
            new=property(lambda _self: MetricsConfig(enabled=True)),
        ),
        patch(
            "app.workers.metrics_reporter_worker.RoomRepository.list_active_room_hosts",
            new=AsyncMock(return_value=[("rm_1", "host_1")]),
        ),
    ):
        summary = await worker.run_once()

    assert summary.active_rooms == 1
    assert summary.total_listeners is None
    assert len(captured) == 1
    assert captured[0][METRIC_ACTIVE_ROOMS] == 1
    assert METRIC_TOTAL_LISTENERS not in captured[0]
