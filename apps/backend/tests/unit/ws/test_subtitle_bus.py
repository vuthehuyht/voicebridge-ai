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
    ROOM_ENDED_CLOSE_REASON,
    WS_CLOSE_ROOM_ENDED,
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

        await asyncio.wait_for(sub.resync_requested.wait(), 2.0)
        assert not sub.close_requested.is_set()
        assert sub.close_code is None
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


async def test_relay_reconnect_closes_rooms_that_ended_meanwhile_with_4409() -> None:
    server = fakeredis.FakeServer()
    hub = RoomSubtitleHub()
    sub_ended = hub.subscribe("rm-a", "en-US")
    sub_active = hub.subscribe("rm-b", "en-US")

    async def loader(_ids: list[str]) -> dict[str, str]:
        return {"rm-a": "ENDED", "rm-b": "ACTIVE"}

    relay = SubtitleRelay(
        redis_factory=lambda: fakeredis.aioredis.FakeRedis(
            server=server, decode_responses=True
        ),
        hub=hub,
        poll_timeout_seconds=0.05,
        backoff_base_seconds=0.01,
        backoff_max_seconds=0.02,
        room_status_loader=loader,
    )
    await relay.acquire_room("rm-a")
    await relay.acquire_room("rm-b")
    await relay.start()
    try:
        await asyncio.wait_for(relay.connected.wait(), 2.0)
        server.connected = False
        for _ in range(200):
            if not relay.connected.is_set():
                break
            await asyncio.sleep(0.01)
        server.connected = True
        await asyncio.wait_for(sub_ended.close_requested.wait(), 2.0)
        await asyncio.wait_for(sub_active.resync_requested.wait(), 2.0)

        assert (sub_ended.close_code, sub_ended.close_reason) == (
            WS_CLOSE_ROOM_ENDED,
            ROOM_ENDED_CLOSE_REASON,
        )
        assert not sub_active.close_requested.is_set()
    finally:
        await relay.stop()


async def test_relay_reconnect_resyncs_when_status_loader_fails() -> None:
    server = fakeredis.FakeServer()
    hub = RoomSubtitleHub()
    sub = hub.subscribe("rm-err", "en-US")

    async def broken_loader(_ids: list[str]) -> dict[str, str]:
        raise RuntimeError("db unavailable")

    relay = SubtitleRelay(
        redis_factory=lambda: fakeredis.aioredis.FakeRedis(
            server=server, decode_responses=True
        ),
        hub=hub,
        poll_timeout_seconds=0.05,
        backoff_base_seconds=0.01,
        backoff_max_seconds=0.02,
        room_status_loader=broken_loader,
    )
    await relay.acquire_room("rm-err")
    await relay.start()
    try:
        await asyncio.wait_for(relay.connected.wait(), 2.0)
        server.connected = False
        for _ in range(200):
            if not relay.connected.is_set():
                break
            await asyncio.sleep(0.01)
        server.connected = True
        await asyncio.wait_for(sub.resync_requested.wait(), 2.0)
        assert not sub.close_requested.is_set()
    finally:
        await relay.stop()


async def test_listener_on_other_instance_catches_up_after_relay_reconnect() -> None:
    from app.services.transcript_log import TranscriptLog, TranscriptRecord
    from app.ws.v1.subscribe import _serve_subtitle_subscriber

    class _StubSocket:
        def __init__(self) -> None:
            self.sent: list[dict[str, object]] = []
            self._idle = asyncio.Event()

        async def send_json(self, payload: dict[str, object]) -> None:
            self.sent.append(payload)

        async def receive(self) -> dict[str, object]:
            await self._idle.wait()
            return {"type": "websocket.disconnect"}

        async def close(self, code: int = 1000, reason: str = "") -> None:
            self._idle.set()

    server = fakeredis.FakeServer()
    redis_a = fakeredis.aioredis.FakeRedis(server=server, decode_responses=True)
    redis_b = fakeredis.aioredis.FakeRedis(server=server, decode_responses=True)
    hub_a = RoomSubtitleHub()
    hub_b = RoomSubtitleHub()
    pub_a = RedisSubtitlePublisher(redis_a, hub_a)
    relay_b = _relay(server, hub_b)

    sub_b = hub_b.subscribe("rm-multi", "en-US")
    await relay_b.acquire_room("rm-multi")
    await relay_b.start()
    ws = _StubSocket()
    serve_task = asyncio.create_task(
        _serve_subtitle_subscriber(
            ws,  # type: ignore[arg-type]
            hub_b,
            sub_b,
            "rm-multi",
            "en-US",
            {"en-US"},
            redis_client=redis_b,
            listener_id=None,
        )
    )
    try:
        await asyncio.wait_for(relay_b.connected.wait(), 2.0)
        log = TranscriptLog(redis_a)
        rec1 = TranscriptRecord("seg-1", 1, 2, "vi", "một", {"en-US": "one"}, 1000)
        await log.upsert("rm-multi", rec1)
        await pub_a.publish_segment("rm-multi", "en-US", rec1.to_segment("rm-multi", "en-US"))
        for _ in range(100):
            if any(m.get("seqStart") == 1 for m in ws.sent):
                break
            await asyncio.sleep(0.01)

        # Disconnect relay B, write seq=2 while down, then reconnect relay B.
        server.connected = False
        for _ in range(200):
            if not relay_b.connected.is_set():
                break
            await asyncio.sleep(0.01)
        server.connected = True
        rec2 = TranscriptRecord("seg-2", 2, 3, "vi", "hai", {"en-US": "two"}, 2000)
        await log.upsert("rm-multi", rec2)
        await asyncio.wait_for(relay_b.connected.wait(), 2.0)

        for _ in range(100):
            if any(m.get("seqStart") == 2 and m.get("replay") is True for m in ws.sent):
                break
            await asyncio.sleep(0.02)
        assert any(m.get("seqStart") == 2 and m.get("replay") is True for m in ws.sent)
    finally:
        hub_b.close_room("rm-multi", 4409, "Room has ended")
        await asyncio.wait_for(serve_task, 2.0)
        await relay_b.stop()
        await redis_a.aclose()
        await redis_b.aclose()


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


