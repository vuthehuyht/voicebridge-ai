"""Unit tests for RoomSubtitleHub pub/sub and instant language switching."""

from __future__ import annotations

import pytest

from app.ws.subtitle_hub import RoomSubtitleHub


@pytest.mark.asyncio
async def test_subtitle_hub_publishes_and_switches_language_in_place() -> None:
    hub = RoomSubtitleHub()
    sub_en = hub.subscribe("rm_hub", "en-US")
    sub_ja = hub.subscribe("rm_hub", "ja-JP")

    delivered_en = await hub.publish(
        "rm_hub",
        "en-US",
        {"event": "SUBTITLE_SEGMENT", "targetLang": "en-US", "translatedText": "Hello"},
    )
    assert delivered_en == 1
    assert sub_en.queue.get_nowait()["translatedText"] == "Hello"
    assert sub_ja.queue.empty()

    # Instant language switch for sub_en -> ja-JP
    hub.switch_lang(sub_en, "ja-JP")
    delivered_ja = await hub.publish(
        "rm_hub",
        "ja-JP",
        {"event": "SUBTITLE_SEGMENT", "targetLang": "ja-JP", "translatedText": "こんにちは"},
    )
    assert delivered_ja == 2
    assert sub_en.queue.get_nowait()["translatedText"] == "こんにちは"
    assert sub_ja.queue.get_nowait()["translatedText"] == "こんにちは"

    hub.unsubscribe("rm_hub", sub_en)
    hub.unsubscribe("rm_hub", sub_ja)
    assert await hub.publish("rm_hub", "ja-JP", {"event": "SUBTITLE_SEGMENT"}) == 0


@pytest.mark.asyncio
async def test_subtitle_hub_broadcast_room_delivers_to_all_languages() -> None:
    hub = RoomSubtitleHub()
    sub_en = hub.subscribe("rm_bcast", "en-US")
    sub_vi = hub.subscribe("rm_bcast", "vi-VN")

    delivered = await hub.broadcast_room(
        "rm_bcast",
        {"event": "GRACEFUL_DEGRADATION", "roomId": "rm_bcast"},
    )
    assert delivered == 2
    assert sub_en.queue.get_nowait()["event"] == "GRACEFUL_DEGRADATION"
    assert sub_vi.queue.get_nowait()["event"] == "GRACEFUL_DEGRADATION"


def test_try_subscribe_enforces_per_listener_limit_and_releases_on_unsubscribe() -> None:
    with pytest.raises(ValueError, match=">= 1"):
        RoomSubtitleHub(max_connections_per_listener=0)

    hub = RoomSubtitleHub(max_connections_per_listener=2)
    assert hub.count_listener_connections("rm_missing", "lst_1") == 0

    s1 = hub.try_subscribe("rm_cap", "en-US", listener_id="lst_1")
    s2 = hub.try_subscribe("rm_cap", "ja-JP", listener_id="lst_1")
    assert s1 is not None and s2 is not None
    assert hub.count_listener_connections("rm_cap", "lst_1") == 2

    # 3rd connection for the same listener_id is rejected
    assert hub.try_subscribe("rm_cap", "en-US", listener_id="lst_1") is None

    # Another listener_id and Host (listener_id=None) are unaffected
    other = hub.try_subscribe("rm_cap", "en-US", listener_id="lst_2")
    host1 = hub.try_subscribe("rm_cap", "en-US", listener_id=None)
    host2 = hub.try_subscribe("rm_cap", "en-US", listener_id=None)
    host3 = hub.try_subscribe("rm_cap", "en-US", listener_id=None)
    assert other is not None
    assert host1 is not None and host2 is not None and host3 is not None

    # Disconnecting frees a slot for lst_1
    hub.unsubscribe("rm_cap", s1)
    assert hub.count_listener_connections("rm_cap", "lst_1") == 1
    s3 = hub.try_subscribe("rm_cap", "en-US", listener_id="lst_1")
    assert s3 is not None


