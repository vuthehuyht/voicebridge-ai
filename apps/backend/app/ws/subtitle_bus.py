"""Cross-instance subtitle bus over Redis Pub/Sub (spec 03 §2.4, phase 1).

`RoomSubtitleHub` only reaches WebSockets connected to the same process. With several ECS
tasks behind the ALB, a Listener can land on a task other than the one running the Host's
ingest session, so every subtitle and room control event is published once on the room
channel `room:{roomId}:subtitles` and each task's `SubtitleRelay` hands it to its local hub.

Delivery is at-most-once: a message missed during a Pub/Sub outage is recovered via
server-side `RESYNC` from `TranscriptLog` (`ZSET room:{roomId}:transcript_log`) or
client `afterSeq` catch-up on reconnect.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import random
from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable
from typing import Any

import redis.asyncio as aioredis
from redis.asyncio.client import PubSub
from redis.exceptions import RedisError

from app.core.config import get_settings
from app.core.db import get_session_factory
from app.integrations.appsync import (
    AppSyncClient,
    AwsAppSyncEventsClient,
    get_appsync_client,
    get_or_create_room_channel_secret,
)
from app.repositories.room_repository import ENDED_ROOM_STATUSES, RoomRepository
from app.ws.subtitle_hub import RoomSubtitleHub, get_subtitle_hub

logger = logging.getLogger(__name__)

ROOM_ENDED_EVENT = "ROOM_ENDED"
RoomStatusLoader = Callable[[list[str]], Awaitable[dict[str, str]]]


class RelayConnectionLostError(ConnectionError):
    """The relay must drop its Pub/Sub connection and rebuild every subscription."""


# Same code as `handshake.WS_CLOSE_CONFLICT`; not imported because handshake depends on
# `app.api.deps`, which builds RoomService, which publishes through this module.
WS_CLOSE_ROOM_ENDED = 4409
ROOM_ENDED_CLOSE_REASON = "Room has ended"
RELAY_ROOM_STATUS_TIMEOUT_SECONDS = 5.0

RELAY_POLL_TIMEOUT_SECONDS = 1.0
# redis-py's health check only *sends* a PING and never checks the reply, so a half-open
# TCP connection would look idle-but-healthy for the kernel retransmit timeout (~15 min).
# The relay sends its own PING and reconnects if no reply or message arrives in time.
RELAY_LIVENESS_PING_INTERVAL_SECONDS = 10.0
RELAY_LIVENESS_TIMEOUT_SECONDS = 30.0
RELAY_LIVENESS_PING_MESSAGE = "subtitle-relay-liveness"
RELAY_BACKOFF_BASE_SECONDS = 0.5
RELAY_BACKOFF_MAX_SECONDS = 10.0

_KIND_SEGMENT = "segment"
_KIND_ROOM = "room"


def subtitle_channel_key(room_id: str) -> str:
    """Return the per-room Pub/Sub channel (hash-tagged like every other room key)."""
    return f"room:{{{room_id}}}:subtitles"


def _room_id_from_channel(channel: str) -> str | None:
    prefix, suffix = "room:{", "}:subtitles"
    if channel.startswith(prefix) and channel.endswith(suffix):
        return channel[len(prefix) : -len(suffix)] or None
    return None


async def deliver_envelope(hub: RoomSubtitleHub, room_id: str, envelope: dict[str, Any]) -> None:
    """Fan one bus envelope out to the local hub; ROOM_ENDED closes the room's sockets."""
    payload = envelope.get("payload")
    if not isinstance(payload, dict):
        return
    kind = envelope.get("kind")
    if kind == _KIND_SEGMENT:
        target_lang = envelope.get("targetLang")
        if isinstance(target_lang, str) and target_lang:
            await hub.publish(room_id, target_lang, payload)
        return
    if kind != _KIND_ROOM:
        return
    if payload.get("event") == ROOM_ENDED_EVENT:
        # Clients treat 4409 as "room ended" and stop retrying (spec 04 §3.2).
        hub.close_room(room_id, WS_CLOSE_ROOM_ENDED, ROOM_ENDED_CLOSE_REASON)
        return
    await hub.broadcast_room(room_id, payload)


