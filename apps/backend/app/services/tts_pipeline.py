"""Demand-Driven Multi-Provider TTS Pipeline (FR-305 / EP06-S3).

Synthesizes speech only for `Final` segments, and only for target languages with at
least one listener's speaker currently on (`HGET room:{roomId}:tts_count {lang} > 0`),
uploading each result to S3 under the `tts/` prefix (24h lifecycle).
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
from typing import Any

import redis.asyncio as aioredis

from app.integrations.s3 import S3Client
from app.integrations.tts import TTSClient

logger = logging.getLogger(__name__)

AI_KILLSWITCH_REDIS_KEY = "ai:provider:killswitch"
AI_ERROR_5XX_REDIS_KEY = "ai:provider:errors:5xx"
AZURE_TTS_LANGS = frozenset({"vi-VN", "th-TH", "id-ID"})


def filter_killswitched_langs(
    pending: dict[str, str],
    raw_state: str | bytes | None,
) -> dict[str, str]:
    """Drop languages suppressed by the Redis AI provider kill-switch (Text-only fallback)."""
    if not raw_state or not pending:
        return pending
    try:
        text_raw = raw_state.decode("utf-8") if isinstance(raw_state, bytes) else str(raw_state)
        data = json.loads(text_raw)
    except (ValueError, TypeError):
        return pending
    if not isinstance(data, dict):
        return pending
    if data.get("textOnlyGlobal"):
        return {}

    disabled_langs = {str(x) for x in (data.get("disabledLanguages") or [])}
    disabled_providers = {str(x).lower() for x in (data.get("disabledProviders") or [])}
    filtered: dict[str, str] = {}
    for lang, text in pending.items():
        if lang in disabled_langs:
            continue
        is_azure = lang in AZURE_TTS_LANGS
        if is_azure and "azure_speech" in disabled_providers:
            continue
        if not is_azure and "aws_polly" in disabled_providers:
            continue
        filtered[lang] = text
    return filtered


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
        return f"room:{{{room_id}}}:tts_count"

    @staticmethod
    def _room_state_key(room_id: str) -> str:
        return f"room:{{{room_id}}}:state"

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

        killswitch_raw: str | bytes | None = None
        try:
            killswitch_raw = await self._redis.get(AI_KILLSWITCH_REDIS_KEY)
        except Exception:
            logger.warning(
                "Failed to read AI kill-switch state; proceeding without kill-switch",
                exc_info=True,
            )

        pending = filter_killswitched_langs(
            langs_with_tts_listeners(translations, counts),
            killswitch_raw,
        )
        if not pending:
            return {}

        outcomes = await asyncio.gather(
            *(
                self._synthesize_and_upload(room_id, segment_id, lang, text)
                for lang, text in pending.items()
            )
        )
        return {lang: url for lang, url in outcomes if url is not None}

    async def _synthesize_and_upload(
        self, room_id: str, segment_id: str, lang: str, text: str
    ) -> tuple[str, str | None]:
        """Synthesize and immediately upload one language's MP3 without waiting for others."""
        try:
            audio = await self._tts_client.synthesize(text=text, lang=lang)
        except Exception as exc:
            logger.warning(
                "TTS synthesis failed for room=%s segment=%s lang=%s: %s",
                room_id,
                segment_id,
                lang,
                exc,
            )
            provider = "azure_speech" if lang in AZURE_TTS_LANGS else "aws_polly"
            with contextlib.suppress(Exception):
                await self._redis.hincrby(AI_ERROR_5XX_REDIS_KEY, provider, 1)
            return lang, None
        if audio is None:
            return lang, None
        url = await self._upload_audio(room_id, segment_id, lang, audio)
        return lang, url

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
