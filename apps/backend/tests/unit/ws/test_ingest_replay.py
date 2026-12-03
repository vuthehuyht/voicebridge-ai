"""Unit tests for UncommittedAudioReplay (spec 03 §2.1 reconnect replay)."""

import asyncio
from typing import Any

from app.integrations.transcribe import MockTranscribeClient, TranscriptSegmentEvent
from app.schemas.ws_protocol import CODEC_PCM_16KHZ, FLAG_VAD_SPEECH, BinaryAudioFrame
from app.ws.ingest_replay import UncommittedAudioReplay


def _frame(seq_id: int) -> BinaryAudioFrame:
    return BinaryAudioFrame(
        seq_id=seq_id,
        timestamp_ms=1_000 + seq_id * 100,
        codec=CODEC_PCM_16KHZ,
        flags=FLAG_VAD_SPEECH,
        audio_payload=b"\x01\x02" * 1600,
    )


def _replay(
    transcribe: MockTranscribeClient, segments: list[TranscriptSegmentEvent], **kwargs: Any
) -> UncommittedAudioReplay:
    async def on_segment(seg: TranscriptSegmentEvent) -> None:
        segments.append(seg)

    return UncommittedAudioReplay(
        room_id="rm_r",
        language_code="en",
        transcribe_client=transcribe,
        on_segment=on_segment,
        **kwargs,
    )


async def test_replay_sends_frames_in_order_then_finalizes_and_closes_stream() -> None:
    transcribe = MockTranscribeClient()
    segments: list[TranscriptSegmentEvent] = []

    await _replay(transcribe, segments, frame_interval_seconds=0.0).run([_frame(3), _frame(5)])

    stream = transcribe.sessions[0]
    assert [chunk[0] for chunk in stream.sent_chunks] == [3, 5]
    assert stream.flushed_count == 1
    assert stream.closed is True
    finals = [seg for seg in segments if seg.is_final]
    assert [(seg.seq_start, seg.seq_end) for seg in finals] == [(3, 5)]


async def test_replay_paces_frames_at_the_configured_interval() -> None:
    transcribe = MockTranscribeClient(auto_emit_on_audio=False)
    loop = asyncio.get_running_loop()
    started = loop.time()

    await _replay(transcribe, [], frame_interval_seconds=0.05).run(
        [_frame(1), _frame(2), _frame(3)]
    )

    assert loop.time() - started >= 0.1  # two gaps between three frames


async def test_replay_without_frames_opens_no_stream() -> None:
    transcribe = MockTranscribeClient()

    await _replay(transcribe, []).run([])

    assert transcribe.sessions == []


async def test_replay_swallows_stt_start_and_send_failures() -> None:
    transcribe = MockTranscribeClient()
    transcribe.raise_on_start = RuntimeError("throttled")
    await _replay(transcribe, []).run([_frame(1)])
    assert transcribe.sessions == []

    transcribe.raise_on_start = None
    original_start = transcribe.start_stream

    async def broken_start(**kwargs: Any) -> Any:
        stream = await original_start(**kwargs)

        async def broken_send(*_a: Any, **_kw: Any) -> None:
            raise RuntimeError("HTTP/2 stream reset")

        stream.send_audio = broken_send  # type: ignore[method-assign]
        return stream

    transcribe.start_stream = broken_start  # type: ignore[method-assign]
    await _replay(transcribe, [], frame_interval_seconds=0.0).run([_frame(1)])
    assert transcribe.sessions[0].closed is True


async def test_replay_stops_waiting_for_finals_after_drain_timeout() -> None:
    transcribe = MockTranscribeClient(auto_emit_on_audio=False)

    async def never_ending_close() -> None:
        return None  # the provider never ends its output stream

    original_start = transcribe.start_stream

    async def start(**kwargs: Any) -> Any:
        stream = await original_start(**kwargs)
        stream.close = never_ending_close  # type: ignore[method-assign]
        return stream

    transcribe.start_stream = start  # type: ignore[method-assign]
    await asyncio.wait_for(
        _replay(transcribe, [], frame_interval_seconds=0.0, drain_timeout_seconds=0.05).run(
            [_frame(1)]
        ),
        timeout=2.0,
    )