def _segment_envelope(target_lang: str, payload: dict[str, object]) -> dict[str, Any]:
    return {"kind": _KIND_SEGMENT, "targetLang": target_lang, "payload": payload}


def _room_envelope(payload: dict[str, object]) -> dict[str, Any]:
    return {"kind": _KIND_ROOM, "payload": payload}


class SubtitlePublisher(ABC):
    """Single delivery path for subtitles and room control events to every subscriber."""

    @abstractmethod
    async def publish_segment(
        self, room_id: str, target_lang: str, payload: dict[str, object]
    ) -> None: ...

    @abstractmethod
    async def publish_room_event(self, room_id: str, payload: dict[str, object]) -> None: ...


class LocalSubtitlePublisher(SubtitlePublisher):
    """Deliver straight to the in-process hub (`ENV=test`, single-process runs)."""

    def __init__(self, hub: RoomSubtitleHub) -> None:
        self._hub = hub

    async def publish_segment(
        self, room_id: str, target_lang: str, payload: dict[str, object]
    ) -> None:
        await deliver_envelope(self._hub, room_id, _segment_envelope(target_lang, payload))

    async def publish_room_event(self, room_id: str, payload: dict[str, object]) -> None:
        await deliver_envelope(self._hub, room_id, _room_envelope(payload))


class RedisSubtitlePublisher(SubtitlePublisher):
    """Publish on the room channel; every task's relay (this one too) delivers it locally.

    When Redis rejects the publish nothing reached the bus, so the local hub gets the event
    directly: Listeners on this task keep receiving subtitles during a Redis blip.
    """

    def __init__(self, redis_client: aioredis.Redis, fallback_hub: RoomSubtitleHub) -> None:
        self._redis = redis_client
        self._fallback_hub = fallback_hub

    async def publish_segment(
        self, room_id: str, target_lang: str, payload: dict[str, object]
    ) -> None:
        await self._publish(room_id, _segment_envelope(target_lang, payload))

    async def publish_room_event(self, room_id: str, payload: dict[str, object]) -> None:
        await self._publish(room_id, _room_envelope(payload))

    async def _publish(self, room_id: str, envelope: dict[str, Any]) -> None:
        message = json.dumps(envelope, separators=(",", ":"), default=str)
        try:
            # If PUBLISH reaches Redis but the reply times out, local listeners may get the
            # event twice (relay + fallback); clients merge segments by `segmentId`.
            await self._redis.publish(subtitle_channel_key(room_id), message)
        except RedisError as exc:
            logger.warning(
                "Subtitle bus publish failed for room %s, delivering locally: %s", room_id, exc
            )
            await deliver_envelope(self._fallback_hub, room_id, envelope)


