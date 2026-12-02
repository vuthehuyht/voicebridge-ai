"""Demand-Driven Multi-Provider TTS Pipeline (FR-305 / EP06-S3).

Synthesizes speech only for `Final` segments, and only for target languages with at
least one listener's speaker currently on (`HGET room:{roomId}:tts_count {lang} > 0`),
uploading each result to S3 under the `tts/` prefix (24h lifecycle).
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import redis.asyncio as aioredis

from app.integrations.s3 import S3Client
from app.integrations.tts import TTSClient

logger = logging.getLogger(__name__)


class RealtimeTtsPipeline:
    """Gate TTS synthesis on active listener demand and upload results to S3."""

    def __init__(
        self, *, tts_client: TTSClient, s3_client: S3Client, redis_client: aioredis.Redis
    ) -> None:
        self._tts_client = tts_client
        self._s3_client = s3_client
        self._redis = redis_client

    @staticmethod
    def _tts_count_key(room_id: str) -> str:
        return f"room:{room_id}:tts_count"

    @staticmethod
    def _room_state_key(room_id: str) -> str:
        return f"room:{room_id}:state"

    async def synthesize_segment(
        self,
        *,
        room_id: str,
        segment_id: str,
        translations: dict[str, str],
        is_final: bool,
    ) -> dict[str, str]:
        """Synthesize and upload TTS audio for `translations` with active listeners."""
        if not is_final or not translations:
            return {}

        try:
            degraded = await self._redis.hget(self._room_state_key(room_id), "ttsDegraded")
            if degraded in ("1", b"1"):
                return {}
            counts = await self._redis.hgetall(self._tts_count_key(room_id))
        except Exception:
            logger.warning(
                "Failed to read tts_count for room=%s segment=%s; skipping TTS",
                room_id,
                segment_id,
                exc_info=True,
            )
            return {}

        pending = langs_with_tts_listeners(translations, counts)
        if not pending:
            return {}

        outcomes = await asyncio.gather(
            *(self._tts_client.synthesize(text=text, lang=lang) for lang, text in pending.items()),
            return_exceptions=True,
        )
        result: dict[str, str] = {}
        for lang, outcome in zip(pending, outcomes, strict=True):
            if isinstance(outcome, BaseException):
                logger.warning(
                    "TTS synthesis failed for room=%s segment=%s lang=%s: %s",
                    room_id,
                    segment_id,
                    lang,
                    outcome,
                )
                continue
            if outcome is None:
                continue
            url = await self._upload_audio(room_id, segment_id, lang, outcome)
            if url is not None:
                result[lang] = url

        return result

    async def _upload_audio(
        self, room_id: str, segment_id: str, lang: str, audio: bytes
    ) -> str | None:
        """Upload one synthesized MP3; None (logged) when S3 fails so other langs still ship."""
        try:
            return await self._s3_client.upload_bytes(
                f"tts/{room_id}/{segment_id}_{lang}.mp3",
                audio,
                content_type="audio/mpeg",
            )
        except Exception:
            logger.warning(
                "TTS upload failed for room=%s segment=%s lang=%s",
                room_id,
                segment_id,
                lang,
                exc_info=True,
            )
            return None


def langs_with_tts_listeners(
    translations: dict[str, str], counts: dict[Any, Any]
) -> dict[str, str]:
    """Non-empty translations whose language has at least one TTS listener (FR-305)."""
    pending: dict[str, str] = {}
    for lang, text in translations.items():
        if not text.strip():
            continue
        try:
            count = int(counts.get(lang, 0) or 0)
        except (TypeError, ValueError):
            count = 0
        if count > 0:
            pending[lang] = text
    return pending
