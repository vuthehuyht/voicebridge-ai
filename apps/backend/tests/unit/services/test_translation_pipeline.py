"""Unit tests for RealtimeTranslationPipeline and PartialTranslationDebouncer."""

from __future__ import annotations

import asyncio

import pytest
from botocore.exceptions import ClientError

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


def test_partial_debouncer_evicts_stale_and_caps_tracked_segments() -> None:
    debouncer = PartialTranslationDebouncer(stale_ttl_ms=5_000, max_tracked_segments=2)
    assert debouncer.should_translate("seg-old", "xin chào", is_final=False, now_ms=1_000) is True
    assert debouncer.should_translate("seg-2", "hai", is_final=False, now_ms=5_000) is True
    assert debouncer.should_translate("seg-3", "ba", is_final=False, now_ms=6_500) is True

    # seg-old expired (>5000ms) and seg-2/seg-3 fit within capacity 2.
    assert "seg-old" not in debouncer._states
    assert len(debouncer._states) == 2

    # Adding seg-4 within TTL evicts oldest active entry (seg-2) to stay within max=2.
    assert debouncer.should_translate("seg-4", "bốn", is_final=False, now_ms=7_000) is True
    assert list(debouncer._states.keys()) == ["seg-3", "seg-4"]


@pytest.mark.asyncio
async def test_pipeline_retries_failed_targets_on_final_only() -> None:
    attempts: dict[str, int] = {"ja-JP": 0, "en-US": 0}

    class _FlakyTranslateClient(MockTranslateClient):
        async def translate_text(
            self,
            *,
            text: str,
            source_lang: str,
            target_lang: str,
            terminology_names: list[str] | None = None,
        ) -> str:
            attempts[target_lang] = attempts.get(target_lang, 0) + 1
            if target_lang == "ja-JP" and attempts[target_lang] == 1:
                raise RuntimeError("Transient MT timeout")
            return await super().translate_text(
                text=text,
                source_lang=source_lang,
                target_lang=target_lang,
                terminology_names=terminology_names,
            )

    billed: list[int] = []
    pipeline = RealtimeTranslationPipeline(
        translate_client=_FlakyTranslateClient(),
        on_billed_chars=billed.append,
        final_max_retries=2,
        final_retry_base_delay_seconds=0.0,
    )

    # Partial does NOT retry ja-JP on failure.
    partial_out = await pipeline.translate_segment(
        segment_id="seg-flaky",
        text="Xin chào",
        is_final=False,
        source_lang="vi-VN",
        target_langs=["en-US", "ja-JP"],
        now_ms=100,
    )
    assert partial_out == {"en-US": "[en-US] Xin chào"}
    assert attempts["ja-JP"] == 1

    # Reset attempt counter for Final: ja-JP fails once, retries, and succeeds!
    attempts["ja-JP"] = 0
    final_out = await pipeline.translate_segment(
        segment_id="seg-flaky",
        text="Xin chào mọi người",
        is_final=True,
        source_lang="vi-VN",
        target_langs=["en-US", "ja-JP"],
        now_ms=200,
    )
    assert final_out == {
        "en-US": "[en-US] Xin chào mọi người",
        "ja-JP": "[ja-JP] Xin chào mọi người",
    }
    assert attempts["ja-JP"] == 2
    assert billed == [len("Xin chào mọi người") * 2]


def test_partial_debouncer_evicts_lru_not_active_segment() -> None:
    debouncer = PartialTranslationDebouncer(
        min_interval_ms=100, min_word_delta=1, stale_ttl_ms=60_000, max_tracked_segments=2
    )
    assert debouncer.should_translate("seg-1", "một", is_final=False, now_ms=100) is True
    assert debouncer.should_translate("seg-2", "hai", is_final=False, now_ms=200) is True
    # Updating seg-1 refreshes its LRU position ahead of seg-2.
    assert debouncer.should_translate("seg-1", "một hai", is_final=False, now_ms=400) is True
    assert debouncer.should_translate("seg-3", "ba", is_final=False, now_ms=500) is True

    assert list(debouncer._states.keys()) == ["seg-1", "seg-3"]


@pytest.mark.asyncio
async def test_pipeline_propagates_cancelled_error_without_retrying() -> None:
    calls = 0

    class _CancellingTranslateClient(MockTranslateClient):
        async def translate_text(
            self,
            *,
            text: str,
            source_lang: str,
            target_lang: str,
            terminology_names: list[str] | None = None,
        ) -> str:
            nonlocal calls
            calls += 1
            raise asyncio.CancelledError

    pipeline = RealtimeTranslationPipeline(
        translate_client=_CancellingTranslateClient(),
        final_max_retries=2,
        final_retry_base_delay_seconds=0.0,
    )

    with pytest.raises(asyncio.CancelledError):
        await pipeline.translate_segment(
            segment_id="seg-cancel",
            text="Xin chào",
            is_final=True,
            source_lang="vi-VN",
            target_langs=["en-US"],
            now_ms=100,
        )
    assert calls == 1


