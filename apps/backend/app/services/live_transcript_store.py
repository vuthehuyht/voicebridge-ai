"""Redis Live Transcript Buffer Store (FR-306 / FR-402 / EP06-S4).

Persists Final translated segments into `room:{roomId}:live_transcripts` (Redis List)
so late-joining listeners and F5 reloads can hydrate prior sentences instantaneously.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass

import redis.asyncio as aioredis
from redis.exceptions import RedisError

logger = logging.getLogger(__name__)

DEFAULT_LIVE_TRANSCRIPT_TTL_SECONDS = 12 * 3600


def live_transcripts_list_key(room_id: str) -> str:
    """Return the Redis List key holding Final live transcript records for a room."""
    return f"room:{{{room_id}}}:live_transcripts"


def _optional_int(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return int(value)


@dataclass(frozen=True)
class LiveTranscriptRecord:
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

    def to_json(self) -> str:
        return json.dumps(
            {
                "segmentId": self.segment_id,
                "seqStart": self.seq_start,
                "seqEnd": self.seq_end,
                "startTimeMs": self.start_time_ms,
                "endTimeMs": self.end_time_ms,
                "sourceLang": self.source_lang,
                "sourceText": self.source_text,
                "translations": self.translations,
                "ts": self.ts,
            },
            ensure_ascii=False,
        )


class LiveTranscriptStore:
    """Non-blocking Redis List store for active-room Final subtitle segments."""

    def __init__(
        self,
        redis_client: aioredis.Redis,
        ttl_seconds: int = DEFAULT_LIVE_TRANSCRIPT_TTL_SECONDS,
    ) -> None:
        self._redis = redis_client
        self._ttl_seconds = max(60, ttl_seconds)

    async def append_final_segment(self, room_id: str, record: LiveTranscriptRecord) -> None:
        """Append a Final segment to the room's Redis List and refresh TTL."""
        key = live_transcripts_list_key(room_id)
        try:
            pipe = self._redis.pipeline(transaction=False)
            pipe.rpush(key, record.to_json())
            pipe.expire(key, self._ttl_seconds)
            await pipe.execute()
        except RedisError as exc:
            logger.warning("Failed to append live transcript for room %s: %s", room_id, exc)

    async def refresh_ttl(self, room_id: str) -> None:
        """Extend the transcript TTL without appending, e.g. on PAUSE/RESUME/END_ROOM.

        Appends are the only other place the TTL is refreshed, so a long PAUSE or the gap
        between END_ROOM and the S3 export would otherwise let the transcript expire.
        """
        try:
            await self._redis.expire(live_transcripts_list_key(room_id), self._ttl_seconds)
        except RedisError as exc:
            logger.warning("Failed to refresh live transcript TTL for room %s: %s", room_id, exc)

    async def list_segments(
        self,
        room_id: str,
        *,
        lang: str,
        after_seq: int = 0,
        limit: int = 200,
    ) -> list[dict[str, object]]:
        """Read Final segments with `seqStart > after_seq` formatted for `lang`."""
        key = live_transcripts_list_key(room_id)
        try:
            raw_items = await self._redis.lrange(key, 0, -1)
        except RedisError as exc:
            logger.warning("Failed to read live transcripts for room %s: %s", room_id, exc)
            return []

        results: list[dict[str, object]] = []
        for raw in raw_items:
            try:
                parsed = json.loads(raw)
            except (TypeError, json.JSONDecodeError):
                continue
            if not isinstance(parsed, dict):
                continue
            seq_start = int(parsed.get("seqStart", 0))
            if seq_start <= after_seq:
                continue
            translations = parsed.get("translations") or {}
            translated_text: str | None = None
            if isinstance(translations, dict):
                val = translations.get(lang)
                if isinstance(val, str) and val:
                    translated_text = val
            results.append(
                {
                    "segmentId": str(parsed.get("segmentId") or f"seg-{seq_start}"),
                    "seqStart": seq_start,
                    "seqEnd": int(parsed.get("seqEnd", seq_start)),
                    "isFinal": True,
                    "sourceLang": str(parsed.get("sourceLang") or ""),
                    "sourceText": str(parsed.get("sourceText") or ""),
                    "targetLang": lang,
                    "translatedText": translated_text,
                    "ttsAudioUrl": None,
                    "startTimeMs": _optional_int(parsed.get("startTimeMs")),
                    "endTimeMs": _optional_int(parsed.get("endTimeMs")),
                    "ts": int(parsed.get("ts", 0)),
                }
            )
            if len(results) >= limit:
                break
        return results
