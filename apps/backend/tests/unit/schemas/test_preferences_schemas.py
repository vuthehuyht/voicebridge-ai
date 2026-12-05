"""Unit tests for UpdatePreferencesRequest schema (app.schemas.requests.preferences)."""

import pytest
from pydantic import ValidationError

from app.schemas.requests.preferences import SUPPORTED_LANGUAGES, UpdatePreferencesRequest


def test_update_preferences_request_valid_and_deduplicates_targets() -> None:
    req = UpdatePreferencesRequest(
        defaultSourceLang="vi-VN",
        defaultTargetLangs=["en-US", "ja-JP", "en-US"],
        preferences={
            "vadSensitivity": "high",
            "subtitleMode": "bilingual",
            "uiLanguage": "vi",
        },
    )
    assert req.default_source_lang == "vi-VN"
    assert req.default_target_langs == ["en-US", "ja-JP"]
    assert req.preferences == {
        "vadSensitivity": "high",
        "subtitleMode": "bilingual",
        "uiLanguage": "vi",
    }


def test_update_preferences_request_rejects_invalid_languages_and_keys() -> None:
    assert "vi-VN" in SUPPORTED_LANGUAGES

    with pytest.raises(ValidationError):
        UpdatePreferencesRequest(defaultSourceLang="xx-YY")

    with pytest.raises(ValidationError):
        UpdatePreferencesRequest(defaultTargetLangs=[])

    with pytest.raises(ValidationError):
        UpdatePreferencesRequest(defaultTargetLangs=list(SUPPORTED_LANGUAGES)[:11])

    with pytest.raises(ValidationError):
        UpdatePreferencesRequest(defaultTargetLangs=["en-US", "xx-YY"])

    with pytest.raises(ValidationError):
        UpdatePreferencesRequest(preferences={"unknownKey": True})

    with pytest.raises(ValidationError):
        UpdatePreferencesRequest(preferences={"vadSensitivity": "extreme"})

    with pytest.raises(ValidationError):
        UpdatePreferencesRequest(preferences={"subtitleMode": "raw"})

    with pytest.raises(ValidationError):
        UpdatePreferencesRequest(preferences={"uiLanguage": "fr"})