class AppSyncFanoutSubtitlePublisher(SubtitlePublisher):
    """Wrap the local/Redis publisher to fan out events to AWS AppSync Events in the background."""

    def __init__(
        self,
        inner: SubtitlePublisher,
        appsync_client: AppSyncClient,
        redis_client: aioredis.Redis | None,
        *,
        max_concurrent: int = 16,
    ) -> None:
        self._inner = inner
        self._appsync = appsync_client
        self._redis = redis_client
        self._sem = asyncio.Semaphore(max_concurrent)
        self._tasks: set[asyncio.Task[None]] = set()
        self._secret_cache: dict[str, str] = {}

    async def publish_segment(
        self, room_id: str, target_lang: str, payload: dict[str, object]
    ) -> None:
        await self._inner.publish_segment(room_id, target_lang, payload)
        event_type = str(payload.get("event") or "SUBTITLE_SEGMENT")
        self._schedule(room_id, target_lang, event_type, dict(payload))

    async def publish_room_event(self, room_id: str, payload: dict[str, object]) -> None:
        try:
            await self._inner.publish_room_event(room_id, payload)
        except Exception as exc:
            logger.warning("Inner subtitle bus room event failed for %s: %s", room_id, exc)
        event_type = str(payload.get("event") or "ROOM_EVENT")
        # Control events (ROOM_ENDED, QUOTA_EXHAUSTED, etc.) are rare and must reach
        # AppSync before the caller closes the room socket.
        await self._publish_bounded(room_id, "*", event_type, dict(payload))
        if event_type == ROOM_ENDED_EVENT:
            self._secret_cache.pop(room_id, None)

    def _schedule(
        self,
        room_id: str,
        target_lang: str,
        event_type: str,
        payload: dict[str, object],
    ) -> None:
        task = asyncio.create_task(
            self._publish_bounded(room_id, target_lang, event_type, payload),
            name=f"appsync-fanout-{room_id}",
        )
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _resolve_channel_secret(self, room_id: str) -> str:
        if self._redis is None:
            return ""
        cached = self._secret_cache.get(room_id)
        if cached is not None:
            return cached
        secret = await get_or_create_room_channel_secret(self._redis, room_id)
        if len(self._secret_cache) >= 1024:
            self._secret_cache.clear()
        self._secret_cache[room_id] = secret
        return secret

    async def _publish_bounded(
        self,
        room_id: str,
        target_lang: str,
        event_type: str,
        payload: dict[str, object],
    ) -> None:
        async with self._sem:
            try:
                channel_secret = await self._resolve_channel_secret(room_id)
                await self._appsync.publish_subtitle_event(
                    room_id=room_id,
                    target_lang=target_lang,
                    event_type=event_type,
                    payload=payload,
                    channel_secret=channel_secret,
                )
            except Exception as exc:
                logger.warning("AppSync fan-out failed for room %s: %s", room_id, exc)

    async def drain(self, drain_seconds: float = 1.0) -> None:
        """Wait briefly for in-flight AppSync background publishes during shutdown."""
        if not self._tasks:
            return
        pending = list(self._tasks)
        _, still_running = await asyncio.wait(pending, timeout=drain_seconds)
        for task in still_running:
            task.cancel()


def build_subtitle_publisher(redis_client: aioredis.Redis | None) -> SubtitlePublisher:
    """Pick the bus publisher and wrap with AppSync Events fan-out when live AppSync is enabled."""
    hub = get_subtitle_hub()
    inner: SubtitlePublisher = (
        LocalSubtitlePublisher(hub)
        if redis_client is None or get_subtitle_relay() is None
        else RedisSubtitlePublisher(redis_client, hub)
    )
    appsync = get_appsync_client()
    if not isinstance(appsync, AwsAppSyncEventsClient):
        return inner
    return AppSyncFanoutSubtitlePublisher(inner, appsync, redis_client)


