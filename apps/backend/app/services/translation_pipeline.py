"""Realtime Parallel N-Language MT & Partial Debounce Pipeline (FR-304 / EP06-S2)."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass

from app.integrations.translate import TranslateClient, normalize_translate_language_code

logger = logging.getLogger(__name__)


@dataclass
class _SegmentDebounceState:
    last_translated_ms: int
    last_word_count: int


class PartialTranslationDebouncer:
    """Throttle partial MT calls to >=300ms or >=3 new words while always allowing Final."""

    def __init__(self, *, min_interval_ms: int = 300, min_word_delta: int = 3) -> None:
        self._min_interval_ms = max(0, min_interval_ms)
        self._min_word_delta = max(1, min_word_delta)
        self._states: dict[str, _SegmentDebounceState] = {}

    def should_translate(
        self,
        segment_id: str,
        text: str,
        *,
        is_final: bool,
        now_ms: int | None = None,
    ) -> bool:
        """Return True if this segment update should trigger MT."""
        if is_final:
            self._states.pop(segment_id, None)
            return True

        current_ms = int(time.monotonic() * 1000) if now_ms is None else now_ms
        word_count = len(text.split())
        prev = self._states.get(segment_id)
        if prev is None:
            self._states[segment_id] = _SegmentDebounceState(
                last_translated_ms=current_ms,
                last_word_count=word_count,
            )
            return True

        elapsed_ms = current_ms - prev.last_translated_ms
        word_delta = word_count - prev.last_word_count
        if elapsed_ms >= self._min_interval_ms or word_delta >= self._min_word_delta:
            self._states[segment_id] = _SegmentDebounceState(
                last_translated_ms=current_ms,
                last_word_count=word_count,
            )
            return True
        return False


class RealtimeTranslationPipeline:
    """Translate STT segments into N target languages concurrently via `asyncio.gather`."""

    def __init__(
        self,
        *,
        translate_client: TranslateClient,
        debouncer: PartialTranslationDebouncer | None = None,
        terminology_names: list[str] | None = None,
        on_billed_chars: Callable[[int], None] | None = None,
    ) -> None:
        self._translate_client = translate_client
        self._debouncer = debouncer or PartialTranslationDebouncer()
        self._terminology_names = terminology_names
        self._on_billed_chars = on_billed_chars

    async def translate_segment(
        self,
        *,
        segment_id: str,
        text: str,
        is_final: bool,
        source_lang: str,
        target_langs: list[str],
        now_ms: int | None = None,
    ) -> dict[str, str]:
        """Translate `text` into all unique `target_langs` concurrently."""
        cleaned = text.strip()
        if not cleaned or not target_langs:
            return {}

        if not self._debouncer.should_translate(
            segment_id,
            cleaned,
            is_final=is_final,
            now_ms=now_ms,
        ):
            return {}

        unique_targets = list(dict.fromkeys(lang for lang in target_langs if lang))
        if not unique_targets:
            return {}

        normalized_source = normalize_translate_language_code(source_lang)
        results: dict[str, str] = {}
        pending_langs: list[str] = []
        pending_tasks = []

        for lang in unique_targets:
            if normalize_translate_language_code(lang) == normalized_source:
                results[lang] = cleaned
                continue
            pending_langs.append(lang)
            pending_tasks.append(
                self._translate_client.translate_text(
                    text=cleaned,
                    source_lang=source_lang,
                    target_lang=lang,
                    terminology_names=self._terminology_names,
                )
            )

        if pending_tasks:
            outcomes = await asyncio.gather(*pending_tasks, return_exceptions=True)
            billed_chars = 0
            for lang, outcome in zip(pending_langs, outcomes, strict=True):
                if isinstance(outcome, BaseException):
                    logger.warning(
                        "MT failed for segment=%s target=%s: %s",
                        segment_id,
                        lang,
                        outcome,
                    )
                    continue
                if outcome:
                    results[lang] = outcome
                    billed_chars += len(cleaned)
            if billed_chars > 0 and self._on_billed_chars is not None:
                self._on_billed_chars(billed_chars)

        return results
