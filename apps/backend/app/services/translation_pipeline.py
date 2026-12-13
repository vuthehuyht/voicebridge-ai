"""Realtime Parallel N-Language MT & Partial Debounce Pipeline (FR-304 / EP06-S2)."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from botocore.exceptions import ClientError

from app.integrations.translate import TranslateClient, normalize_translate_language_code

logger = logging.getLogger(__name__)

_RETRYABLE_4XX_CODES = frozenset({"ThrottlingException", "TooManyRequestsException"})


def _is_retryable_mt_error(exc: Exception) -> bool:
    """Skip retries on permanent 4xx client errors (except rate-limit / 429)."""
    if not isinstance(exc, ClientError):
        return True
    status = exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
    code = exc.response.get("Error", {}).get("Code")
    if isinstance(status, int) and 400 <= status < 500 and status != 429:
        return code in _RETRYABLE_4XX_CODES
    return True


@dataclass
class _SegmentDebounceState:
    last_translated_ms: int
    last_word_count: int
    partial_chars_sent: int


class PartialTranslationDebouncer:
    """Throttle partial MT calls per segment while always allowing Final.

    Every partial carries the whole sentence spoken so far, so re-translating it on a fixed
    cadence costs O(length^2) characters per sentence. A partial is translated only when
    BOTH `min_interval_ms` passed and `min_word_delta` new words arrived, and only while the
    segment's total partial characters stay within `partial_char_budget_ratio` x its current
    length. Abandoned partials that never finalize are evicted after `stale_ttl_ms` and
    bounded by `max_tracked_segments` so memory never grows unbounded in long rooms.
    """

    def __init__(
        self,
        *,
        min_interval_ms: int = 1000,
        min_word_delta: int = 3,
        partial_char_budget_ratio: int = 3,
        stale_ttl_ms: int = 120_000,
        max_tracked_segments: int = 256,
    ) -> None:
        self._min_interval_ms = max(0, min_interval_ms)
        self._min_word_delta = max(1, min_word_delta)
        self._partial_char_budget_ratio = max(1, partial_char_budget_ratio)
        self._stale_ttl_ms = max(0, stale_ttl_ms)
        self._max_tracked_segments = max(1, max_tracked_segments)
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
        self._prune_stale_states(current_ms)
        word_count = len(text.split())
        prev = self._states.get(segment_id)
        if prev is None:
            # The first partial is a few words at most: translate it so subtitles appear at once.
            self._states[segment_id] = _SegmentDebounceState(
                last_translated_ms=current_ms,
                last_word_count=word_count,
                partial_chars_sent=len(text),
            )
            self._enforce_capacity()
            return True

        if not self._partial_is_due(prev, current_ms=current_ms, word_count=word_count):
            return False
        if prev.partial_chars_sent + len(text) > self._partial_char_budget_ratio * len(text):
            return False

        prev.last_translated_ms = current_ms
        prev.last_word_count = word_count
        prev.partial_chars_sent += len(text)
        # Refresh insertion order so capacity eviction drops the least-recently-updated segment.
        self._states[segment_id] = self._states.pop(segment_id)
        return True

    def _prune_stale_states(self, current_ms: int) -> None:
        stale_ids = [
            seg_id
            for seg_id, state in self._states.items()
            if current_ms - state.last_translated_ms > self._stale_ttl_ms
        ]
        for seg_id in stale_ids:
            del self._states[seg_id]

    def _enforce_capacity(self) -> None:
        while len(self._states) > self._max_tracked_segments:
            oldest_key = next(iter(self._states))
            del self._states[oldest_key]

    def _partial_is_due(
        self, prev: _SegmentDebounceState, *, current_ms: int, word_count: int
    ) -> bool:
        elapsed_ms = current_ms - prev.last_translated_ms
        word_delta = word_count - prev.last_word_count
        return elapsed_ms >= self._min_interval_ms and word_delta >= self._min_word_delta


class RealtimeTranslationPipeline:
    """Translate STT segments into N target languages concurrently via `asyncio.gather`."""

    def __init__(
        self,
        *,
        translate_client: TranslateClient,
        debouncer: PartialTranslationDebouncer | None = None,
        terminology_names: list[str] | None = None,
        on_billed_chars: Callable[[int], None] | None = None,
        on_unbilled_chars: Callable[[int], None] | None = None,
        on_mt_error: Callable[[], Awaitable[None]] | None = None,
        final_max_retries: int = 2,
        final_retry_base_delay_seconds: float = 0.1,
    ) -> None:
        self._translate_client = translate_client
        self._debouncer = debouncer or PartialTranslationDebouncer()
        self._terminology_names = terminology_names
        # Only Final characters are billed to the Host; partial re-translations are a
        # platform cost (still reported as COGS) so long sentences never inflate the bill.
        self._on_billed_chars = on_billed_chars
        self._on_unbilled_chars = on_unbilled_chars
        self._on_mt_error = on_mt_error
        self._final_max_retries = max(0, final_max_retries)
        self._final_retry_base_delay_seconds = max(0.0, final_retry_base_delay_seconds)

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

        for lang in unique_targets:
            if normalize_translate_language_code(lang) == normalized_source:
                results[lang] = cleaned
            else:
                pending_langs.append(lang)

        if pending_langs:
            translated, sent_chars = await self._translate_targets(
                segment_id=segment_id,
                text=cleaned,
                is_final=is_final,
                source_lang=source_lang,
                pending_langs=pending_langs,
            )
            results.update(translated)
            if sent_chars > 0:
                callback = self._on_billed_chars if is_final else self._on_unbilled_chars
                if callback is not None:
                    callback(sent_chars)

        return results

    async def _translate_targets(
        self,
        *,
        segment_id: str,
        text: str,
        is_final: bool,
        source_lang: str,
        pending_langs: list[str],
    ) -> tuple[dict[str, str], int]:
        results: dict[str, str] = {}
        sent_chars = 0
        remaining = list(pending_langs)
        max_attempts = 1 + (self._final_max_retries if is_final else 0)
        last_errors: dict[str, Exception] = {}

        for attempt in range(max_attempts):
            if attempt > 0 and self._final_retry_base_delay_seconds > 0:
                await asyncio.sleep(self._final_retry_base_delay_seconds * (2 ** (attempt - 1)))

            outcomes = await asyncio.gather(
                *(
                    self._translate_client.translate_text(
                        text=text,
                        source_lang=source_lang,
                        target_lang=lang,
                        terminology_names=self._terminology_names,
                    )
                    for lang in remaining
                ),
                return_exceptions=True,
            )
            for outcome in outcomes:
                if isinstance(outcome, BaseException) and not isinstance(outcome, Exception):
                    raise outcome

            next_remaining: list[str] = []
            last_errors = {}
            for lang, outcome in zip(remaining, outcomes, strict=True):
                if isinstance(outcome, Exception):
                    last_errors[lang] = outcome
                    if _is_retryable_mt_error(outcome):
                        next_remaining.append(lang)
                elif isinstance(outcome, str) and outcome:
                    results[lang] = outcome
                    sent_chars += len(text)

            remaining = next_remaining
            if not remaining:
                break

        for lang, exc in last_errors.items():
            logger.warning("MT failed for segment=%s target=%s: %s", segment_id, lang, exc)
        if any(_is_retryable_mt_error(exc) for exc in last_errors.values()) and (
            self._on_mt_error is not None
        ):
            with contextlib.suppress(Exception):
                await self._on_mt_error()

        return results, sent_chars
