"""Redis ZSET Transcript Log Store (FR-306 / FR-402 / Subtitle Bus).

Persists Final translated segments into ``room:{roomId}:transcript_log`` (Redis ZSET
keyed by ``seqStart``) with a dual-write/read fallback to the legacy List
``room:{roomId}:live_transcripts`` during rolling deployment.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Sequence
from dataclasses import dataclass

import redis.asyncio as aioredis
from redis.exceptions import RedisError

logger = logging.getLogger(__name__)

DEFAULT_TRANSCRIPT_LOG_TTL_SECONDS = 12 * 3600


def transcript_log_key(room_id: str) -> str:
    """Return the Redis ZSET key holding Final transcript records for a room."""
    return f"room:{{{room_id}}}:transcript_log"


def legacy_live_transcripts_key(room_id: str) -> str:
    """Return the legacy Redis List key kept during rolling deployment."""
    return f"room:{{{room_id}}}:live_transcripts"


def _optional_int(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return int(value)


def _decode_str(raw: object) -> str | None:
    if isinstance(raw, bytes):
        return raw.decode("utf-8", errors="replace")
    if isinstance(raw, str):
        return raw
    return None


@dataclass(frozen=True)
class TranscriptRecord:
    """One Final utterance with its source text and all target-language translations."""

    segment_id: str
    seq_start: int
    seq_end: int
    source_lang: str
    source_text: str
    translations: dict[str, str]
    ts: int
    # Session-relative display time (spec 04 §3.2); None for records written before it existed.
    start_time_ms: int | None = None
    end_time_ms: int | None = None
    # Recovered from audio spoken while the speaker was offline (spec 03 §2.6.4).
    backfill: bool = False

    def to_json(self) -> str:
        """Serialize this record to compact JSON for Redis ZSET/List storage."""
        data: dict[str, object] = {
            "segmentId": self.segment_id,
            "seqStart": self.seq_start,
            "seqEnd": self.seq_end,
            "startTimeMs": self.start_time_ms,
            "endTimeMs": self.end_time_ms,
            "sourceLang": self.source_lang,
            "sourceText": self.source_text,
            "translations": self.translations,
            "ts": self.ts,
        }
        if self.backfill:
            data["backfill"] = True
        return json.dumps(data, ensure_ascii=False)

    @classmethod
    def from_dict(
        cls,
        parsed: dict[str, object],
        *,
        default_source_lang: str = "",
    ) -> TranscriptRecord | None:
        """Build a TranscriptRecord from a decoded JSON object."""
        seq_start = _optional_int(parsed.get("seqStart")) or 0
        seq_end = _optional_int(parsed.get("seqEnd"))
        ts = _optional_int(parsed.get("ts")) or 0
        raw_translations = parsed.get("translations")
        translations: dict[str, str] = {}
        if isinstance(raw_translations, dict):
            for k, v in raw_translations.items():
                if isinstance(k, str) and isinstance(v, str):
                    translations[k] = v

        return cls(
            segment_id=str(parsed.get("segmentId") or f"seg-{seq_start}"),
            seq_start=seq_start,
            seq_end=seq_end if seq_end is not None else seq_start,
            source_lang=str(parsed.get("sourceLang") or default_source_lang),
            source_text=str(parsed.get("sourceText") or ""),
            translations=translations,
            ts=ts,
            start_time_ms=_optional_int(parsed.get("startTimeMs")),
            end_time_ms=_optional_int(parsed.get("endTimeMs")),
            backfill=parsed.get("backfill") is True,
        )

    @classmethod
    def from_json(cls, raw: object) -> TranscriptRecord | None:
        """Parse a JSON string/bytes payload into a TranscriptRecord, or None if invalid."""
        text = _decode_str(raw)
        if text is None:
            return None
        try:
            parsed = json.loads(text)
        except (TypeError, json.JSONDecodeError):
            return None
        if not isinstance(parsed, dict):
            return None
        return cls.from_dict(parsed)

    def to_segment(
        self,
        room_id: str,
        lang: str,
        *,
        replay: bool = False,
    ) -> dict[str, object]:
        """Format this record as a SUBTITLE_SEGMENT / REST transcript payload for ``lang``."""
        raw_val = self.translations.get(lang)
        translated_text = raw_val if isinstance(raw_val, str) and raw_val else None
        payload: dict[str, object] = {
            "event": "SUBTITLE_SEGMENT",
            "roomId": room_id,
            "segmentId": self.segment_id,
            "seqStart": self.seq_start,
            "seqEnd": self.seq_end,
            "isFinal": True,
            "sourceLang": self.source_lang,
            "sourceText": self.source_text,
            "targetLang": lang,
            "translatedText": translated_text,
            "ttsAudioUrl": None,
            "startTimeMs": self.start_time_ms,
            "endTimeMs": self.end_time_ms,
            "ts": self.ts,
        }
        if replay:
            payload["replay"] = True
        if self.backfill:
            payload["backfill"] = True
        return payload


class TranscriptLog:
    """Non-blocking Redis ZSET store for active-room Final subtitle segments."""

    def __init__(
        self,
        redis_client: aioredis.Redis,
        ttl_seconds: int = DEFAULT_TRANSCRIPT_LOG_TTL_SECONDS,
    ) -> None:
        self._redis = redis_client
        self._ttl_seconds = max(60, ttl_seconds)

    async def upsert(
        self, room_id: str, record: TranscriptRecord, *, legacy: bool = True
    ) -> None:
        """Upsert a Final segment by seqStart into ZSET and dual-write legacy List.

        `legacy=False` skips the append-only List, whose readers assume seq order.
        """
        zset_key = transcript_log_key(room_id)
        legacy_key = legacy_live_transcripts_key(room_id)
        payload = record.to_json()
        try:
            pipe = self._redis.pipeline(transaction=True)
            pipe.zremrangebyscore(zset_key, record.seq_start, record.seq_start)
            pipe.zadd(zset_key, {payload: record.seq_start})
            pipe.expire(zset_key, self._ttl_seconds)
            if legacy:
                # Transition release only: old tasks still read the List (remove next release).
                pipe.rpush(legacy_key, payload)
                pipe.expire(legacy_key, self._ttl_seconds)
            await pipe.execute()
        except RedisError as exc:
            logger.warning("Failed to upsert transcript log for room %s: %s", room_id, exc)

    async def refresh_ttl(self, room_id: str) -> None:
        """Extend the transcript TTL without appending, e.g. on PAUSE/RESUME/END_ROOM."""
        try:
            pipe = self._redis.pipeline(transaction=False)
            pipe.expire(transcript_log_key(room_id), self._ttl_seconds)
            pipe.expire(legacy_live_transcripts_key(room_id), self._ttl_seconds)
            await pipe.execute()
        except RedisError as exc:
            logger.warning("Failed to refresh transcript log TTL for room %s: %s", room_id, exc)

    async def list_records(
        self,
        room_id: str,
        *,
        after_seq: int,
        limit: int,
    ) -> list[TranscriptRecord]:
        """Read ordered Final records with ``seq_start > after_seq`` (raises RedisError)."""
        if limit <= 0:
            return []
        zset_key = transcript_log_key(room_id)
        if await self._redis.zcard(zset_key) > 0:
            raw_items = await self._redis.zrangebyscore(
                zset_key,
                f"({after_seq}",
                "+inf",
                start=0,
                num=limit,
            )
            return self._parse_items(raw_items, limit=limit)

        legacy_raw = await self._redis.lrange(legacy_live_transcripts_key(room_id), 0, -1)
        by_seq: dict[int, TranscriptRecord] = {}
        for raw in legacy_raw:
            record = TranscriptRecord.from_json(raw)
            if record is not None and record.seq_start > after_seq:
                by_seq[record.seq_start] = record
        ordered = [by_seq[seq] for seq in sorted(by_seq)]
        return ordered[:limit]

    async def list_segments(
        self,
        room_id: str,
        *,
        lang: str,
        after_seq: int = 0,
        limit: int = 200,
    ) -> list[dict[str, object]]:
        """Read Final segments with ``seqStart > after_seq`` formatted for ``lang``."""
        try:
            records = await self.list_records(room_id, after_seq=after_seq, limit=limit)
        except RedisError as exc:
            logger.warning("Failed to read transcript log for room %s: %s", room_id, exc)
            return []
        return [record.to_segment(room_id, lang, replay=False) for record in records]

    async def read_all(
        self,
        room_id: str,
        *,
        page_size: int = 1000,
    ) -> list[TranscriptRecord]:
        """Page through all Final records in Redis (raises RedisError on failure)."""
        if page_size <= 0:
            return []
        records: list[TranscriptRecord] = []
        cursor = -1
        while True:
            batch = await self.list_records(room_id, after_seq=cursor, limit=page_size)
            records.extend(batch)
            if not batch or len(batch) < page_size:
                break
            cursor = batch[-1].seq_start
        return records

    async def exists(self, room_id: str) -> bool:
        """Return True if either the ZSET or legacy List key exists (raises RedisError)."""
        count = await self._redis.exists(
            transcript_log_key(room_id),
            legacy_live_transcripts_key(room_id),
        )
        return bool(count)

    async def delete(self, room_id: str) -> None:
        """Delete both ZSET and legacy List keys, swallowing and logging Redis errors."""
        try:
            await self._redis.delete(
                transcript_log_key(room_id),
                legacy_live_transcripts_key(room_id),
            )
        except RedisError as exc:
            logger.warning("Failed to delete transcript log for room %s: %s", room_id, exc)

    @staticmethod
    def _parse_items(raw_items: Sequence[object], *, limit: int) -> list[TranscriptRecord]:
        records: list[TranscriptRecord] = []
        for raw in raw_items:
            record = TranscriptRecord.from_json(raw)
            if record is not None:
                records.append(record)
                if len(records) >= limit:
                    break
        return records