async def test_relay_resyncs_listeners_who_joined_during_initial_outage() -> None:
    server = fakeredis.FakeServer()
    server.connected = False
    hub = RoomSubtitleHub()
    sub = hub.subscribe("rm-init-outage", "en-US")
    relay = _relay(server, hub)
    await relay.acquire_room("rm-init-outage")
    await relay.start()
    try:
        # Wait long enough for initial connect attempt to fail (attempt > 0)
        await asyncio.sleep(0.05)
        assert not sub.resync_requested.is_set()

        server.connected = True
        await asyncio.wait_for(relay.connected.wait(), 2.0)
        await asyncio.wait_for(sub.resync_requested.wait(), 2.0)
    finally:
        await relay.stop()


async def test_appsync_fanout_publisher_delivers_segments_and_control_events() -> None:
    from app.integrations.appsync import MockAppSyncClient
    from app.ws.subtitle_bus import AppSyncFanoutSubtitlePublisher

    server = fakeredis.FakeServer()
    redis = fakeredis.aioredis.FakeRedis(server=server, decode_responses=True)
    hub = RoomSubtitleHub()
    sub = hub.subscribe("rm-appsync", "vi-VN")
    appsync = MockAppSyncClient()
    pub = AppSyncFanoutSubtitlePublisher(LocalSubtitlePublisher(hub), appsync, redis)

    await pub.publish_segment("rm-appsync", "vi-VN", _segment("Xin chào"))
    await pub.publish_room_event(
        "rm-appsync", {"event": "ROOM_STATE_CHANGED", "roomId": "rm-appsync", "status": "PAUSED"}
    )
    await pub.drain(drain_seconds=2.0)

    assert (await _next(sub.queue))["translatedText"] == "Xin chào"
    assert (await _next(sub.queue))["event"] == "ROOM_STATE_CHANGED"
    assert len(appsync.published_events) == 2
    by_lang = {ev["targetLang"]: ev for ev in appsync.published_events}
    assert by_lang["vi-VN"]["channel"].startswith("/rooms/rm-appsync/")
    assert by_lang["vi-VN"]["channel"].endswith("/lang/vi-VN")
    assert by_lang["*"]["channel"].endswith("/control")
    await redis.aclose()


async def test_appsync_fanout_publisher_tolerates_appsync_failure() -> None:
    from app.integrations.appsync import MockAppSyncClient
    from app.ws.subtitle_bus import AppSyncFanoutSubtitlePublisher

    class _BrokenAppSync(MockAppSyncClient):
        async def publish_subtitle_event(self, *args: Any, **kwargs: Any) -> bool:
            _ = (args, kwargs)
            raise RuntimeError("AppSync HTTP 500")

    hub = RoomSubtitleHub()
    sub = hub.subscribe("rm-fail", "en-US")
    pub = AppSyncFanoutSubtitlePublisher(LocalSubtitlePublisher(hub), _BrokenAppSync(), None)

    await pub.publish_segment("rm-fail", "en-US", _segment("Hello"))
    await pub.drain(drain_seconds=2.0)
    assert (await _next(sub.queue))["translatedText"] == "Hello"


async def test_appsync_fanout_publisher_caches_channel_secret_and_evicts_on_room_ended(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.integrations.appsync import MockAppSyncClient
    from app.ws.subtitle_bus import AppSyncFanoutSubtitlePublisher

    calls = 0

    async def fake_secret(_redis: Any, room_id: str) -> str:
        nonlocal calls
        calls += 1
        return f"sec-{room_id}-{calls}"

    monkeypatch.setattr(bus_mod, "get_or_create_room_channel_secret", fake_secret)

    server = fakeredis.FakeServer()
    redis = fakeredis.aioredis.FakeRedis(server=server, decode_responses=True)
    hub = RoomSubtitleHub()
    appsync = MockAppSyncClient()
    pub = AppSyncFanoutSubtitlePublisher(LocalSubtitlePublisher(hub), appsync, redis)

    await pub.publish_segment("rm-cache", "vi-VN", _segment("One"))
    await pub.publish_segment("rm-cache", "en-US", _segment("Two"))
    await pub.drain(drain_seconds=2.0)
    assert calls == 1
    assert all(
        ev["channel"].startswith("/rooms/rm-cache/sec-rm-cache-1/")
        for ev in appsync.published_events
    )

    await pub.publish_room_event(
        "rm-cache", {"event": "ROOM_ENDED", "roomId": "rm-cache", "status": "ENDED"}
    )
    assert "rm-cache" not in pub._secret_cache
    await redis.aclose()
