"""Unit tests for RealtimeTranslationPipeline and PartialTranslationDebouncer."""

from __future__ import annotations

import pytest

from app.integrations.translate import MockTranslateClient
from app.services.translation_pipeline import (
    PartialTranslationDebouncer,
    RealtimeTranslationPipeline,
)


def test_partial_debouncer_enforces_300ms_or_3_words_and_always_allows_final() -> None:
    debouncer = PartialTranslationDebouncer(min_interval_ms=300, min_word_delta=3)

    # First partial for segment always passes
    assert debouncer.should_translate("seg-1", "Xin chào", is_final=False, now_ms=1000) is True
    # Too soon (100ms) and only +1 word -> debounced
    assert debouncer.should_translate("seg-1", "Xin chào các", is_final=False, now_ms=1100) is False
    # Still <300ms (200ms) but +3 words from last translated (2 -> 5 words) -> allowed
    assert (
        debouncer.should_translate("seg-1", "Xin chào các bạn hôm", is_final=False, now_ms=1200)
        is True
    )
    # 300ms elapsed with +1 word -> allowed
    assert (
        debouncer.should_translate("seg-1", "Xin chào các bạn hôm nay", is_final=False, now_ms=1500)
        is True
    )
    # Final always allowed even 10ms later with 0 new words
    assert (
        debouncer.should_translate("seg-1", "Xin chào các bạn hôm nay", is_final=True, now_ms=1510)
        is True
    )


@pytest.mark.asyncio
async def test_pipeline_translates_multiple_targets_in_parallel_and_isolates_errors() -> None:
    mock_mt = MockTranslateClient(raise_for_langs={"ja-JP"})
    billed: list[int] = []
    pipeline = RealtimeTranslationPipeline(
        translate_client=mock_mt,
        on_billed_chars=billed.append,
    )

    translations = await pipeline.translate_segment(
        segment_id="seg-2",
        text="Xin chào mọi người",
        is_final=True,
        source_lang="vi-VN",
        target_langs=["en-US", "ja-JP", "ko-KR", "en-US", "vi-VN"],
        now_ms=2000,
    )

    assert translations == {
        "vi-VN": "Xin chào mọi người",
        "en-US": "[en-US] Xin chào mọi người",
        "ko-KR": "[ko-KR] Xin chào mọi người",
    }
    # vi-VN skipped MT (same as source) and duplicate en-US deduplicated -> 3 calls total
    called_targets = {c["target_lang"] for c in mock_mt.calls}
    assert called_targets == {"en-US", "ja-JP", "ko-KR"}
    # Only successful MT targets (en-US, ko-KR) are billed; ja-JP failure & vi-VN passthrough = 0
    assert billed == [len("Xin chào mọi người") * 2]


@pytest.mark.asyncio
async def test_pipeline_skips_debounced_partial_updates() -> None:
    mock_mt = MockTranslateClient()
    pipeline = RealtimeTranslationPipeline(translate_client=mock_mt)

    first = await pipeline.translate_segment(
        segment_id="seg-3",
        text="Một hai",
        is_final=False,
        source_lang="vi-VN",
        target_langs=["en-US"],
        now_ms=1000,
    )
    second = await pipeline.translate_segment(
        segment_id="seg-3",
        text="Một hai ba",
        is_final=False,
        source_lang="vi-VN",
        target_langs=["en-US"],
        now_ms=1100,
    )
    final = await pipeline.translate_segment(
        segment_id="seg-3",
        text="Một hai ba",
        is_final=True,
        source_lang="vi-VN",
        target_langs=["en-US"],
        now_ms=1120,
    )

    assert first == {"en-US": "[en-US] Một hai"}
    assert second == {}
    assert final == {"en-US": "[en-US] Một hai ba"}
    assert len(mock_mt.calls) == 2
