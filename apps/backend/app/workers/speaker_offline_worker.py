"""Auto-PAUSE ACTIVE rooms whose Host ingest stayed offline too long (spec 03 §2.6.5, EP09-S7).

Billing already stops while the ingest socket is down (metering runs inside the ingest
session), but the room would stay ACTIVE forever if the Host never came back. Every
`interval_seconds` one ECS task scans ACTIVE rooms (the Redis lock lives for a whole interval
and is never released early, so N tasks still mean one scan per interval): a room whose
`room:{roomId}:ingest_online` key is absent and whose last sign of the speaker is older than
`threshold_seconds` is paused with reason `SPEAKER_OFFLINE`, which listeners see through the
`ROOM_STATE_CHANGED` event.

"Last sign of the speaker" is `ingest_state.ingest_seen_at_ms` (refreshed with every ACK
tick, outlives the 5s online key) or, when the speaker has not connected since the room
went ACTIVE, the active segment start (`segmentStartedAt`), whichever is newer.
"""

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
from app.core.exceptions import AppException
from app.repositories.plan_repository import PlanRepository
from app.repositories.room_repository import RoomRepository
from app.repositories.user_repository import UserRepository
from app.repositories.wallet_repository import WalletRepository
from app.schemas.requests.room import RoomStateActionRequest
from app.services.entitlement_guard import EntitlementGuard
from app.services.room_service import RoomService
from app.ws.audio_ingest import ingest_state_hash_key
from app.ws.backfill_gaps import room_state_key
from app.ws.speaker_presence import ingest_online_key

logger = logging.getLogger(__name__)

SPEAKER_OFFLINE_LOCK_KEY = "lock:cron:speaker_offline"
SPEAKER_OFFLINE_REASON = "SPEAKER_OFFLINE"
# Rooms checked per Redis pipeline round trip.
SCAN_BATCH_SIZE = 200


@dataclass(slots=True)
class SpeakerOfflineSummary:
    """Counters returned by one scan."""

    scanned: int = 0
    paused: int = 0
    skipped_lock_held: bool = False


def _parse_ms(raw: object, *, scale: float = 1.0) -> int | None:
    if raw is None:
        return None
    try:
        return int(float(str(raw)) * scale)
    except ValueError:
        return None


class SpeakerOfflineWorker:
    """Scan ACTIVE rooms and PAUSE the ones whose speaker has been gone past the threshold."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        redis_client: aioredis.Redis,
    ) -> None:
        self.session_factory = session_factory
        self.redis = redis_client

    async def run_once(self, *, now_ms: int | None = None) -> SpeakerOfflineSummary:
        """Run one scan unless another task already scanned during this interval."""
        config = get_settings().speaker_offline
        summary = SpeakerOfflineSummary()
        if not await self._acquire_lock(max(5, config.interval_seconds)):
            summary.skipped_lock_held = True
            return summary
        current_ms = now_ms if now_ms is not None else int(time.time() * 1000)
        threshold_ms = config.threshold_seconds * 1000
        async with self.session_factory() as session:
            rooms = await RoomRepository(session=session).list_active_room_hosts()
        summary.scanned = len(rooms)
        for start in range(0, len(rooms), SCAN_BATCH_SIZE):
            batch = rooms[start : start + SCAN_BATCH_SIZE]
            offline_since = await self._offline_since_ms([room_id for room_id, _ in batch])
            for (room_id, host_id), since in zip(batch, offline_since, strict=True):
                if since is None or current_ms - since < threshold_ms:
                    continue
                if await self._pause_room_safely(room_id, host_id):
                    summary.paused += 1
        return summary

    async def _offline_since_ms(self, room_ids: list[str]) -> list[int | None]:
        """Per room: last moment the speaker was known online, or None if online/unknown."""
        try:
            pipe = self.redis.pipeline(transaction=False)
            for room_id in room_ids:
                pipe.exists(ingest_online_key(room_id))
                pipe.hget(ingest_state_hash_key(room_id), "ingest_seen_at_ms")
                pipe.hget(room_state_key(room_id), "segmentStartedAt")
            raw = await pipe.execute()
        except RedisError as exc:
            logger.warning("Speaker offline check failed: %s", exc)
            return [None] * len(room_ids)
        result: list[int | None] = []
        for i in range(len(room_ids)):
            online, seen_raw, segment_raw = raw[3 * i : 3 * i + 3]
            candidates = [
                ms
                for ms in (_parse_ms(seen_raw), _parse_ms(segment_raw, scale=1000.0))
                if ms is not None
            ]
            result.append(None if online or not candidates else max(candidates))
        return result

    async def _pause_room_safely(self, room_id: str, host_id: str) -> bool:
        """One room's failure (DB, Redis) must not stop the scan of the others."""
        try:
            return await self._pause_room(room_id, host_id)
        except Exception:
            logger.exception("Speaker-offline pause failed for room %s", room_id)
            return False

    async def _pause_room(self, room_id: str, host_id: str) -> bool:
        """PAUSE in a short DB session; a concurrent Host action wins without error."""
        try:
            async with self.session_factory() as db:
                host = await UserRepository(session=db).get_by_id(host_id)
                if host is None:
                    return False
                # The Host may have reconnected since the scan read its presence.
                if await self.redis.exists(ingest_online_key(room_id)):
                    return False
                room_service = RoomService(
                    room_repo=RoomRepository(session=db),
                    wallet_repo=WalletRepository(session=db),
                    entitlement_guard=EntitlementGuard(
                        plan_repo=PlanRepository(session=db), redis_client=self.redis
                    ),
                    redis_client=self.redis,
                )
                await room_service.transition_state(
                    host=host,
                    room_id=room_id,
                    payload=RoomStateActionRequest(action="PAUSE"),
                    reason=SPEAKER_OFFLINE_REASON,
                )
                await db.commit()
        except AppException as exc:
            # The Host paused/ended the room between the scan and this transition.
            logger.info("Skip speaker-offline pause for room %s: %s", room_id, exc)
            return False
        logger.info("Paused room %s after the speaker stayed offline", room_id)
        return True

    async def _acquire_lock(self, ttl_seconds: int) -> bool:
        """Claim this interval's scan; the key simply expires, it is never released."""
        try:
            return bool(
                await self.redis.set(
                    SPEAKER_OFFLINE_LOCK_KEY, uuid.uuid4().hex, ex=ttl_seconds, nx=True
                )
            )
        except RedisError as exc:
            logger.warning("Failed to acquire speaker offline lock: %s", exc)
            return False

    async def run_forever(self) -> None:
        """Scan on a fixed interval until cancelled on application shutdown."""
        interval = max(5, get_settings().speaker_offline.interval_seconds)
        logger.info("SpeakerOfflineWorker started (interval=%ss)", interval)
        while True:
            try:
                summary = await self.run_once()
                if summary.paused:
                    logger.info("SpeakerOfflineWorker cycle finished: %s", summary)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("SpeakerOfflineWorker cycle failed")
            await asyncio.sleep(interval)
