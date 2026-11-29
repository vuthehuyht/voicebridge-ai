"""TTS Integration: Multi-Provider Neural Text-to-Speech (FR-305).

Routes synthesis to Amazon Polly Neural for most languages and to Azure AI Speech
Neural (`southeastasia`) for Vietnamese, Thai and Indonesian, with an in-memory
offline mock for local development and pytest runs. Any provider error degrades to
`None` (never raises) so callers can fall back to Text-only at `0 Cr`.
"""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from typing import Any
from xml.sax.saxutils import escape

import aioboto3
import httpx
from botocore.config import Config

from app.core.config import get_settings

_POLLY_BOTO_CONFIG = Config(connect_timeout=5, read_timeout=8)
# Amazon Polly rejects a SynthesizeSpeech request whose Text exceeds 3000 characters.
_POLLY_MAX_TEXT_LENGTH = 3000

logger = logging.getLogger(__name__)

# Languages synthesized via Azure AI Speech instead of Amazon Polly.
_AZURE_LANGUAGES: frozenset[str] = frozenset({"vi-VN", "th-TH", "id-ID"})

# Amazon Polly voice + engine per language (Polly has no Neural engine for
# Russian/Arabic as of this writing, so those two use Standard).
_POLLY_VOICE_MAP: dict[str, tuple[str, str]] = {
    "en-US": ("Joanna", "neural"),
    "en-GB": ("Amy", "neural"),
    "ja-JP": ("Takumi", "neural"),
    "ko-KR": ("Seoyeon", "neural"),
    "zh-CN": ("Zhiyu", "neural"),
    "fr-FR": ("Lea", "neural"),
    "de-DE": ("Vicki", "neural"),
    "es-ES": ("Lucia", "neural"),
    "pt-BR": ("Camila", "neural"),
    "ru-RU": ("Tatyana", "standard"),
    "ar-SA": ("Zeina", "standard"),
}

# Azure AI Speech Neural voice per language.
_AZURE_VOICE_MAP: dict[str, str] = {
    "vi-VN": "vi-VN-HoaiMyNeural",
    "th-TH": "th-TH-PremwadeeNeural",
    "id-ID": "id-ID-GadisNeural",
}


class TTSClient(ABC):
    """Interface for asynchronous text-to-speech synthesis."""

    @abstractmethod
    async def synthesize(self, *, text: str, lang: str) -> bytes | None: ...


class PollyTTSClient(TTSClient):
    """Amazon Polly Neural client powered by `aioboto3`."""

    def __init__(
        self,
        region: str,
        aws_access_key_id: str | None = None,
        aws_secret_access_key: str | None = None,
    ) -> None:
        self._region = region
        session_kwargs: dict[str, Any] = {}
        if aws_access_key_id and aws_secret_access_key:
            session_kwargs["aws_access_key_id"] = aws_access_key_id
            session_kwargs["aws_secret_access_key"] = aws_secret_access_key
        self._session = aioboto3.Session(**session_kwargs)

    async def synthesize(self, *, text: str, lang: str) -> bytes | None:
        voice = _POLLY_VOICE_MAP.get(lang)
        if voice is None:
            logger.warning("No Polly voice configured for language %s", lang)
            return None
        voice_id, engine = voice
        if len(text) > _POLLY_MAX_TEXT_LENGTH:
            logger.warning(
                "Polly text for lang=%s exceeds %d chars; truncating",
                lang,
                _POLLY_MAX_TEXT_LENGTH,
            )
            text = text[:_POLLY_MAX_TEXT_LENGTH]
        try:
            async with self._session.client(
                "polly", region_name=self._region, config=_POLLY_BOTO_CONFIG
            ) as client:
                response = await client.synthesize_speech(
                    Text=text,
                    VoiceId=voice_id,
                    Engine=engine,
                    OutputFormat="mp3",
                    SampleRate="24000",
                )
                return bytes(await response["AudioStream"].read())
        except Exception:
            logger.warning("Polly synthesis failed for lang=%s", lang, exc_info=True)
            return None


