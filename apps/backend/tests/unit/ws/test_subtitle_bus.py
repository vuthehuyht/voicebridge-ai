"""Unit tests for the cross-instance subtitle bus (spec 03 §2.4, phase 1)."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import fakeredis
import pytest
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import RedisError

from app.ws import subtitle_bus as bus_mod
from app.ws.subtitle_bus import (
    RELAY_RESYNC_CLOSE_REASON,
    ROOM_ENDED_CLOSE_REASON,
    WS_CLOSE_ROOM_ENDED,
    WS_CLOSE_SERVICE_RESTART,
    LocalSubtitlePublisher,
    RedisSubtitlePublisher,
    SubtitleRelay,
    build_subtitle_publisher,
    deliver_envelope,
    subtitle_bus_enabled,
    subtitle_channel_key,
)
from app.ws.subtitle_hub import RoomSubtitleHub


def _segment(text: str, *, is_final: bool = True) -> dict[str, object]:
    return {"event": "SUBTITLE_SEGMENT", "translatedText": text, "isFinal": is_final}


async def _next(queue: asyncio.Queue[dict[str, object]]) -> dict[str, object]:
    return await asyncio.wait_for(queue.get(), timeout=2.0)


def _relay(server: fakeredis.FakeServer, hub: RoomSubtitleHub) -> SubtitleRelay:
    return SubtitleRelay(
        redis_factory=lambda: fakeredis.aioredis.FakeRedis(
            server=server, decode_responses=True
        ),
        hub=hub,
        poll_timeout_seconds=0.05,
        backoff_base_seconds=0.01,
        backoff_max_seconds=0.02,
    )


def test_channel_key_is_hash_tagged_per_room() -> None:
    assert subtitle_channel_key("rm_1") == "room:{rm_1}:subtitles"


def test_bus_runs_only_in_deployed_environments() -> None:
    assert subtitle_bus_enabled("dev")
    assert subtitle_bus_enabled("staging")
    assert subtitle_bus_enabled("production")
    assert not subtitle_bus_enabled("local")
    assert not subtitle_bus_enabled("test")


async def test_deliver_envelope_routes_segments_by_language_and_room_events_to_all() -> None:
    hub = RoomSubtitleHub()
    en = hub.subscribe("rm", "en-US")
    ja = hub.subscribe("rm", "ja-JP")

    await deliver_envelope(
        hub, "rm", {"kind": "segment", "targetLang": "ja-JP", "payload": _segment("hi")}
    )
    assert await _next(ja.queue) == _segment("hi")
    assert en.queue.empty()

    paused = {"event": "ROOM_STATE_CHANGED", "status": "PAUSED"}
    await deliver_envelope(hub, "rm", {"kind": "room", "payload": paused})
    assert await _next(en.queue) == paused
    assert await _next(ja.queue) == paused


async def test_deliver_envelope_closes_room_sockets_on_room_ended() -> None:
    hub = RoomSubtitleHub()
    sub = hub.subscribe("rm", "en-US")
    other_room = hub.subscribe("rm_other", "en-US")

    await deliver_envelope(hub, "rm", {"kind": "room", "payload": {"event": "ROOM_ENDED"}})

    assert sub.close_requested.is_set()
    assert (sub.close_code, sub.close_reason) == (WS_CLOSE_ROOM_ENDED, ROOM_ENDED_CLOSE_REASON)
    assert sub.queue.empty()
    assert not other_room.close_requested.is_set()


@pytest.mark.parametrize(
    "envelope",
    [
        {"kind": "segment", "payload": _segment("no lang")},
        {"kind": "segment", "targetLang": "en-US", "payload": "not-a-dict"},
        {"kind": "unknown", "payload": _segment("x")},
    ],
)
async def test_deliver_envelope_ignores_malformed_envelopes(envelope: dict[str, Any]) -> None:
    hub = RoomSubtitleHub()
    sub = hub.subscribe("rm", "en-US")
    await deliver_envelope(hub, "rm", envelope)
    assert sub.queue.empty()


async def test_local_publisher_delivers_straight_to_hub() -> None:
    hub = RoomSubtitleHub()
    sub = hub.subscribe("rm", "en-US")
    publisher = LocalSubtitlePublisher(hub)

    await publisher.publish_segment("rm", "en-US", _segment("a"))
    await publisher.publish_room_event("rm", {"event": "QUOTA_EXHAUSTED"})

    assert await _next(sub.queue) == _segment("a")
    assert await _next(sub.queue) == {"event": "QUOTA_EXHAUSTED"}


async def test_redis_publisher_publishes_envelope_on_room_channel() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    pubsub = redis.pubsub(ignore_subscribe_messages=True)
    await pubsub.subscribe(subtitle_channel_key("rm"))
    hub = RoomSubtitleHub()
    local = hub.subscribe("rm", "en-US")
    publisher = RedisSubtitlePublisher(redis, hub)

    await publisher.publish_segment("rm", "en-US", _segment("hello"))

    message = None
    for _ in range(20):
        message = await pubsub.get_message(ignore_subscribe_messages=True, timeout=0.1)
        if message is not None:
            break
    assert message is not None
    assert json.loads(message["data"]) == {
        "kind": "segment",
        "targetLang": "en-US",
        "payload": _segment("hello"),
    }
    # Local listeners are reached through the relay, never directly (no duplicates).
    assert local.queue.empty()
    await pubsub.aclose()
    await redis.aclose()


async def test_redis_publisher_falls_back_to_local_hub_when_publish_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)

    async def broken_publish(*_args: object, **_kwargs: object) -> int:
        raise RedisConnectionError("connection reset")

    monkeypatch.setattr(redis, "publish", broken_publish)
    hub = RoomSubtitleHub()
    sub = hub.subscribe("rm", "en-US")
    publisher = RedisSubtitlePublisher(redis, hub)

    await publisher.publish_segment("rm", "en-US", _segment("still here"))
    await publisher.publish_room_event("rm", {"event": "ROOM_ENDED"})

    assert await _next(sub.queue) == _segment("still here")
    assert sub.close_code == WS_CLOSE_ROOM_ENDED
    await redis.aclose()


async def test_build_subtitle_publisher_uses_redis_only_when_relay_runs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    monkeypatch.setattr(bus_mod, "_subtitle_relay", None)
    assert isinstance(build_subtitle_publisher(redis), LocalSubtitlePublisher)

    relay = _relay(fakeredis.FakeServer(), RoomSubtitleHub())
    monkeypatch.setattr(bus_mod, "_subtitle_relay", relay)
    assert isinstance(build_subtitle_publisher(redis), RedisSubtitlePublisher)
    assert isinstance(build_subtitle_publisher(None), LocalSubtitlePublisher)
    await redis.aclose()


async def test_listener_on_another_instance_receives_subtitles_from_ingest_instance() -> None:
    server = fakeredis.FakeServer()
    hub_a, hub_b = RoomSubtitleHub(), RoomSubtitleHub()
    relay_a, relay_b = _relay(server, hub_a), _relay(server, hub_b)
    await relay_a.start()
    await relay_b.start()
    try:
        await asyncio.wait_for(relay_a.connected.wait(), 2.0)
        await asyncio.wait_for(relay_b.connected.wait(), 2.0)
        # The Listener is connected to instance B; the Host's ingest runs on instance A.
        listener = hub_b.subscribe("rm", "ja-JP")
        await relay_b.acquire_room("rm")
        publisher_a = RedisSubtitlePublisher(
            fakeredis.aioredis.FakeRedis(server=server, decode_responses=True), hub_a
        )

        await publisher_a.publish_segment("rm", "ja-JP", _segment("konnichiwa"))
        await publisher_a.publish_room_event("rm", {"event": "ROOM_STATE_CHANGED"})

        assert await _next(listener.queue) == _segment("konnichiwa")
        assert await _next(listener.queue) == {"event": "ROOM_STATE_CHANGED"}

        await publisher_a.publish_room_event("rm", {"event": "ROOM_ENDED"})
        await asyncio.wait_for(listener.close_requested.wait(), 2.0)
        assert listener.close_code == WS_CLOSE_ROOM_ENDED
    finally:
        await relay_a.stop()
        await relay_b.stop()


async def test_relay_reference_counts_room_subscriptions() -> None:
    server = fakeredis.FakeServer()
    hub = RoomSubtitleHub()
    relay = _relay(server, hub)
    sub = hub.subscribe("rm", "en-US")
    publisher = RedisSubtitlePublisher(
        fakeredis.aioredis.FakeRedis(server=server, decode_responses=True), RoomSubtitleHub()
    )
    await relay.start()
    try:
        await asyncio.wait_for(relay.connected.wait(), 2.0)
        await relay.acquire_room("rm")
        await relay.acquire_room("rm")
        await relay.release_room("rm")
        assert relay.subscribed_rooms() == {"rm"}

        await publisher.publish_segment("rm", "en-US", _segment("one left"))
        assert await _next(sub.queue) == _segment("one left")

        await relay.release_room("rm")
        await relay.release_room("rm")  # extra releases never go negative
        assert relay.subscribed_rooms() == set()
        await asyncio.sleep(0.1)
        await publisher.publish_segment("rm", "en-US", _segment("nobody listens"))
        await asyncio.sleep(0.2)
        assert sub.queue.empty()
    finally:
        await relay.stop()


async def test_relay_subscribes_rooms_acquired_before_connecting() -> None:
    server = fakeredis.FakeServer()
    hub = RoomSubtitleHub()
    sub = hub.subscribe("rm", "en-US")
    relay = _relay(server, hub)
    await relay.acquire_room("rm")
    await relay.start()
    try:
        await asyncio.wait_for(relay.connected.wait(), 2.0)
        publisher = RedisSubtitlePublisher(
            fakeredis.aioredis.FakeRedis(server=server, decode_responses=True), hub
        )
        await publisher.publish_segment("rm", "en-US", _segment("late join"))
        assert await _next(sub.queue) == _segment("late join")
    finally:
        await relay.stop()


async def test_relay_drops_malformed_messages_and_foreign_channels() -> None:
    hub = RoomSubtitleHub()
    sub = hub.subscribe("rm", "en-US")
    relay = _relay(fakeredis.FakeServer(), hub)

    await relay._dispatch({"channel": subtitle_channel_key("rm"), "data": "{not json"})
    await relay._dispatch({"channel": "other:channel", "data": "{}"})
    await relay._dispatch({"channel": subtitle_channel_key("rm"), "data": None})
    await relay._dispatch({"channel": subtitle_channel_key("rm").encode(), "data": "[]"})

    assert sub.queue.empty()


async def test_relay_reconnect_asks_local_subscribers_to_resync() -> None:
    server = fakeredis.FakeServer()
    hub = RoomSubtitleHub()
    sub = hub.subscribe("rm", "en-US")
    relay = _relay(server, hub)
    await relay.acquire_room("rm")
    await relay.start()
    try:
        await asyncio.wait_for(relay.connected.wait(), 2.0)
        assert not sub.close_requested.is_set()

        # Drop the Pub/Sub connection: events published meanwhile are lost for good.
        server.connected = False
        for _ in range(200):
            if not relay.connected.is_set():
                break
            await asyncio.sleep(0.01)
        assert not relay.connected.is_set()
        server.connected = True
        await asyncio.wait_for(relay.connected.wait(), 2.0)

        await asyncio.wait_for(sub.close_requested.wait(), 2.0)
        assert (sub.close_code, sub.close_reason) == (
            WS_CLOSE_SERVICE_RESTART,
            RELAY_RESYNC_CLOSE_REASON,
        )
    finally:
        await relay.stop()


async def test_relay_logs_subscription_errors_without_raising() -> None:
    hub = RoomSubtitleHub()
    relay = _relay(fakeredis.FakeServer(), hub)

    class _BrokenPubSub:
        async def subscribe(self, *_channels: str) -> None:
            raise RedisError("boom")

    relay._pubsub = _BrokenPubSub()  # type: ignore[assignment]
    await relay.acquire_room("rm")
    assert relay.subscribed_rooms() == {"rm"}
    # The pump then drops the connection so `_connect` re-subscribes every counted room.
    assert relay._resubscribe_needed is True


class _SilentPubSub:
    """A half-open connection: subscribed, writes succeed, nothing ever comes back."""

    subscribed = True

    def __init__(self, replies: list[dict[str, Any] | None] | None = None) -> None:
        self.pings: list[str | None] = []
        self._replies = list(replies or [])

    async def ping(self, message: str | None = None) -> None:
        self.pings.append(message)

    async def get_message(self, **kwargs: Any) -> dict[str, Any] | None:
        # Mirrors redis-py: wait up to `timeout` seconds for a reply.
        await asyncio.sleep(float(kwargs.get("timeout", 0.0)))
        return self._replies.pop(0) if self._replies else None


def _liveness_relay(*, timeout: float) -> SubtitleRelay:
    return SubtitleRelay(
        redis_factory=lambda: fakeredis.aioredis.FakeRedis(decode_responses=True),
        hub=RoomSubtitleHub(),
        poll_timeout_seconds=0.01,
        liveness_ping_interval_seconds=0.02,
        liveness_timeout_seconds=timeout,
    )


async def test_relay_pump_reconnects_when_a_subscribed_connection_goes_silent() -> None:
    relay = _liveness_relay(timeout=0.1)
    pubsub = _SilentPubSub()

    with pytest.raises(bus_mod.RelayConnectionLostError, match="liveness"):
        await asyncio.wait_for(relay._pump(pubsub), timeout=2.0)  # type: ignore[arg-type]
    assert bus_mod.RELAY_LIVENESS_PING_MESSAGE in pubsub.pings


async def test_relay_pump_treats_pong_replies_as_proof_of_life() -> None:
    relay = _liveness_relay(timeout=0.1)
    pong = {"type": "pong", "channel": None, "data": bus_mod.RELAY_LIVENESS_PING_MESSAGE}
    # Replies keep arriving for ~0.3s (3x the timeout) before the line goes silent.
    pubsub = _SilentPubSub(replies=[pong if i % 3 == 0 else None for i in range(30)])
    started = asyncio.get_running_loop().time()

    with pytest.raises(bus_mod.RelayConnectionLostError):
        await asyncio.wait_for(relay._pump(pubsub), timeout=3.0)  # type: ignore[arg-type]
    assert asyncio.get_running_loop().time() - started >= 0.3


async def test_relay_pump_skips_liveness_while_unsubscribed() -> None:
    relay = _liveness_relay(timeout=0.05)
    pubsub = _SilentPubSub()
    pubsub.subscribed = False  # type: ignore[misc]

    with pytest.raises(TimeoutError):
        await asyncio.wait_for(relay._pump(pubsub), timeout=0.3)  # type: ignore[arg-type]
    assert pubsub.pings == []


async def test_relay_pump_reconnects_after_a_failed_subscribe() -> None:
    relay = _liveness_relay(timeout=10.0)
    relay._resubscribe_needed = True

    with pytest.raises(bus_mod.RelayConnectionLostError, match="subscription"):
        await relay._pump(_SilentPubSub())  # type: ignore[arg-type]


async def test_relay_resync_closes_are_spread_over_the_configured_window() -> None:
    server = fakeredis.FakeServer()
    hub = RoomSubtitleHub()
    subs = [hub.subscribe("rm", "en-US") for _ in range(20)]
    relay = SubtitleRelay(
        redis_factory=lambda: fakeredis.aioredis.FakeRedis(
            server=server, decode_responses=True
        ),
        hub=hub,
        poll_timeout_seconds=0.05,
        resync_close_spread_seconds=4.0,
        backoff_base_seconds=0.01,
        backoff_max_seconds=0.02,
    )
    await relay.acquire_room("rm")
    await relay.start()
    try:
        await asyncio.wait_for(relay.connected.wait(), 2.0)
        server.connected = False
        for _ in range(200):
            if not relay.connected.is_set():
                break
            await asyncio.sleep(0.01)
        server.connected = True
        await asyncio.wait_for(subs[0].close_requested.wait(), 2.0)

        delays = [sub.close_delay_seconds for sub in subs]
        assert all(0.0 <= delay <= 4.0 for delay in delays)
        assert len(set(delays)) > 1
    finally:
        await relay.stop()


async def test_start_and_stop_subtitle_relay_singleton(monkeypatch: pytest.MonkeyPatch) -> None:
    server = fakeredis.FakeServer()
    monkeypatch.setattr(bus_mod, "_subtitle_relay", None)
    monkeypatch.setattr(
        bus_mod,
        "_relay_redis_factory",
        lambda: fakeredis.aioredis.FakeRedis(server=server, decode_responses=True),
    )

    relay = await bus_mod.start_subtitle_relay()
    assert bus_mod.get_subtitle_relay() is relay
    assert await bus_mod.start_subtitle_relay() is relay
    await asyncio.wait_for(relay.connected.wait(), 2.0)

    await bus_mod.stop_subtitle_relay()
    assert bus_mod.get_subtitle_relay() is None
    await bus_mod.stop_subtitle_relay()  # idempotent
