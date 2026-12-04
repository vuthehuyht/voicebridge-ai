"""Unit tests for RealtimeTranslationPipeline and PartialTranslationDebouncer."""

from __future__ import annotations

import pytest

from app.integrations.translate import MockTranslateClient
from app.services.translation_pipeline import (
    PartialTranslationDebouncer,
    RealtimeTranslationPipeline,
)


def test_partial_debouncer_requires_interval_and_word_delta_and_always_allows_final() -> None:
    debouncer = PartialTranslationDebouncer(min_interval_ms=1000, min_word_delta=3)

    # First partial for segment always passes so subtitles appear at once
    assert debouncer.should_translate("seg-1", "Xin chào", is_final=False, now_ms=1000) is True
    # +3 words but only 200ms later -> debounced (both conditions are required)
    assert (
        debouncer.should_translate("seg-1", "Xin chào các bạn hôm", is_final=False, now_ms=1200)
        is False
    )
    # 1s elapsed but only +1 word since the last translated partial -> debounced
    assert debouncer.should_translate("seg-1", "Xin chào các", is_final=False, now_ms=2000) is False
    # 1s elapsed and +4 words (2 -> 6) -> translated
    assert (
        debouncer.should_translate("seg-1", "Xin chào các bạn hôm nay", is_final=False, now_ms=2000)
        is True
    )
    # Final always allowed even 10ms later with 0 new words
    assert (
        debouncer.should_translate("seg-1", "Xin chào các bạn hôm nay", is_final=True, now_ms=2010)
        is True
    )


def test_partial_debouncer_keeps_partial_spend_within_char_budget() -> None:
    debouncer = PartialTranslationDebouncer(
        min_interval_ms=1000, min_word_delta=3, partial_char_budget_ratio=3
    )
    words = [f"w{i:02d}" for i in range(200)]  # 3 chars + 1 space per word
    sent_chars = 0
    translated_lengths: list[int] = []
    # A 100s monologue: one new word every 500ms, never finalized.
    for step in range(1, 201):
        text = " ".join(words[:step])
        if debouncer.should_translate("seg-long", text, is_final=False, now_ms=step * 500):
            sent_chars += len(text)
            translated_lengths.append(len(text))

    final_length = len(" ".join(words))
    assert sent_chars <= 3 * final_length
    # Updates keep coming (just less often) instead of stopping once the budget is reached.
    assert len(translated_lengths) >= 5
    assert translated_lengths[-1] > final_length // 2
    # The old 300ms-OR-3-words rule re-sent the whole sentence ~200 times (~O(n^2)).
    assert sent_chars < sum(len(" ".join(words[:n])) for n in range(1, 201)) // 20


def test_partial_debouncer_resets_budget_for_a_new_segment_after_final() -> None:
    debouncer = PartialTranslationDebouncer(min_interval_ms=1000, min_word_delta=3)
    assert debouncer.should_translate("seg-a", "một hai ba", is_final=False, now_ms=0) is True
    assert debouncer.should_translate("seg-a", "một hai ba", is_final=True, now_ms=100) is True
    # The same id starting again is treated as a fresh first partial.
    assert debouncer.should_translate("seg-a", "bốn", is_final=False, now_ms=200) is True


@pytest.mark.asyncio
async def test_pipeline_bills_final_chars_and_reports_partial_chars_as_unbilled() -> None:
    mock_mt = MockTranslateClient()
    billed: list[int] = []
    unbilled: list[int] = []
    pipeline = RealtimeTranslationPipeline(
        translate_client=mock_mt,
        on_billed_chars=billed.append,
        on_unbilled_chars=unbilled.append,
    )

    await pipeline.translate_segment(
        segment_id="seg-b",
        text="Xin chào",
        is_final=False,
        source_lang="vi-VN",
        target_langs=["en-US", "ja-JP"],
        now_ms=0,
    )
    await pipeline.translate_segment(
        segment_id="seg-b",
        text="Xin chào mọi người",
        is_final=True,
        source_lang="vi-VN",
        target_langs=["en-US", "ja-JP"],
        now_ms=500,
    )

    assert unbilled == [len("Xin chào") * 2]
    assert billed == [len("Xin chào mọi người") * 2]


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