class SubtitleRelay:
    """One Pub/Sub connection per task, subscribed to rooms that have local subscribers."""

    def __init__(
        self,
        *,
        redis_factory: Callable[[], aioredis.Redis],
        hub: RoomSubtitleHub,
        poll_timeout_seconds: float = RELAY_POLL_TIMEOUT_SECONDS,
        liveness_ping_interval_seconds: float = RELAY_LIVENESS_PING_INTERVAL_SECONDS,
        liveness_timeout_seconds: float = RELAY_LIVENESS_TIMEOUT_SECONDS,
        backoff_base_seconds: float = RELAY_BACKOFF_BASE_SECONDS,
        backoff_max_seconds: float = RELAY_BACKOFF_MAX_SECONDS,
        room_status_loader: RoomStatusLoader | None = None,
    ) -> None:
        self._redis_factory = redis_factory
        self._hub = hub
        self._poll_timeout_seconds = poll_timeout_seconds
        self._liveness_ping_interval_seconds = liveness_ping_interval_seconds
        self._liveness_timeout_seconds = liveness_timeout_seconds
        self._backoff_base_seconds = backoff_base_seconds
        self._backoff_max_seconds = backoff_max_seconds
        self._room_status_loader = room_status_loader
        self._room_refs: dict[str, int] = {}
        self._pubsub: PubSub | None = None
        # Set when a SUBSCRIBE fails: the pump drops the connection so `_connect` rebuilds
        # every subscription (redis-py's silent reconnect would skip the failed channel).
        self._resubscribe_needed = False
        self._lock = asyncio.Lock()
        self._task: asyncio.Task[None] | None = None
        self._redis: aioredis.Redis | None = None
        self.connected = asyncio.Event()

    def subscribed_rooms(self) -> set[str]:
        return set(self._room_refs)

    async def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._run(), name="subtitle-relay")

    async def stop(self) -> None:
        task, self._task = self._task, None
        if task is not None:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
        if self._redis is not None:
            with contextlib.suppress(Exception):
                await self._redis.aclose()
            self._redis = None

    async def acquire_room(self, room_id: str) -> None:
        """Count a local subscriber; the first one subscribes this task to the room."""
        async with self._lock:
            count = self._room_refs.get(room_id, 0)
            self._room_refs[room_id] = count + 1
            if count == 0:
                await self._send_subscription("subscribe", room_id)

    async def release_room(self, room_id: str) -> None:
        """Drop a local subscriber; the last one unsubscribes this task from the room."""
        async with self._lock:
            count = self._room_refs.get(room_id, 0)
            if count <= 1:
                self._room_refs.pop(room_id, None)
                if count == 1:
                    await self._send_subscription("unsubscribe", room_id)
            else:
                self._room_refs[room_id] = count - 1

    async def _send_subscription(self, action: str, room_id: str) -> None:
        # While disconnected the run loop re-subscribes every counted room on reconnect.
        pubsub = self._pubsub
        if pubsub is None:
            return
        channel = subtitle_channel_key(room_id)
        try:
            if action == "subscribe":
                await pubsub.subscribe(channel)
            else:
                await pubsub.unsubscribe(channel)
        except (RedisError, OSError) as exc:
            logger.warning("Subtitle relay %s failed for room %s: %s", action, room_id, exc)
            if action == "subscribe":
                self._resubscribe_needed = True

    async def _run(self) -> None:
        attempt = 0
        has_connected_before = False
        while True:
            pubsub = None
            try:
                pubsub = await self._connect()
                if has_connected_before or attempt > 0:
                    await self._resync_local_subscribers()
                has_connected_before = True
                attempt = 0
                await self._pump(pubsub)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning("Subtitle relay connection lost: %s", exc)
            finally:
                self.connected.clear()
                self._pubsub = None
                if pubsub is not None:
                    with contextlib.suppress(Exception):
                        await pubsub.aclose()  # type: ignore[no-untyped-call]  # redis-py stub gap
            attempt += 1
            await asyncio.sleep(self._backoff_delay(attempt))

    async def _resync_local_subscribers(self) -> None:
        """Close ended rooms (4409) and trigger server RESYNC for active rooms."""
        rooms = self._hub.room_ids()
        if not rooms:
            return
        statuses: dict[str, str] = {}
        if self._room_status_loader is not None:
            try:
                statuses = await asyncio.wait_for(
                    self._room_status_loader(rooms),
                    timeout=RELAY_ROOM_STATUS_TIMEOUT_SECONDS,
                )
            except Exception as exc:
                logger.warning("Subtitle relay room status lookup failed: %s", exc)
                statuses = {}
        for room_id in rooms:
            if statuses.get(room_id) in ENDED_ROOM_STATUSES:
                self._hub.close_room(room_id, WS_CLOSE_ROOM_ENDED, ROOM_ENDED_CLOSE_REASON)
            else:
                self._hub.request_resync(room_id)

    async def _connect(self) -> PubSub:
        if self._redis is None:
            self._redis = self._redis_factory()
        pubsub = self._redis.pubsub(ignore_subscribe_messages=True)
        async with self._lock:
            channels = [subtitle_channel_key(room_id) for room_id in self._room_refs]
            # PING opens the connection so connect/AUTH errors surface here; liveness of the
            # established connection is checked by `_pump`.
            await pubsub.ping()
            if channels:
                await pubsub.subscribe(*channels)
            self._resubscribe_needed = False
            self._pubsub = pubsub
        self.connected.set()
        return pubsub

    async def _pump(self, pubsub: PubSub) -> None:
        loop = asyncio.get_running_loop()
        last_seen = last_ping = loop.time()
        while True:
            if self._resubscribe_needed:
                raise RelayConnectionLostError("Subtitle relay subscription failed")
            now = loop.time()
            if not pubsub.subscribed:
                # Nothing to lose while unsubscribed; a PING reply outside subscribed mode
                # is not a Pub/Sub message, so liveness is only tracked with subscriptions.
                last_seen = last_ping = now
            elif now - last_seen > self._liveness_timeout_seconds:
                raise RelayConnectionLostError("Subtitle relay liveness check timed out")
            elif now - last_ping >= self._liveness_ping_interval_seconds:
                last_ping = now
                await pubsub.ping(RELAY_LIVENESS_PING_MESSAGE)
            message = await pubsub.get_message(
                ignore_subscribe_messages=True, timeout=self._poll_timeout_seconds
            )
            if message is None:
                continue
            last_seen = loop.time()
            if message.get("type") == "message":
                await self._dispatch(message)

    async def _dispatch(self, message: dict[str, Any]) -> None:
        channel = message.get("channel")
        data = message.get("data")
        if not isinstance(data, (str, bytes)):
            return
        if isinstance(channel, bytes):
            channel = channel.decode("utf-8", "replace")
        room_id = _room_id_from_channel(str(channel))
        if room_id is None:
            return
        try:
            envelope = json.loads(data)
        except (TypeError, ValueError):
            logger.warning("Dropping malformed subtitle bus message for room %s", room_id)
            return
        if isinstance(envelope, dict):
            await deliver_envelope(self._hub, room_id, envelope)

    def _backoff_delay(self, attempt: int) -> float:
        ceiling = min(self._backoff_max_seconds, self._backoff_base_seconds * (2 ** (attempt - 1)))
        return random.uniform(ceiling / 2, ceiling)  # noqa: S311 - jitter, not security


