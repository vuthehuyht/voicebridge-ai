"""Periodic CloudWatch EMF gauge reporter for active rooms and online listeners (FR-603)."""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from dataclasses import dataclass

import redis.asyncio as aioredis
from redis.exceptions import RedisError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.core.metrics import (
    METRIC_ACTIVE_ROOMS,
    METRIC_TOTAL_LISTENERS,
    get_metrics_emitter,
)
from app.repositories.room_repository import RoomRepository
from app.services.listener_presence import LISTENER_PRESENCE_TTL_SECONDS, listeners_key

logger = logging.getLogger(__name__)

METRICS_GAUGE_LOCK_KEY = "lock:metrics:room_gauges"
SCAN_BATCH_SIZE = 200


@dataclass(slots=True)
class MetricsGaugeSummary:
    """Snapshot reported by one gauge collection pass."""

    active_rooms: int = 0
    total_listeners: int | None = None
    skipped_lock_held: bool = False


class MetricsReporterWorker:
    """Emit cluster-wide ActiveRoomsCount and TotalListenersCount gauges on a fixed cadence."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        redis_client: aioredis.Redis,
    ) -> None:
        self.session_factory = session_factory
        self.redis = redis_client

    async def run_once(self, *, now_seconds: float | None = None) -> MetricsGaugeSummary:
        """Collect and emit room/listener gauges unless another task holds the interval lock."""
        config = get_settings().metrics
        if not config.enabled:
            return MetricsGaugeSummary()
        lock_ttl = max(5, config.gauge_interval_seconds - 5)
        if not await self._acquire_lock(lock_ttl):
            return MetricsGaugeSummary(skipped_lock_held=True)

        async with self.session_factory() as session:
            rooms = await RoomRepository(session=session).list_active_room_hosts()

        room_ids = [str(room_id) for room_id, _host_id in rooms]
        current_ts = time.time() if now_seconds is None else now_seconds
        cutoff = current_ts - LISTENER_PRESENCE_TTL_SECONDS
        total_listeners = await self._count_online_listeners(room_ids, cutoff=cutoff)

        batch: list[tuple[str, float | int, str]] = [
            (METRIC_ACTIVE_ROOMS, len(room_ids), "Count"),
        ]
        if total_listeners is not None:
            batch.append((METRIC_TOTAL_LISTENERS, total_listeners, "Count"))
        get_metrics_emitter().emit_batch(batch)
        return MetricsGaugeSummary(
            active_rooms=len(room_ids),
            total_listeners=total_listeners,
        )

    async def _count_online_listeners(self, room_ids: list[str], *, cutoff: float) -> int | None:
        if not room_ids:
            return 0
        total = 0
        for start in range(0, len(room_ids), SCAN_BATCH_SIZE):
            batch = room_ids[start : start + SCAN_BATCH_SIZE]
            try:
                async with self.redis.pipeline(transaction=False) as pipe:
                    for room_id in batch:
                        pipe.zcount(listeners_key(room_id), f"({cutoff}", "+inf")
                    counts = await pipe.execute()
                total += sum(int(count or 0) for count in counts)
            except RedisError as exc:
                logger.warning("Failed to count online listeners for metrics: %s", exc)
                return None
        return total

    async def _acquire_lock(self, ttl_seconds: int) -> bool:
        try:
            acquired = await self.redis.set(
                METRICS_GAUGE_LOCK_KEY,
                str(uuid.uuid4()),
                ex=ttl_seconds,
                nx=True,
            )
            return bool(acquired)
        except RedisError as exc:
            logger.warning("Metrics gauge lock check failed: %s", exc)
            return False

    async def run_forever(self) -> None:
        """Loop until cancelled, emitting room and listener gauges every configured interval."""
        while True:
            interval = max(10, get_settings().metrics.gauge_interval_seconds)
            try:
                await self.run_once()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("MetricsReporterWorker cycle failed")
            await asyncio.sleep(interval)
