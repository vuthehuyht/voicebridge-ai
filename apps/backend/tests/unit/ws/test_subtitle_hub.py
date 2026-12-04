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
