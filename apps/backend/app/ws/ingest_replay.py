"""Reconnect replay of speech that was buffered but never finalized (spec 03 §2.1).

When the Host's ingest connection drops mid-utterance, the old STT stream dies before
emitting a Final, so frames in `(last_committed_seq, last_received_seq]` were never
transcribed. The client's resend of those seqs is deduplicated, leaving the Redis ring
buffer as the only copy. `UncommittedAudioReplay` feeds them into a dedicated Transcribe
stream at real-time pace while the live stream starts immediately:

- A separate stream keeps replayed and live audio from being merged into one utterance
  and keeps each result's seq range within the audio that stream actually received.
- Real-time pace: Amazon Transcribe recommends streaming close to real time and may
  throttle faster input (the same 1x default as the §2.6 backfill stream).
- No metering: the previous connection already metered this audio when it sent it.
"""

import asyncio
import contextlib
import logging
from collections.abc import Awaitable, Callable, Sequence

from app.integrations.transcribe import (
    TranscribeClient,
    TranscribeStreamSession,
    TranscriptSegmentEvent,
)
from app.schemas.ws_protocol import BinaryAudioFrame

logger = logging.getLogger(__name__)

REPLAY_FRAME_INTERVAL_SECONDS = 0.1
# How long to wait for the last Finals after the replayed audio has been sent.
REPLAY_DRAIN_TIMEOUT_SECONDS = 10.0


class UncommittedAudioReplay:
    """Send buffered speech frames to their own STT stream and hand back its segments."""

    def __init__(
        self,
        *,
        room_id: str,
        language_code: str,
        transcribe_client: TranscribeClient,
        on_segment: Callable[[TranscriptSegmentEvent], Awaitable[None]],
        frame_interval_seconds: float = REPLAY_FRAME_INTERVAL_SECONDS,
        drain_timeout_seconds: float = REPLAY_DRAIN_TIMEOUT_SECONDS,
    ) -> None:
        self._room_id = room_id
        self._language_code = language_code
        self._transcribe_client = transcribe_client
        self._on_segment = on_segment
        self._frame_interval_seconds = max(0.0, frame_interval_seconds)
        self._drain_timeout_seconds = max(0.0, drain_timeout_seconds)

    async def run(self, frames: Sequence[BinaryAudioFrame]) -> None:
        """Replay `frames` in order; failures are logged, never raised to the live session."""
        if not frames:
            return
        try:
            stt_session = await self._transcribe_client.start_stream(
                room_id=self._room_id,
                language_code=self._language_code,
            )
        except Exception as exc:
            logger.warning("Cannot open replay STT stream for room %s: %s", self._room_id, exc)
            return
        consumer = asyncio.create_task(
            self._consume(stt_session), name=f"ws-ingest-replay-stt-{self._room_id}"
        )
        try:
            await self._send_paced(stt_session, frames)
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(asyncio.shield(consumer), self._drain_timeout_seconds)
        finally:
            with contextlib.suppress(Exception):
                await stt_session.close()
            consumer.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await consumer

    async def _send_paced(
        self, stt_session: TranscribeStreamSession, frames: Sequence[BinaryAudioFrame]
    ) -> None:
        try:
            for index, frame in enumerate(frames):
                if index:
                    await asyncio.sleep(self._frame_interval_seconds)
                await stt_session.send_audio(
                    frame.audio_payload, seq_id=frame.seq_id, timestamp_ms=frame.timestamp_ms
                )
            await stt_session.flush_utterance()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("Replay STT send failed for room %s: %s", self._room_id, exc)
        # Ending the input lets Transcribe emit the remaining Finals, then end its output.
        with contextlib.suppress(Exception):
            await stt_session.close()

    async def _consume(self, stt_session: TranscribeStreamSession) -> None:
        try:
            async for seg in stt_session.events():
                await self._on_segment(seg)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("Replay STT output failed for room %s: %s", self._room_id, exc)