def _relay_redis_factory() -> aioredis.Redis:
    # No socket_timeout: a Pub/Sub connection is idle between messages by design. A dead
    # connection is caught by the relay's own PING/PONG liveness check (`_pump`), with TCP
    # keepalive as a backstop.
    return aioredis.from_url(
        get_settings().redis.url,
        decode_responses=True,
        socket_connect_timeout=2.0,
        socket_keepalive=True,
    )


# Only deployed environments run several ECS tasks; local and test runs are one process.
_BUS_ENVIRONMENTS = frozenset({"dev", "staging", "production"})


def subtitle_bus_enabled(env: str) -> bool:
    """Whether subtitles must cross processes via Redis Pub/Sub in `env`."""
    return env in _BUS_ENVIRONMENTS


_subtitle_relay: SubtitleRelay | None = None


def get_subtitle_relay() -> SubtitleRelay | None:
    """Return the task's running relay, or None when subtitles stay in-process."""
    return _subtitle_relay


async def _load_room_statuses(room_ids: list[str]) -> dict[str, str]:
    session_factory = get_session_factory()
    async with session_factory() as db:
        return await RoomRepository(db).get_statuses(room_ids)


async def start_subtitle_relay() -> SubtitleRelay:
    """Start the task-wide relay (FastAPI lifespan, outside `ENV=test`)."""
    global _subtitle_relay
    if _subtitle_relay is None:
        _subtitle_relay = SubtitleRelay(
            redis_factory=_relay_redis_factory,
            hub=get_subtitle_hub(),
            room_status_loader=_load_room_statuses,
        )
        await _subtitle_relay.start()
    return _subtitle_relay


async def stop_subtitle_relay() -> None:
    """Stop the relay during shutdown."""
    global _subtitle_relay
    relay, _subtitle_relay = _subtitle_relay, None
    if relay is not None:
        await relay.stop()
