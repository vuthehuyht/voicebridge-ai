"""Unit tests for Amazon Transcribe Streaming integration and offline mock."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from amazon_transcribe.model import Alternative, Result, Transcript, TranscriptEvent

from app.integrations.transcribe import (
    AwsTranscribeStreamSession,
    MockTranscribeClient,
    TranscriptSegmentEvent,
    get_transcribe_client,
    normalize_transcribe_language_code,
    set_transcribe_client,
)


class _FakeInputStream:
    def __init__(self) -> None:
        self.chunks: list[bytes] = []
        self.ended = False

    async def send_audio_event(self, *, audio_chunk: bytes) -> None:
        self.chunks.append(audio_chunk)

    async def end_stream(self) -> None:
        self.ended = True


class _FakeOutputStream:
    def __init__(self, items: list[Any]) -> None:
        self._items = items

    def __aiter__(self) -> _FakeOutputStream:
        self._idx = 0
        return self

    async def __anext__(self) -> Any:
        if self._idx >= len(self._items):
            raise StopAsyncIteration
        item = self._items[self._idx]
        self._idx += 1
        return item


def test_normalize_transcribe_language_code() -> None:
    assert normalize_transcribe_language_code("vi") == "vi-VN"
    assert normalize_transcribe_language_code("en") == "en-US"
    assert normalize_transcribe_language_code("ja") == "ja-JP"
    assert normalize_transcribe_language_code("en-GB") == "en-GB"
    assert normalize_transcribe_language_code("unknown") == "en-US"


@pytest.mark.asyncio
async def test_mock_transcribe_client_emits_partial_and_final() -> None:
    client = MockTranscribeClient()
    session = await client.start_stream(room_id="room-1", language_code="vi")

    await session.send_audio(b"\x01\x02", seq_id=10, timestamp_ms=1000)
    await session.send_audio(b"\x03\x04", seq_id=11, timestamp_ms=1100)
    await session.flush_utterance()
    await session.close()

    emitted: list[TranscriptSegmentEvent] = []
    async for ev in session.events():
        emitted.append(ev)

    assert len(emitted) == 3
    assert emitted[0].is_final is False
    assert emitted[0].seq_start == 10
    assert emitted[0].seq_end == 10
    assert emitted[1].is_final is False
    assert emitted[1].seq_start == 10
    assert emitted[1].seq_end == 11
    assert emitted[2].is_final is True
    assert emitted[2].seq_start == 10
    assert emitted[2].seq_end == 11
    assert emitted[2].language_code == "vi-VN"


@pytest.mark.asyncio
async def test_aws_transcribe_stream_session_parses_transcript_events() -> None:
    input_stream = _FakeInputStream()
    partial_event = TranscriptEvent(
        transcript=Transcript(
            results=[
                Result(
                    result_id="res-1",
                    is_partial=True,
                    alternatives=[Alternative(transcript="xin", items=[], entities=[])],
                )
            ]
        )
    )
    final_event = TranscriptEvent(
        transcript=Transcript(
            results=[
                Result(
                    result_id="res-1",
                    is_partial=False,
                    alternatives=[Alternative(transcript="xin chào", items=[], entities=[])],
                )
            ]
        )
    )
    fake_stream = SimpleNamespace(
        input_stream=input_stream,
        output_stream=_FakeOutputStream([partial_event, final_event]),
    )

    session = AwsTranscribeStreamSession(stream=fake_stream, language_code="vi-VN")
    await session.send_audio(b"\x10\x20", seq_id=5, timestamp_ms=500)
    await session.send_audio(b"\x30\x40", seq_id=6, timestamp_ms=600)
    await session.flush_utterance()

    events = [ev async for ev in session.events()]
    await session.close()

    assert len(events) == 2
    assert events[0] == TranscriptSegmentEvent(
        segment_id="res-1",
        text="xin",
        is_final=False,
        seq_start=5,
        seq_end=6,
        timestamp_ms=600,
        language_code="vi-VN",
    )
    assert events[1] == TranscriptSegmentEvent(
        segment_id="res-1",
        text="xin chào",
        is_final=True,
        seq_start=5,
        seq_end=6,
        timestamp_ms=600,
        language_code="vi-VN",
    )
    assert input_stream.ended is True
    assert len(input_stream.chunks) == 3  # 2 audio chunks + 1 silence flush


def _timed_event(
    result_id: str, text: str, *, start: float, end: float, partial: bool
) -> TranscriptEvent:
    return TranscriptEvent(
        transcript=Transcript(
            results=[
                Result(
                    result_id=result_id,
                    start_time=start,
                    end_time=end,
                    is_partial=partial,
                    alternatives=[Alternative(transcript=text, items=[], entities=[])],
                )
            ]
        )
    )


_FRAME_100MS = b"\x01\x00" * 1600  # 100ms of 16kHz 16-bit mono PCM


@pytest.mark.asyncio
async def test_aws_transcribe_stream_session_maps_result_times_to_covered_frames() -> None:
    # Frames 10..15 (600ms) are sent before Transcribe returns the first sentence's Final,
    # which only covers 0.0-0.3s. Its seq range must stop at frame 12, not the latest sent.
    fake_stream = SimpleNamespace(
        input_stream=_FakeInputStream(),
        output_stream=_FakeOutputStream(
            [
                _timed_event("r1", "first sentence", start=0.0, end=0.3, partial=False),
                _timed_event("r2", "second", start=0.31, end=0.55, partial=True),
            ]
        ),
    )
    session = AwsTranscribeStreamSession(stream=fake_stream, language_code="en-US")
    for seq in range(10, 16):
        await session.send_audio(_FRAME_100MS, seq_id=seq, timestamp_ms=seq * 100)

    events = [ev async for ev in session.events()]

    assert [(ev.seq_start, ev.seq_end, ev.timestamp_ms) for ev in events] == [
        (10, 12, 1200),
        (13, 15, 1500),
    ]


@pytest.mark.asyncio
async def test_aws_transcribe_stream_session_counts_flush_silence_on_the_timeline() -> None:
    fake_stream = SimpleNamespace(
        input_stream=_FakeInputStream(),
        output_stream=_FakeOutputStream(
            # 0.2s of speech + 0.32s flush silence: the next frame starts at 0.52s.
            [_timed_event("r3", "next", start=0.53, end=0.6, partial=False)]
        ),
    )
    session = AwsTranscribeStreamSession(stream=fake_stream, language_code="en-US")
    await session.send_audio(_FRAME_100MS, seq_id=1, timestamp_ms=100)
    await session.send_audio(_FRAME_100MS, seq_id=2, timestamp_ms=200)
    await session.flush_utterance()
    await session.send_audio(_FRAME_100MS, seq_id=3, timestamp_ms=300)

    events = [ev async for ev in session.events()]

    assert [(ev.seq_start, ev.seq_end) for ev in events] == [(3, 3)]


@pytest.mark.asyncio
async def test_aws_transcribe_stream_session_falls_back_when_times_do_not_map() -> None:
    # A result before any tracked frame (here: frames already pruned by an earlier Final)
    # keeps the previous behaviour instead of inventing a range.
    fake_stream = SimpleNamespace(
        input_stream=_FakeInputStream(),
        output_stream=_FakeOutputStream(
            [
                _timed_event("r1", "done", start=0.0, end=0.2, partial=False),
                _timed_event("r1", "done again", start=0.0, end=0.1, partial=False),
            ]
        ),
    )
    session = AwsTranscribeStreamSession(stream=fake_stream, language_code="en-US")
    for seq in (1, 2, 3):
        await session.send_audio(_FRAME_100MS, seq_id=seq, timestamp_ms=seq * 100)

    events = [ev async for ev in session.events()]

    assert [(ev.seq_start, ev.seq_end) for ev in events] == [(1, 2), (3, 3)]


def test_get_transcribe_client_uses_singleton_override() -> None:
    custom = MockTranscribeClient(auto_emit_on_audio=False)
    set_transcribe_client(custom)
    assert get_transcribe_client() is custom


def test_get_transcribe_client_uses_aws_in_production_without_static_keys(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from types import SimpleNamespace

    from app.integrations import transcribe as transcribe_mod
    from app.integrations.transcribe import AwsTranscribeClient

    monkeypatch.setattr(transcribe_mod, "_transcribe_instance", None)
    monkeypatch.setattr(
        transcribe_mod,
        "get_settings",
        lambda: SimpleNamespace(
            env="production",
            aws_region="ap-southeast-1",
            aws_access_key_id=None,
            aws_secret_access_key=None,
        ),
    )
    client = get_transcribe_client()
    assert isinstance(client, AwsTranscribeClient)
    set_transcribe_client(MockTranscribeClient())


def test_transcribeclient_is_abstract_and_implemented_by_every_client() -> None:
    # The ABC contract makes a missing method fail at instantiation instead of mid-request.
    import inspect

    from app.integrations.transcribe import (
        AwsTranscribeClient,
        MockTranscribeClient,
        TranscribeClient,
    )

    with pytest.raises(TypeError):
        TranscribeClient()  # type: ignore[abstract]
    for impl in (MockTranscribeClient, AwsTranscribeClient):
        assert issubclass(impl, TranscribeClient)
        assert not inspect.isabstract(impl)


def test_transcribestreamsession_is_abstract_and_implemented_by_every_client() -> None:
    # The ABC contract makes a missing method fail at instantiation instead of mid-request.
    import inspect

    from app.integrations.transcribe import (
        AwsTranscribeStreamSession,
        MockTranscribeStreamSession,
        TranscribeStreamSession,
    )

    with pytest.raises(TypeError):
        TranscribeStreamSession()  # type: ignore[abstract]
    for impl in (MockTranscribeStreamSession, AwsTranscribeStreamSession):
        assert issubclass(impl, TranscribeStreamSession)
        assert not inspect.isabstract(impl)


@pytest.mark.asyncio
async def test_aws_transcribe_client_gates_partial_stabilization_by_locale() -> None:
    from unittest.mock import AsyncMock

    from app.integrations.transcribe import AwsTranscribeClient

    captured_calls: list[dict[str, Any]] = []

    async def fake_start_stream(**kwargs: Any) -> Any:
        captured_calls.append(kwargs)
        return SimpleNamespace(input_stream=_FakeInputStream(), output_stream=_FakeOutputStream([]))

    client = AwsTranscribeClient(region="ap-southeast-1")
    client._client = SimpleNamespace(
        start_stream_transcription=AsyncMock(side_effect=fake_start_stream)
    )  # type: ignore[assignment]

    await client.start_stream(room_id="rm_vi", language_code="vi-VN")
    await client.start_stream(room_id="rm_th", language_code="th-TH")
    await client.start_stream(room_id="rm_en", language_code="en-US")
    await client.start_stream(room_id="rm_ja", language_code="ja-JP")

    assert "enable_partial_results_stabilization" not in captured_calls[0]
    assert "partial_results_stability" not in captured_calls[0]
    assert "enable_partial_results_stabilization" not in captured_calls[1]
    assert captured_calls[2]["enable_partial_results_stabilization"] is True
    assert captured_calls[2]["partial_results_stability"] == "medium"
    assert captured_calls[3]["enable_partial_results_stabilization"] is True


@pytest.mark.asyncio
async def test_aws_transcribe_client_falls_back_when_partial_stabilization_rejected() -> None:
    from unittest.mock import AsyncMock

    from app.integrations.transcribe import AwsTranscribeClient, AwsTranscribeStreamSession

    class BadRequestException(Exception):
        pass

    captured_calls: list[dict[str, Any]] = []

    async def fake_start_stream(**kwargs: Any) -> Any:
        captured_calls.append(dict(kwargs))
        if "enable_partial_results_stabilization" in kwargs:
            raise BadRequestException("Partial results stabilization is not supported")
        return SimpleNamespace(input_stream=_FakeInputStream(), output_stream=_FakeOutputStream([]))

    client = AwsTranscribeClient(region="ap-southeast-1")
    client._client = SimpleNamespace(
        start_stream_transcription=AsyncMock(side_effect=fake_start_stream)
    )  # type: ignore[assignment]

    session = await client.start_stream(room_id="rm_fallback", language_code="en-US")

    assert isinstance(session, AwsTranscribeStreamSession)
    assert len(captured_calls) == 2
    assert captured_calls[0]["enable_partial_results_stabilization"] is True
    assert captured_calls[0]["partial_results_stability"] == "medium"
    assert "enable_partial_results_stabilization" not in captured_calls[1]
    assert "partial_results_stability" not in captured_calls[1]


def test_stream_audio_timeline_handles_equal_start_and_end_time() -> None:
    from app.integrations.transcribe import _StreamAudioTimeline

    timeline = _StreamAudioTimeline(sample_rate_hz=16000)
    timeline.record_frame(3200, seq_id=1, timestamp_ms=100)  # 0.0 -> 0.1s
    timeline.record_frame(3200, seq_id=2, timestamp_ms=200)  # 0.1 -> 0.2s

    # Equal boundary start == end deterministically maps to the overlapping frame.
    span0 = timeline.frames_between(0.0, 0.0)
    assert span0 is not None
    assert (span0[0].seq_id, span0[1].seq_id) == (1, 1)

    span = timeline.frames_between(0.1, 0.1)
    assert span is not None
    assert (span[0].seq_id, span[1].seq_id) == (2, 2)
