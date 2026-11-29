"""Translate Integration: Amazon Translate Async MT.

Provides an async machine translation interface backed by `aioboto3` Amazon Translate
in deployed environments and an in-memory mock for local development and pytest runs.
"""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from typing import Any

import aioboto3

from app.core.config import get_settings

logger = logging.getLogger(__name__)

# Map BCP-47 room language codes to Amazon Translate ISO codes.
_TRANSLATE_LANGUAGE_MAP: dict[str, str] = {
    "en": "en",
    "en-us": "en",
    "en-gb": "en",
    "vi": "vi",
    "vi-vn": "vi",
    "ja": "ja",
    "ja-jp": "ja",
    "ko": "ko",
    "ko-kr": "ko",
    "zh": "zh",
    "zh-cn": "zh",
    "zh-tw": "zh-TW",
    "fr": "fr",
    "fr-fr": "fr",
    "de": "de",
    "de-de": "de",
    "es": "es",
    "es-es": "es",
    "th": "th",
    "th-th": "th",
    "id": "id",
    "id-id": "id",
}


def normalize_translate_language_code(language_code: str) -> str:
    """Normalize a room language code (e.g. 'vi-VN' -> 'vi', 'zh-TW' -> 'zh-TW')."""
    cleaned = language_code.strip()
    if not cleaned:
        return "en"
    lowered = cleaned.lower()
    if lowered in _TRANSLATE_LANGUAGE_MAP:
        return _TRANSLATE_LANGUAGE_MAP[lowered]
    if "-" in cleaned:
        prefix = lowered.split("-", 1)[0]
        return _TRANSLATE_LANGUAGE_MAP.get(prefix, prefix)
    return lowered


class TranslateClient(ABC):
    """Interface for asynchronous machine translation."""

    @abstractmethod
    async def translate_text(
        self,
        *,
        text: str,
        source_lang: str,
        target_lang: str,
        terminology_names: list[str] | None = None,
    ) -> str: ...


class AwsTranslateClient(TranslateClient):
    """Amazon Translate client powered by `aioboto3`."""

    def __init__(
        self,
        region: str,
        *,
        aws_access_key_id: str | None = None,
        aws_secret_access_key: str | None = None,
    ) -> None:
        self._region = region
        session_kwargs: dict[str, Any] = {}
        if aws_access_key_id and aws_secret_access_key:
            session_kwargs["aws_access_key_id"] = aws_access_key_id
            session_kwargs["aws_secret_access_key"] = aws_secret_access_key
        self._session = aioboto3.Session(**session_kwargs)

    async def translate_text(
        self,
        *,
        text: str,
        source_lang: str,
        target_lang: str,
        terminology_names: list[str] | None = None,
    ) -> str:
        src = normalize_translate_language_code(source_lang)
        tgt = normalize_translate_language_code(target_lang)
        if src == tgt or not text.strip():
            return text

        kwargs: dict[str, Any] = {
            "Text": text,
            "SourceLanguageCode": src,
            "TargetLanguageCode": tgt,
        }
        if terminology_names:
            kwargs["TerminologyNames"] = terminology_names

        async with self._session.client("translate", region_name=self._region) as client:
            response = await client.translate_text(**kwargs)
        return str(response.get("TranslatedText") or "")


class MockTranslateClient(TranslateClient):
    """In-memory offline mock for local development and pytest suites."""

    def __init__(self, *, raise_for_langs: set[str] | None = None) -> None:
        self.calls: list[dict[str, Any]] = []
        self.raise_for_langs: set[str] = set(raise_for_langs or set())

    async def translate_text(
        self,
        *,
        text: str,
        source_lang: str,
        target_lang: str,
        terminology_names: list[str] | None = None,
    ) -> str:
        self.calls.append(
            {
                "text": text,
                "source_lang": source_lang,
                "target_lang": target_lang,
                "terminology_names": terminology_names,
            }
        )
        if target_lang in self.raise_for_langs:
            raise RuntimeError(f"Simulated translate failure for {target_lang}")
        if not text.strip():
            return text
        return f"[{target_lang}] {text}"


_translate_instance: TranslateClient | None = None


def get_translate_client() -> TranslateClient:
    """Retrieve singleton TranslateClient (Mock in local/test, AWS in deployed envs)."""
    global _translate_instance
    if _translate_instance is None:
        settings = get_settings()
        if settings.env in {"local", "test"}:
            _translate_instance = MockTranslateClient()
        else:
            _translate_instance = AwsTranslateClient(
                region=settings.aws_region,
                aws_access_key_id=settings.aws_access_key_id,
                aws_secret_access_key=settings.aws_secret_access_key,
            )
    return _translate_instance


def set_translate_client(client: TranslateClient) -> None:
    """Explicitly override TranslateClient for test dependency injection."""
    global _translate_instance
    _translate_instance = client