class AzureSpeechTTSClient(TTSClient):
    """Azure AI Speech Neural client via REST (`httpx.AsyncClient`)."""

    def __init__(self, api_key: str, region: str, endpoint: str) -> None:
        self._api_key = api_key
        self._region = region
        self._endpoint = endpoint.rstrip("/")

    async def synthesize(self, *, text: str, lang: str) -> bytes | None:
        if not self._api_key or not self._endpoint:
            logger.warning(
                "Azure Speech not configured (missing key/endpoint); skipping synthesis for %s",
                lang,
            )
            return None
        voice = _AZURE_VOICE_MAP.get(lang)
        if voice is None:
            logger.warning("No Azure Speech voice configured for language %s", lang)
            return None
        ssml = (
            f"<speak version='1.0' xml:lang='{lang}'>"
            f"<voice name='{voice}'>{escape(text)}</voice>"
            "</speak>"
        )
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.post(
                    f"{self._endpoint}/cognitiveservices/v1",
                    content=ssml.encode("utf-8"),
                    headers={
                        "Ocp-Apim-Subscription-Key": self._api_key,
                        "Content-Type": "application/ssml+xml",
                        "X-Microsoft-OutputFormat": "audio-24khz-48kbitrate-mono-mp3",
                    },
                )
            if response.status_code != 200:
                logger.warning(
                    "Azure Speech synthesis failed for lang=%s: status=%d",
                    lang,
                    response.status_code,
                )
                return None
            return response.content
        except httpx.HTTPError:
            logger.warning("Azure Speech synthesis failed for lang=%s", lang, exc_info=True)
            return None


class MultiProviderTTSClient(TTSClient):
    """Routes synthesis to Azure Speech (`vi-VN`/`th-TH`/`id-ID`) or Polly (rest)."""

    def __init__(self, *, polly_client: TTSClient, azure_client: TTSClient) -> None:
        self._polly_client = polly_client
        self._azure_client = azure_client

    async def synthesize(self, *, text: str, lang: str) -> bytes | None:
        client = self._azure_client if lang in _AZURE_LANGUAGES else self._polly_client
        return await client.synthesize(text=text, lang=lang)


class MockTTSClient(TTSClient):
    """In-memory offline mock for local development and pytest suites."""

    def __init__(self, *, raise_for_langs: set[str] | None = None) -> None:
        self.calls: list[dict[str, str]] = []
        self.raise_for_langs: set[str] = set(raise_for_langs or set())

    async def synthesize(self, *, text: str, lang: str) -> bytes | None:
        self.calls.append({"text": text, "lang": lang})
        if lang in self.raise_for_langs:
            raise RuntimeError(f"Simulated TTS failure for {lang}")
        return f"mock-audio:{lang}:{text}".encode()


_tts_instance: TTSClient | None = None


def get_tts_client() -> TTSClient:
    """Retrieve singleton TTSClient (Mock in local/test, multi-provider in deployed envs)."""
    global _tts_instance
    if _tts_instance is None:
        settings = get_settings()
        if settings.env in {"local", "test"}:
            _tts_instance = MockTTSClient()
        else:
            _tts_instance = MultiProviderTTSClient(
                polly_client=PollyTTSClient(
                    region=settings.aws_region,
                    aws_access_key_id=settings.aws_access_key_id,
                    aws_secret_access_key=settings.aws_secret_access_key,
                ),
                azure_client=AzureSpeechTTSClient(
                    api_key=settings.azure_speech_key or "",
                    region=settings.azure_speech_region or "",
                    endpoint=settings.azure_speech_endpoint or "",
                ),
            )
    return _tts_instance


def set_tts_client(client: TTSClient) -> None:
    """Explicitly override TTSClient for test dependency injection."""
    global _tts_instance
    _tts_instance = client