@pytest.mark.asyncio
async def test_pipeline_does_not_retry_permanent_4xx_mt_errors() -> None:
    calls = 0

    class _ClientErrorTranslateClient(MockTranslateClient):
        async def translate_text(
            self,
            *,
            text: str,
            source_lang: str,
            target_lang: str,
            terminology_names: list[str] | None = None,
        ) -> str:
            nonlocal calls
            calls += 1
            raise ClientError(
                {
                    "Error": {"Code": "UnsupportedLanguagePairException", "Message": "Bad pair"},
                    "ResponseMetadata": {"HTTPStatusCode": 400},
                },
                "TranslateText",
            )

    pipeline = RealtimeTranslationPipeline(
        translate_client=_ClientErrorTranslateClient(),
        final_max_retries=2,
        final_retry_base_delay_seconds=0.0,
    )

    out = await pipeline.translate_segment(
        segment_id="seg-4xx",
        text="Xin chào",
        is_final=True,
        source_lang="vi-VN",
        target_langs=["en-US"],
        now_ms=100,
    )
    assert out == {}
    assert calls == 1


@pytest.mark.asyncio
async def test_pipeline_final_retry_exhaustion_and_zero_retries() -> None:
    calls = 0

    class _AlwaysFailingTranslateClient(MockTranslateClient):
        async def translate_text(
            self,
            *,
            text: str,
            source_lang: str,
            target_lang: str,
            terminology_names: list[str] | None = None,
        ) -> str:
            nonlocal calls
            calls += 1
            raise RuntimeError("503 ServiceUnavailable")

    billed: list[int] = []
    pipeline_exhaust = RealtimeTranslationPipeline(
        translate_client=_AlwaysFailingTranslateClient(),
        on_billed_chars=billed.append,
        final_max_retries=2,
        final_retry_base_delay_seconds=0.0,
    )
    assert (
        await pipeline_exhaust.translate_segment(
            segment_id="seg-exhaust",
            text="Xin chào",
            is_final=True,
            source_lang="vi-VN",
            target_langs=["en-US"],
            now_ms=100,
        )
        == {}
    )
    assert calls == 3
    assert billed == []

    calls = 0
    pipeline_no_retry = RealtimeTranslationPipeline(
        translate_client=_AlwaysFailingTranslateClient(),
        final_max_retries=0,
        final_retry_base_delay_seconds=0.0,
    )
    assert (
        await pipeline_no_retry.translate_segment(
            segment_id="seg-zero",
            text="Xin chào",
            is_final=True,
            source_lang="vi-VN",
            target_langs=["en-US"],
            now_ms=200,
        )
        == {}
    )
    assert calls == 1


@pytest.mark.asyncio
async def test_translate_segment_when_all_targets_fail_in_gather_returns_empty_and_zero_chars() -> (
    None
):
    billed: list[int] = []

    class _AllFailingTranslateClient(MockTranslateClient):
        async def translate_text(
            self,
            *,
            text: str,
            source_lang: str,
            target_lang: str,
            terminology_names: list[str] | None = None,
        ) -> str:
            raise RuntimeError(f"mt down for {target_lang}")

    pipeline = RealtimeTranslationPipeline(
        translate_client=_AllFailingTranslateClient(),
        on_billed_chars=billed.append,
        final_max_retries=0,
    )

    translations = await pipeline.translate_segment(
        segment_id="seg-all-fail",
        text="Xin chào",
        is_final=True,
        source_lang="vi-VN",
        target_langs=["en-US", "ja-JP"],
        now_ms=300,
    )
    assert translations == {}
    assert billed == []


@pytest.mark.asyncio
async def test_pipeline_on_mt_error_ignores_permanent_4xx_and_reports_5xx() -> None:
    from botocore.exceptions import ClientError

    mt_errors = 0

    async def _record_error() -> None:
        nonlocal mt_errors
        mt_errors += 1

    class _Permanent4xxTranslateClient(MockTranslateClient):
        async def translate_text(
            self,
            *,
            text: str,
            source_lang: str,
            target_lang: str,
            terminology_names: list[str] | None = None,
        ) -> str:
            _ = (text, source_lang, target_lang, terminology_names)
            raise ClientError(
                {
                    "Error": {"Code": "UnsupportedLanguagePairException", "Message": "bad"},
                    "ResponseMetadata": {"HTTPStatusCode": 400},
                },
                "TranslateText",
            )

    class _Server5xxTranslateClient(MockTranslateClient):
        async def translate_text(
            self,
            *,
            text: str,
            source_lang: str,
            target_lang: str,
            terminology_names: list[str] | None = None,
        ) -> str:
            _ = (text, source_lang, target_lang, terminology_names)
            raise ClientError(
                {
                    "Error": {"Code": "InternalServerException", "Message": "500"},
                    "ResponseMetadata": {"HTTPStatusCode": 500},
                },
                "TranslateText",
            )

    p4xx = RealtimeTranslationPipeline(
        translate_client=_Permanent4xxTranslateClient(),
        on_mt_error=_record_error,
        final_max_retries=0,
    )
    await p4xx.translate_segment(
        segment_id="seg-4xx",
        text="Xin chào",
        is_final=True,
        source_lang="vi-VN",
        target_langs=["en-US"],
        now_ms=100,
    )
    assert mt_errors == 0

    p5xx = RealtimeTranslationPipeline(
        translate_client=_Server5xxTranslateClient(),
        on_mt_error=_record_error,
        final_max_retries=0,
    )
    await p5xx.translate_segment(
        segment_id="seg-5xx",
        text="Xin chào",
        is_final=True,
        source_lang="vi-VN",
        target_langs=["en-US"],
        now_ms=200,
    )
    assert mt_errors == 1
