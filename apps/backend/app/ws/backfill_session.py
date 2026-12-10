"""Dedicated offline-backlog STT & translation stream for host reconnects (spec 03 §2.6.4)."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

import redis.asyncio as aioredis
from fastapi import WebSocket
from redis.exceptions import RedisError

from app.integrations.transcribe import (
    TranscribeClient,
    TranscribeStreamSession,
    TranscriptSegmentEvent,
)
from app.integrations.translate import TranslateClient
from app.schemas.ws_protocol import BinaryAudioFrame
from app.services.transcript_log import TranscriptLog, TranscriptRecord
from app.services.translation_pipeline import RealtimeTranslationPipeline
from app.ws.backfill_gaps import (
    MAX_BACKFILL_FRAMES,
    BackfillGap,
    BackfillGapStore,
    find_gap,
    open_session_gap,
    read_paused_at_ms,
)
from app.ws.session_clock import FRAME_DURATION_MS, SessionClock
from app.ws.subtitle_bus import SubtitlePublisher

logger = logging.getLogger(__name__)

BACKFILL_ACK_INTERVAL_SECONDS = 0.5
BACKFILL_DRAIN_TIMEOUT_SECONDS = 10.0
ROOM_META_TTL_SECONDS = 12 * 3600

SendJsonFn = Callable[[WebSocket, dict[str, object]], Awaitable[None]]
BackfillResult = tuple[bool, str | None, str | None]
_OK: BackfillResult = (True, None, None)


def _now_ms() -> int:
    return int(time.time() * 1000)


def room_meta_hash_key(room_id: str) -> str:
    """Return Redis hash key storing room metadata including `backfill_version`."""
    return f"room:{{{room_id}}}:meta"


@dataclass
class _ActiveBackfill:
    backfill_id: str
    from_seq: int
    to_seq: int
    frame_count: int
    gap: BackfillGap
    stt_session: TranscribeStreamSession | None
    consumer_task: asyncio.Task[None] | None = None
    ack_task: asyncio.Task[None] | None = None
    committed_seq: int = 0
    segment_count: int = 0
    received_frames: int = 0
    stt_failed: bool = False
    frame_ts: dict[int, int] = field(default_factory=dict)


class BackfillSession:
    """Handles at most one concurrent offline-backfill stream per ingest session.

    Backfill frames bypass `room:{id}:audio_buffer`, live `last_received_seq`/
    `last_committed_seq`, TTS synthesis, and all billing metering (spec 03 §2.6.4 & §2.6.6).
    Because backfill is free, every range is checked against the persisted offline gaps
    (`backfill_gaps.py`) instead of being trusted as the client declared it.
    """

    def __init__(
        self,
        *,
        room_id: str,
        source_lang: str,
        target_langs: list[str],
        redis_client: aioredis.Redis,
        transcribe_client: TranscribeClient | None,
        translate_client: TranslateClient | None,
        subtitle_publisher: SubtitlePublisher | None,
        clock: SessionClock,
        send_json: SendJsonFn,
        gap_store: BackfillGapStore | None = None,
        ack_interval_seconds: float = BACKFILL_ACK_INTERVAL_SECONDS,
        drain_timeout_seconds: float = BACKFILL_DRAIN_TIMEOUT_SECONDS,
    ) -> None:
        self._room_id = room_id
        self._source_lang = source_lang
        self._target_langs = list(target_langs)
        self._redis = redis_client
        self._transcribe_client = transcribe_client
        self._translate_pipeline = (
            RealtimeTranslationPipeline(
                translate_client=translate_client,
                on_billed_chars=None,
                on_unbilled_chars=None,
            )
            if translate_client is not None and self._target_langs
            else None
        )
        # Same publisher as the live path: None (no subscribers wired) means publish nothing.
        self._subtitle_publisher = subtitle_publisher
        self._transcript_log = TranscriptLog(redis_client)
        self._clock = clock
        self._send_json = send_json
        self._ack_interval_seconds = max(0.05, ack_interval_seconds)
        self._drain_timeout_seconds = max(0.05, drain_timeout_seconds)
        self._active: _ActiveBackfill | None = None
        self._finishing = False
        self._finish_task: asyncio.Task[None] | None = None
        self._gap_store = gap_store or BackfillGapStore(redis_client)
        self._gaps: list[BackfillGap] = []
        self._open_gap: BackfillGap | None = None
        self._gaps_dirty = False

    @property
    def is_active(self) -> bool:
        """True while a backfill stream is open or draining."""
        return self._active is not None or self._finishing

    async def open_gap(self, *, last_received_seq: int, last_frame_at_ms: int | None) -> None:
        """Record the offline window that ends with this ingest session (call at handshake)."""
        self._gaps = await self._gap_store.load(self._room_id)
        self._open_gap = open_session_gap(
            self._gaps,
            last_received_seq=last_received_seq,
            last_frame_at_ms=last_frame_at_ms,
            now_ms=_now_ms(),
            paused_at_ms=await read_paused_at_ms(self._redis, self._room_id),
        )
        if self._open_gap is not None:
            await self._gap_store.save(self._room_id, self._gaps)

    async def observe_live_frame(self, seq_id: int) -> None:
        """Close the open gap at the first accepted live frame of this session."""
        gap = self._open_gap
        if gap is None:
            return
        self._open_gap = None
        gap.close(seq_id - 1, _now_ms())
        if gap.is_empty:
            self._gaps = [g for g in self._gaps if g is not gap]
        await self._gap_store.save(self._room_id, self._gaps)

    async def start(
        self,
        websocket: WebSocket,
        *,
        backfill_id: object,
        from_seq: object,
        to_seq: object,
        frame_count: object,
    ) -> BackfillResult:
        """Validate BACKFILL_START against the recorded offline gaps and open a STT stream."""
        if self._active is not None or self._finishing:
            return False, "BACKFILL_ALREADY_ACTIVE", "A backfill stream is already active"
        parsed = _validate_start_args(backfill_id, from_seq, to_seq, frame_count)
        if parsed is None:
            return False, "INVALID_BACKFILL_START", "Invalid BACKFILL_START parameters"
        bid, f_seq, t_seq, f_count = parsed
        gap = find_gap(self._gaps, f_seq, t_seq, _now_ms())
        if gap is None:
            return (
                False,
                "BACKFILL_OUT_OF_RANGE",
                f"Backfill range [{f_seq}, {t_seq}] is outside any recorded offline gap",
            )
        if gap.budget_left == 0:
            return False, "BACKFILL_BUDGET_EXHAUSTED", "Backfill budget for this gap is used up"

        stt_session, error = await self._open_stt_stream()
        if error is not None:
            return error
        active = _ActiveBackfill(
            backfill_id=bid,
            from_seq=f_seq,
            to_seq=t_seq,
            frame_count=f_count,
            gap=gap,
            stt_session=stt_session,
            # Audio finalized before a mid-backfill drop is acknowledged straight away.
            committed_seq=max(f_seq - 1, min(gap.committed_seq, t_seq)),
        )
        self._active = active
        if stt_session is not None:
            active.consumer_task = asyncio.create_task(
                self._consume_loop(websocket, active, stt_session),
                name=f"ws-backfill-stt-{self._room_id}",
            )
        active.ack_task = asyncio.create_task(
            self._ack_loop(websocket, active),
            name=f"ws-backfill-ack-{self._room_id}",
        )
        return _OK

    async def _open_stt_stream(
        self,
    ) -> tuple[TranscribeStreamSession | None, BackfillResult | None]:
        if self._transcribe_client is None:
            return None, None
        try:
            session = await self._transcribe_client.start_stream(
                room_id=self._room_id,
                language_code=self._source_lang,
            )
        except Exception as exc:
            logger.warning("Backfill STT start failed for room %s: %s", self._room_id, exc)
            return None, (
                False,
                "STT_STREAM_ERROR",
                "Unable to start backfill speech-to-text stream",
            )
        return session, None

    async def feed_frame(self, frame: BinaryAudioFrame) -> BackfillResult:
        """Forward a FLAG_BACKFILL binary frame to the dedicated backfill STT stream."""
        active = self._active
        if active is None:
            return False, "BACKFILL_NOT_ACTIVE", "No active backfill stream"
        rejection = _check_frame(active, frame)
        if rejection is not None:
            return rejection
        active.received_frames += 1
        if frame.seq_id <= active.gap.committed_seq:
            # Already finalized before a reconnect: skip so no sentence is transcribed twice.
            return _OK
        if active.gap.budget_left == 0:
            return False, "BACKFILL_BUDGET_EXHAUSTED", "Backfill budget for this gap is used up"
        active.gap.fed_frames += 1
        self._gaps_dirty = True
        active.frame_ts[frame.seq_id] = frame.timestamp_ms
        if len(active.frame_ts) > MAX_BACKFILL_FRAMES:
            del active.frame_ts[min(active.frame_ts)]
        if frame.is_speech and active.stt_session is not None and not active.stt_failed:
            try:
                await active.stt_session.send_audio(
                    frame.audio_payload,
                    seq_id=frame.seq_id,
                    timestamp_ms=frame.timestamp_ms,
                )
            except Exception as exc:
                active.stt_failed = True
                logger.warning("Backfill send_audio failed for room %s: %s", self._room_id, exc)
        return _OK

    async def finish(
        self,
        websocket: WebSocket,
        *,
        backfill_id: object,
    ) -> BackfillResult:
        """Schedule non-blocking STT drain, backfill_version bump, and BACKFILL_DONE emit."""
        active = self._active
        if active is None:
            return False, "BACKFILL_NOT_ACTIVE", "No active backfill stream"
        if not isinstance(backfill_id, str) or backfill_id != active.backfill_id:
            return False, "BACKFILL_ID_MISMATCH", "BACKFILL_END does not match active backfillId"

        self._active = None
        self._finishing = True
        self._finish_task = asyncio.create_task(
            self._complete_backfill(websocket, active),
            name=f"ws-backfill-finish-{self._room_id}",
        )
        return True, None, None

    async def wait_finished(self) -> None:
        """Wait for an in-flight background finish task to complete."""
        task = self._finish_task
        if task is not None:
            with contextlib.suppress(asyncio.CancelledError):
                await task

    async def _complete_backfill(self, websocket: WebSocket, active: _ActiveBackfill) -> None:
        try:
            await _stop_task(active.ack_task)
            await self._drain_stt(active)
            await self._persist_gaps()
            if active.stt_failed and active.committed_seq < active.to_seq:
                await self._report_stt_failure(websocket, active)
                return
            version = await self._bump_backfill_version()
            with contextlib.suppress(Exception):
                await self._send_json(
                    websocket,
                    {
                        "event": "BACKFILL_DONE",
                        "backfillId": active.backfill_id,
                        "fromSeq": active.from_seq,
                        "toSeq": active.to_seq,
                        "segmentCount": active.segment_count,
                        "backfillVersion": version,
                    },
                )
            await self._publish_completed(version)
        finally:
            self._finishing = False
            if self._finish_task is asyncio.current_task():
                self._finish_task = None

    async def _drain_stt(self, active: _ActiveBackfill) -> None:
        if active.stt_session is not None:
            with contextlib.suppress(Exception):
                await active.stt_session.flush_utterance()
            with contextlib.suppress(Exception):
                await active.stt_session.close()
        if active.consumer_task is not None:
            with contextlib.suppress(TimeoutError, Exception):
                await asyncio.wait_for(active.consumer_task, self._drain_timeout_seconds)
            if not active.consumer_task.done():
                await _stop_task(active.consumer_task)

    async def _report_stt_failure(self, websocket: WebSocket, active: _ActiveBackfill) -> None:
        """Tell the client which audio is still unfinalized so it keeps and re-sends it."""
        if active.segment_count > 0:
            await self._publish_completed(await self._bump_backfill_version())
        with contextlib.suppress(Exception):
            await self._send_json(
                websocket,
                {
                    "event": "ERROR",
                    "code": "STT_STREAM_ERROR",
                    "message": "Backfill speech-to-text stream failed",
                    "backfillId": active.backfill_id,
                    "committedSeq": active.committed_seq,
                },
            )

    async def _publish_completed(self, version: int) -> None:
        if self._subtitle_publisher is None:
            return
        with contextlib.suppress(Exception):
            await self._subtitle_publisher.publish_room_event(
                self._room_id,
                {"event": "BACKFILL_COMPLETED", "backfillVersion": version},
            )

    async def _persist_gaps(self) -> None:
        if not self._gaps_dirty:
            return
        self._gaps_dirty = False
        await self._gap_store.save(self._room_id, self._gaps)

    async def abort(self) -> None:
        """Cleanly cancel background tasks and close STT on disconnect/shutdown."""
        active = self._active
        self._active = None
        finish_task = self._finish_task
        self._finish_task = None
        self._finishing = False
        await _stop_task(finish_task)
        if active is not None:
            await _stop_task(active.ack_task)
            if active.stt_session is not None:
                with contextlib.suppress(Exception):
                    await active.stt_session.close()
            await _stop_task(active.consumer_task)
        await self._persist_gaps()

    async def _ack_loop(self, websocket: WebSocket, active: _ActiveBackfill) -> None:
        while self._active is active:
            await asyncio.sleep(self._ack_interval_seconds)
            if self._active is not active:
                return
            await self._persist_gaps()
            with contextlib.suppress(Exception):
                await self._send_json(
                    websocket,
                    {
                        "event": "BACKFILL_ACK",
                        "backfillId": active.backfill_id,
                        "committedSeq": active.committed_seq,
                    },
                )

    async def _consume_loop(
        self,
        websocket: WebSocket,
        active: _ActiveBackfill,
        stt_session: TranscribeStreamSession,
    ) -> None:
        try:
            async for seg in stt_session.events():
                if seg.is_final and seg.text.strip():
                    await self._handle_final_segment(websocket, active, seg)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            active.stt_failed = True
            logger.warning("Backfill STT consumer failed for room %s: %s", self._room_id, exc)

    async def _handle_final_segment(
        self,
        websocket: WebSocket,
        active: _ActiveBackfill,
        seg: TranscriptSegmentEvent,
    ) -> None:
        translations = await self._translate(seg)
        start_ts = active.frame_ts.get(seg.seq_start, seg.timestamp_ms)
        end_ts = active.frame_ts.get(seg.seq_end, seg.timestamp_ms) + FRAME_DURATION_MS
        start_ms = self._clock.offset_ms(start_ts)
        end_ms = self._clock.offset_ms(end_ts)
        record = TranscriptRecord(
            segment_id=seg.segment_id,
            seq_start=seg.seq_start,
            seq_end=seg.seq_end,
            source_lang=self._source_lang,
            source_text=seg.text,
            translations=translations,
            ts=seg.timestamp_ms,
            start_time_ms=start_ms,
            end_time_ms=end_ms,
            backfill=True,
        )
        try:
            # Old tasks read the legacy List in seq order; an older line appended late would
            # show up out of order there, so backfill writes only the ZSET.
            await self._transcript_log.upsert(self._room_id, record, legacy=False)
        except RedisError as exc:
            logger.warning(
                "Backfill TranscriptLog upsert failed for room %s: %s", self._room_id, exc
            )
            return

        active.committed_seq = max(active.committed_seq, seg.seq_end)
        active.gap.committed_seq = max(active.gap.committed_seq, seg.seq_end)
        self._gaps_dirty = True
        active.segment_count += 1
        for seq in [s for s in active.frame_ts if s <= seg.seq_end]:
            del active.frame_ts[seq]
        await self._publish_backfill_subtitles(websocket, seg, translations, start_ms, end_ms)

    async def _translate(self, seg: TranscriptSegmentEvent) -> dict[str, str]:
        if self._translate_pipeline is None:
            return {}
        try:
            result = await self._translate_pipeline.translate_segment(
                segment_id=seg.segment_id,
                text=seg.text,
                is_final=True,
                source_lang=self._source_lang,
                target_langs=self._target_langs,
            )
            return dict(result)
        except Exception as exc:
            logger.warning("Backfill MT failed for room %s: %s", self._room_id, exc)
            return {}

    async def _publish_backfill_subtitles(
        self,
        websocket: WebSocket,
        seg: TranscriptSegmentEvent,
        translations: dict[str, str],
        start_time_ms: int | None,
        end_time_ms: int | None,
    ) -> None:
        for target_lang, translated_text in translations.items():
            payload: dict[str, object] = {
                "event": "SUBTITLE_SEGMENT",
                "roomId": self._room_id,
                "segmentId": seg.segment_id,
                "seqStart": seg.seq_start,
                "seqEnd": seg.seq_end,
                "isFinal": True,
                "backfill": True,
                "sourceLang": self._source_lang,
                "sourceText": seg.text,
                "targetLang": target_lang,
                "translatedText": translated_text,
                "ttsAudioUrl": None,
                "startTimeMs": start_time_ms,
                "endTimeMs": end_time_ms,
                "ts": seg.timestamp_ms,
            }
            with contextlib.suppress(Exception):
                await self._send_json(websocket, payload)
            if self._subtitle_publisher is None:
                continue
            with contextlib.suppress(Exception):
                await self._subtitle_publisher.publish_segment(self._room_id, target_lang, payload)

    async def _bump_backfill_version(self) -> int:
        try:
            key = room_meta_hash_key(self._room_id)
            res = await self._redis.hincrby(key, "backfill_version", 1)
            await self._redis.expire(key, ROOM_META_TTL_SECONDS)
            return int(res)
        except RedisError as exc:
            logger.warning("Failed to bump backfill_version for room %s: %s", self._room_id, exc)
            return 0


def _validate_start_args(
    backfill_id: object,
    from_seq: object,
    to_seq: object,
    frame_count: object,
) -> tuple[str, int, int, int] | None:
    if not isinstance(backfill_id, str) or not backfill_id.strip():
        return None
    if (
        isinstance(from_seq, bool)
        or isinstance(to_seq, bool)
        or isinstance(frame_count, bool)
        or not isinstance(from_seq, int)
        or not isinstance(to_seq, int)
        or not isinstance(frame_count, int)
    ):
        return None
    if from_seq < 1 or to_seq < from_seq or not (1 <= frame_count <= MAX_BACKFILL_FRAMES):
        return None
    return backfill_id.strip(), from_seq, to_seq, frame_count


def _check_frame(active: _ActiveBackfill, frame: BinaryAudioFrame) -> BackfillResult | None:
    if not (active.from_seq <= frame.seq_id <= active.to_seq):
        return (
            False,
            "BACKFILL_OUT_OF_RANGE",
            f"Backfill frame seq {frame.seq_id} outside [{active.from_seq}, {active.to_seq}]",
        )
    if active.received_frames >= active.frame_count:
        return False, "BACKFILL_FRAME_LIMIT", "More backfill frames than declared in frameCount"
    return None


async def _stop_task(task: asyncio.Task[None] | None) -> None:
    if task is None or task.done():
        return
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError, Exception):
        await task
