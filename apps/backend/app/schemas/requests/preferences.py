"""User Translation & UI Preferences Update Request Schema."""

from typing import Any

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator

# Supported AWS Transcribe Streaming source languages & Translate target languages.
SUPPORTED_LANGUAGES: frozenset[str] = frozenset(
    {
        "vi-VN",
        "en-US",
        "en-GB",
        "en-AU",
        "ja-JP",
        "ko-KR",
        "zh-CN",
        "zh-TW",
        "fr-FR",
        "de-DE",
        "es-ES",
        "es-US",
        "it-IT",
        "pt-BR",
        "th-TH",
        "id-ID",
        "ms-MY",
        "ru-RU",
        "ar-SA",
        "hi-IN",
    }
)

ALLOWED_PREFERENCE_KEYS: frozenset[str] = frozenset(
    {"vadSensitivity", "subtitleMode", "uiLanguage"}
)


class UpdatePreferencesRequest(BaseModel):
    """Payload for updating default translation languages & UI preferences."""

    default_source_lang: str | None = Field(
        default=None,
        validation_alias=AliasChoices("defaultSourceLang", "default_source_lang"),
    )
    default_target_langs: list[str] | None = Field(
        default=None,
        min_length=1,
        max_length=10,
        validation_alias=AliasChoices("defaultTargetLangs", "default_target_langs"),
    )
    preferences: dict[str, Any] | None = None

    model_config = ConfigDict(populate_by_name=True)

    @field_validator("default_source_lang")
    @classmethod
    def validate_source_lang(cls, v: str | None) -> str | None:
        if v is not None and v not in SUPPORTED_LANGUAGES:
            raise ValueError(f"Unsupported source language: {v}")
        return v

    @field_validator("default_target_langs")
    @classmethod
    def validate_target_langs(cls, v: list[str] | None) -> list[str] | None:
        if v is None:
            return None
        deduped = list(dict.fromkeys(v))
        if not deduped:
            raise ValueError("At least one target language is required")
        if len(deduped) > 10:
            raise ValueError("Maximum 10 target languages are allowed")
        unsupported = [lang for lang in deduped if lang not in SUPPORTED_LANGUAGES]
        if unsupported:
            raise ValueError(f"Unsupported target languages: {', '.join(unsupported)}")
        return deduped

    @field_validator("preferences")
    @classmethod
    def validate_preferences(cls, v: dict[str, Any] | None) -> dict[str, Any] | None:
        if v is None:
            return None
        unknown_keys = set(v.keys()) - ALLOWED_PREFERENCE_KEYS
        if unknown_keys:
            raise ValueError(f"Unsupported preference keys: {', '.join(sorted(unknown_keys))}")
        if "vadSensitivity" in v and v["vadSensitivity"] not in ("low", "medium", "high"):
            raise ValueError("vadSensitivity must be one of: low, medium, high")
        if "subtitleMode" in v and v["subtitleMode"] not in ("bilingual", "target_only"):
            raise ValueError("subtitleMode must be one of: bilingual, target_only")
        if "uiLanguage" in v and v["uiLanguage"] not in ("vi", "en"):
            raise ValueError("uiLanguage must be one of: vi, en")
        return v