@pytest.mark.asyncio
async def test_subtitle_hub_queue_overflow_preserves_finals_and_control_events() -> None:
    hub = RoomSubtitleHub()
    sub = hub.subscribe("rm_overflow", "en-US")
    maxsize = sub.queue.maxsize
    assert maxsize == 256

    # Fill queue: 1 Final + 1 control event at head, then 254 Partials.
    await hub.publish(
        "rm_overflow", "en-US", {"event": "SUBTITLE_SEGMENT", "isFinal": True, "seq": 1}
    )
    await hub.broadcast_room("rm_overflow", {"event": "GRACEFUL_DEGRADATION"})
    for idx in range(maxsize - 2):
        await hub.publish(
            "rm_overflow",
            "en-US",
            {"event": "SUBTITLE_SEGMENT", "isFinal": False, "seq": idx + 2},
        )
    assert sub.queue.full()

    # Incoming Partial must evict the oldest Partial (seq=2), NOT Final (seq=1) or control event.
    delivered = await hub.publish(
        "rm_overflow", "en-US", {"event": "SUBTITLE_SEGMENT", "isFinal": False, "seq": 999}
    )
    assert delivered == 1

    items: list[dict[str, object]] = []
    while not sub.queue.empty():
        items.append(sub.queue.get_nowait())
    assert items[0]["seq"] == 1
    assert items[1]["event"] == "GRACEFUL_DEGRADATION"
    assert all(item.get("seq") != 2 for item in items)
    assert items[-1]["seq"] == 999

    # When queue is 100% Finals/control, incoming Partial is dropped without evicting any Final.
    for idx in range(maxsize):
        await hub.publish(
            "rm_overflow", "en-US", {"event": "SUBTITLE_SEGMENT", "isFinal": True, "seq": idx}
        )
    assert sub.queue.full()

    dropped = await hub.publish(
        "rm_overflow", "en-US", {"event": "SUBTITLE_SEGMENT", "isFinal": False, "seq": 777}
    )
    assert dropped == 0
    kept = []
    while not sub.queue.empty():
        kept.append(sub.queue.get_nowait())
    assert len(kept) == maxsize
    assert kept[0]["seq"] == 0
    assert all(item.get("isFinal") is True for item in kept)

    # When queue is 100% Finals/control and a new Final arrives, close slow subscriber with 1013
    # instead of dropping any Final.
    for idx in range(maxsize):
        await hub.publish(
            "rm_overflow", "en-US", {"event": "SUBTITLE_SEGMENT", "isFinal": True, "seq": idx}
        )
    delivered_final = await hub.publish(
        "rm_overflow", "en-US", {"event": "SUBTITLE_SEGMENT", "isFinal": True, "seq": 888}
    )
    assert delivered_final == 0
    assert sub.close_requested.is_set()
    assert sub.close_code == 1013
    assert sub.queue.qsize() == maxsize
    # Once closing with 1013, even a Partial or drained slot must not accept new items.
    assert (
        await hub.publish(
            "rm_overflow", "en-US", {"event": "SUBTITLE_SEGMENT", "isFinal": False, "seq": 889}
        )
        == 0
    )
    after_final: list[dict[str, object]] = []
    while not sub.queue.empty():
        after_final.append(sub.queue.get_nowait())
    assert len(after_final) == maxsize
    assert after_final[0]["seq"] == 0
    assert after_final[-1]["seq"] == maxsize - 1


def test_close_room_requests_close_for_that_room_only_and_first_request_wins() -> None:
    hub = RoomSubtitleHub()
    a1 = hub.subscribe("rm_a", "en")
    a2 = hub.subscribe("rm_a", "ja")
    b1 = hub.subscribe("rm_b", "en")

    assert hub.close_room("rm_a", 4409, "Room has ended") == 2
    assert hub.close_room("rm_missing", 4409, "x") == 0
    assert a1.close_requested.is_set() and a2.close_requested.is_set()
    assert not b1.close_requested.is_set()

    # A later request never overrides the reason the client already has to act on.
    a1.request_close(1012, "Subtitle bus reconnected")
    assert (a1.close_code, a1.close_reason) == (4409, "Room has ended")


async def test_pending_join_does_not_wake_during_overflow_eviction() -> None:
    import asyncio

    hub = RoomSubtitleHub()
    sub = hub.subscribe("rm", "en")
    for i in range(256):
        await hub.publish("rm", "en", {"isFinal": i != 0, "i": i})
    waiter = asyncio.create_task(sub.queue.join())
    await asyncio.sleep(0)

    # Overflow evicts the one queued Partial; Finals are still pending, so join() must wait.
    await hub.publish("rm", "en", {"isFinal": True, "i": 256})
    await asyncio.sleep(0.01)

    assert not waiter.done()
    assert sub.queue.qsize() == 256
    waiter.cancel()


async def test_queue_join_completes_after_overflow_evictions() -> None:
    import asyncio

    hub = RoomSubtitleHub()
    sub = hub.subscribe("rm", "en")
    for i in range(300):
        await hub.publish("rm", "en", {"isFinal": i % 2 == 0, "i": i})

    # Drain like the WebSocket send loop; evicted items must not leave join() waiting.
    while not sub.queue.empty():
        sub.queue.get_nowait()
        sub.queue.task_done()
    await asyncio.wait_for(sub.queue.join(), timeout=1.0)


def test_request_resync_flags_every_local_subscriber_of_the_room() -> None:
    hub = RoomSubtitleHub()
    a1 = hub.subscribe("A", "en-US")
    a2 = hub.subscribe("A", "ja-JP")
    b1 = hub.subscribe("B", "en-US")

    assert hub.request_resync("A") == 2
    assert a1.resync_requested.is_set()
    assert a2.resync_requested.is_set()
    assert not b1.resync_requested.is_set()
    assert hub.request_resync("missing") == 0


def test_close_all_signals_every_subscriber_across_rooms() -> None:
    hub = RoomSubtitleHub()
    s1 = hub.subscribe("rm_1", "en-US")
    s2 = hub.subscribe("rm_2", "ja-JP")

    closed = hub.close_all(1012, "Server shutting down")
    assert closed == 2
    assert s1.close_requested.is_set()
    assert s1.close_code == 1012
    assert s1.close_reason == "Server shutting down"
    assert s2.close_requested.is_set()
    assert s2.close_code == 1012
