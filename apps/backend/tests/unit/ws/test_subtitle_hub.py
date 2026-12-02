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
