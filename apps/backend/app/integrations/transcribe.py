"""Transcribe Integration: Amazon Transcribe Streaming HTTP/2 STT.

Provides an async streaming speech-to-text interface backed by `amazon-transcribe`
in production and an in-memory mock for local development and offline pytest runs.
"""

from __future__ import annotations

import asyncio
import bisect
import logging
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from contextlib import suppress
from dataclasses import dataclass
from typing import Any

from amazon_transcribe.client import TranscribeStreamingClient
from amazon_transcribe.model import TranscriptEvent

from app.core.config import get_settings

logger = logging.getLogger(__name__)

# Map short ISO 639-1 room language codes to Amazon Transcribe Streaming BCP-47 locales.
_TRANSCRIBE_LANGUAGE_MAP: dict[str, str] = {
    "en": "en-US",
    "vi": "vi-VN",
    "ja": "ja-JP",
    "ko": "ko-KR",
    "zh": "zh-CN",
    "fr": "fr-FR",
    "de": "de-DE",
    "es": "es-ES",
    "th": "th-TH",
    "id": "id-ID",
}

# 320ms of 16kHz 16-bit mono PCM silence used to encourage endpointing on END_OF_SPEECH.
_SILENCE_FLUSH_CHUNK = b"\x00" * (16000 * 2 * 320 // 1000)

_PCM_BYTES_PER_SAMPLE = 2


@dataclass(frozen=True, slots=True)
class _SentChunk:
    """Where one sent frame sits on the stream's audio timeline (byte offset)."""

    offset_bytes: int
    seq_id: int
    timestamp_ms: int


class _StreamAudioTimeline:
    """Map Transcribe result times (seconds from stream start) back to sent frame seqs.

    Transcribe's clock only advances with the audio it receives, so a byte offset into
    everything sent (speech frames plus silence flushes) pinpoints the frame a result
    covers. Using the latest sent frame instead overshoots by the STT latency.
    """

    def __init__(self, sample_rate_hz: int) -> None:
        self._bytes_per_second = sample_rate_hz * _PCM_BYTES_PER_SAMPLE
        self._sent_bytes = 0
        self._chunks: list[_SentChunk] = []

    def record_frame(self, size_bytes: int, *, seq_id: int, timestamp_ms: int) -> None:
        self._chunks.append(_SentChunk(self._sent_bytes, seq_id, timestamp_ms))
        self._sent_bytes += size_bytes

    def record_padding(self, size_bytes: int) -> None:
        self._sent_bytes += size_bytes

    def frames_between(
        self, start_sec: float, end_sec: float
    ) -> tuple[_SentChunk, _SentChunk] | None:
        """First and last sent frames overlapping `[start_sec, end_sec)`, if any."""
        if not self._chunks:
            return None
        start = round(start_sec * self._bytes_per_second)
        end = max(start + 1, round(end_sec * self._bytes_per_second))
        first_idx = bisect.bisect_right(self._chunks, start, key=lambda c: c.offset_bytes) - 1
        last_idx = bisect.bisect_left(self._chunks, end, key=lambda c: c.offset_bytes) - 1
        if last_idx < 0:
            return None
        return self._chunks[max(0, first_idx)], self._chunks[last_idx]

    def forget_through(self, seq_id: int) -> None:
        """Drop frames a Final already covered so the timeline stays bounded."""
        keep_from = 0
        while keep_from < len(self._chunks) and self._chunks[keep_from].seq_id <= seq_id:
            keep_from += 1
        del self._chunks[:keep_from]


def normalize_transcribe_language_code(language_code: str) -> str:
    """Normalize a room language code (e.g. 'vi' or 'en-US') for Amazon Transcribe."""
    cleaned = language_code.strip()
    if not cleaned:
        return "en-US"
    if "-" in cleaned:
        return cleaned
    return _TRANSCRIBE_LANGUAGE_MAP.get(cleaned.lower(), "en-US")


@dataclass(frozen=True)
class TranscriptSegmentEvent:
    """Normalized partial or final STT segment produced by a streaming session."""

    segment_id: str
    text: str
    is_final: bool
    seq_start: int
    seq_end: int
    timestamp_ms: int
    language_code: str


class TranscribeStreamSession(ABC):
    """Interface for an active bidirectional streaming STT session."""

    @abstractmethod
    async def send_audio(self, pcm_bytes: bytes, *, seq_id: int, timestamp_ms: int) -> None: ...

    @abstractmethod
    async def flush_utterance(self) -> None:
        """Signal end-of-speech for the current utterance without closing the session."""

    @abstractmethod
    def events(self) -> AsyncIterator[TranscriptSegmentEvent]: ...

    @abstractmethod
    async def close(self) -> None: ...


class TranscribeClient(ABC):
    """Factory interface for opening streaming STT sessions."""

    @abstractmethod
    async def start_stream(
        self,
        *,
        room_id: str,
        language_code: str,
        sample_rate_hz: int = 16000,
    ) -> TranscribeStreamSession: ...


class AwsTranscribeStreamSession(TranscribeStreamSession):
    """Streaming STT session backed by Amazon Transcribe HTTP/2."""

    def __init__(
        self,
        *,
        stream: Any,
        language_code: str,
        sample_rate_hz: int = 16000,
    ) -> None:
        self._stream = stream
        self._language_code = language_code
        self._timeline = _StreamAudioTimeline(sample_rate_hz)
        self._closed = False
        self._current_seq_start: int | None = None
        self._last_seq_id: int = 0
        self._last_timestamp_ms: int = 0

    async def send_audio(self, pcm_bytes: bytes, *, seq_id: int, timestamp_ms: int) -> None:
        if self._closed or not pcm_bytes:
            return
        if self._current_seq_start is None:
            self._current_seq_start = seq_id
        self._last_seq_id = max(self._last_seq_id, seq_id)
        self._last_timestamp_ms = max(self._last_timestamp_ms, timestamp_ms)
        self._timeline.record_frame(len(pcm_bytes), seq_id=seq_id, timestamp_ms=timestamp_ms)
        await self._stream.input_stream.send_audio_event(audio_chunk=pcm_bytes)

    async def flush_utterance(self) -> None:
        if self._closed:
            return
        self._timeline.record_padding(len(_SILENCE_FLUSH_CHUNK))
        await self._stream.input_stream.send_audio_event(audio_chunk=_SILENCE_FLUSH_CHUNK)

    async def events(self) -> AsyncIterator[TranscriptSegmentEvent]:
        async for event in self._stream.output_stream:
            if not isinstance(event, TranscriptEvent):
                continue
            transcript = getattr(event, "transcript", None)
            results = getattr(transcript, "results", None) or []
            for result in results:
                alternatives = getattr(result, "alternatives", None) or []
                if not alternatives:
                    continue
                text = (getattr(alternatives[0], "transcript", None) or "").strip()
                if not text:
                    continue
                is_final = not bool(getattr(result, "is_partial", True))
                seq_start, seq_end, timestamp_ms = self._result_span(result)
                segment_id = str(getattr(result, "result_id", None) or f"seg-{seq_start}")
                yield TranscriptSegmentEvent(
                    segment_id=segment_id,
                    text=text,
                    is_final=is_final,
                    seq_start=seq_start,
                    seq_end=seq_end,
                    timestamp_ms=timestamp_ms,
                    language_code=self._language_code,
                )
                if is_final:
                    self._current_seq_start = None
                    self._timeline.forget_through(seq_end)

    def _result_span(self, result: Any) -> tuple[int, int, int]:
        """`(seq_start, seq_end, timestamp_ms)` of the frames a result actually covers."""
        start_time = getattr(result, "start_time", None)
        end_time = getattr(result, "end_time", None)
        if isinstance(start_time, (int, float)) and isinstance(end_time, (int, float)):
            span = self._timeline.frames_between(float(start_time), float(end_time))
            if span is not None:
                first, last = span
                return first.seq_id, last.seq_id, last.timestamp_ms
        # No result times: fall back to the utterance start and the latest frame sent.
        seq_start = (
            self._current_seq_start if self._current_seq_start is not None else self._last_seq_id
        )
        return seq_start, self._last_seq_id, self._last_timestamp_ms

    async def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        with suppress(Exception):
            await self._stream.input_stream.end_stream()


# Amazon Transcribe Streaming only supports partial-result stabilization for a subset
# of locales (notably excluding vi-VN and th-TH).
_PARTIAL_STABILIZATION_SUPPORTED_LANGS: frozenset[str] = frozenset(
    {
        "en-US",
        "en-GB",
        "en-AU",
        "es-US",
        "es-ES",
        "fr-FR",
        "fr-CA",
        "de-DE",
        "it-IT",
        "pt-BR",
        "ja-JP",
        "ko-KR",
        "zh-CN",
        "hi-IN",
    }
)


class AwsTranscribeClient(TranscribeClient):
    """Amazon Transcribe Streaming client using `amazon-transcribe` HTTP/2."""

    def __init__(self, region: str) -> None:
        self._region = region
        self._client = TranscribeStreamingClient(region=region)

    async def start_stream(
        self,
        *,
        room_id: str,
        language_code: str,
        sample_rate_hz: int = 16000,
    ) -> TranscribeStreamSession:
        bcp47_lang = normalize_transcribe_language_code(language_code)
        kwargs: dict[str, Any] = {
            "language_code": bcp47_lang,
            "media_sample_rate_hz": sample_rate_hz,
            "media_encoding": "pcm",
        }
        if bcp47_lang in _PARTIAL_STABILIZATION_SUPPORTED_LANGS:
            kwargs["enable_partial_results_stabilization"] = True
            kwargs["partial_results_stability"] = "medium"
        try:
            stream = await self._client.start_stream_transcription(**kwargs)
        except Exception as exc:
            if (
                "enable_partial_results_stabilization" not in kwargs
                or exc.__class__.__name__ != "BadRequestException"
            ):
                raise
            logger.warning(
                "Amazon Transcribe rejected partial stabilization for room=%s lang=%s; "
                "retrying without stabilization: %s",
                room_id,
                bcp47_lang,
                exc,
            )
            kwargs.pop("enable_partial_results_stabilization", None)
            kwargs.pop("partial_results_stability", None)
            stream = await self._client.start_stream_transcription(**kwargs)
        logger.info(
            "Started Amazon Transcribe stream: room=%s lang=%s",
            room_id,
            bcp47_lang,
        )
        return AwsTranscribeStreamSession(
            stream=stream, language_code=bcp47_lang, sample_rate_hz=sample_rate_hz
        )


class MockTranscribeStreamSession(TranscribeStreamSession):
    """In-memory mock STT session for local development and pytest suites."""

    def __init__(
        self,
        *,
        room_id: str,
        language_code: str,
        auto_emit_on_audio: bool = True,
    ) -> None:
        self.room_id = room_id
        self.language_code = language_code
        self.auto_emit_on_audio = auto_emit_on_audio
        self.sent_chunks: list[tuple[int, int, bytes]] = []
        self.flushed_count = 0
        self.closed = False
        self._queue: asyncio.Queue[TranscriptSegmentEvent | None] = asyncio.Queue()
        self._utterance_index = 1
        self._active_seq_start: int | None = None
        self._last_seq_id = 0
        self._last_timestamp_ms = 0
        self._utterance_chunk_count = 0

    def push_event(self, event: TranscriptSegmentEvent) -> None:
        """Push a custom transcript event into the mock output stream."""
        self._queue.put_nowait(event)

    async def send_audio(self, pcm_bytes: bytes, *, seq_id: int, timestamp_ms: int) -> None:
        if self.closed or not pcm_bytes:
            return
        self.sent_chunks.append((seq_id, timestamp_ms, pcm_bytes))
        if self._active_seq_start is None:
            self._active_seq_start = seq_id
        self._last_seq_id = max(self._last_seq_id, seq_id)
        self._last_timestamp_ms = max(self._last_timestamp_ms, timestamp_ms)
        self._utterance_chunk_count += 1

        if self.auto_emit_on_audio:
            seg_id = f"mock-{self.room_id}-{self._utterance_index}"
            await self._queue.put(
                TranscriptSegmentEvent(
                    segment_id=seg_id,
                    text=f"[mock {self.language_code}] listening ({self._utterance_chunk_count})",
                    is_final=False,
                    seq_start=self._active_seq_start,
                    seq_end=self._last_seq_id,
                    timestamp_ms=self._last_timestamp_ms,
                    language_code=self.language_code,
                )
            )

    async def flush_utterance(self) -> None:
        if self.closed:
            return
        self.flushed_count += 1
        if self.auto_emit_on_audio and self._active_seq_start is not None:
            seg_id = f"mock-{self.room_id}-{self._utterance_index}"
            await self._queue.put(
                TranscriptSegmentEvent(
                    segment_id=seg_id,
                    text=f"[mock {self.language_code}] utterance #{self._utterance_index}",
                    is_final=True,
                    seq_start=self._active_seq_start,
                    seq_end=self._last_seq_id,
                    timestamp_ms=self._last_timestamp_ms,
                    language_code=self.language_code,
                )
            )
            self._utterance_index += 1
            self._active_seq_start = None
            self._utterance_chunk_count = 0

    async def events(self) -> AsyncIterator[TranscriptSegmentEvent]:
        while True:
            item = await self._queue.get()
            if item is None:
                break
            yield item

    async def close(self) -> None:
        if self.closed:
            return
        self.closed = True
        await self._queue.put(None)


class MockTranscribeClient(TranscribeClient):
    """Offline mock factory recording started STT sessions."""

    def __init__(self, *, auto_emit_on_audio: bool = True) -> None:
        self.auto_emit_on_audio = auto_emit_on_audio
        self.sessions: list[MockTranscribeStreamSession] = []
        self.raise_on_start: Exception | None = None

    async def start_stream(
        self,
        *,
        room_id: str,
        language_code: str,
        sample_rate_hz: int = 16000,
    ) -> TranscribeStreamSession:
        _ = sample_rate_hz
        if self.raise_on_start is not None:
            raise self.raise_on_start
        bcp47_lang = normalize_transcribe_language_code(language_code)
        session = MockTranscribeStreamSession(
            room_id=room_id,
            language_code=bcp47_lang,
            auto_emit_on_audio=self.auto_emit_on_audio,
        )
        self.sessions.append(session)
        return session


_transcribe_instance: TranscribeClient | None = None


def get_transcribe_client() -> TranscribeClient:
    """Retrieve singleton TranscribeClient (Mock in local/test, AWS in deployed envs)."""
    global _transcribe_instance
    if _transcribe_instance is None:
        settings = get_settings()
        if settings.env in {"local", "test"}:
            _transcribe_instance = MockTranscribeClient()
        else:
            _transcribe_instance = AwsTranscribeClient(region=settings.aws_region)
    return _transcribe_instance


def set_transcribe_client(client: TranscribeClient) -> None:
    """Explicitly override TranscribeClient for test dependency injection."""
    global _transcribe_instance
    _transcribe_instance = client
