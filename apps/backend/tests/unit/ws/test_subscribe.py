"""Unit tests for subtitle subscribe endpoint helpers (app.ws.v1.subscribe)."""

import pytest

from app.ws.v1.subscribe import _resolve_subscribe_lang


@pytest.mark.parametrize(
    ("preferred", "requested", "expected"),
    [
        (None, None, "en"),
        ("ja", None, "ja"),
        ("ja", "en", "en"),
        ("fr", None, "en"),
        (None, "fr", "en"),
    ],
)
def test_resolve_subscribe_lang_prefers_valid_request_then_token_then_first_target(
    preferred: str | None, requested: str | None, expected: str
) -> None:
    lang, allowed = _resolve_subscribe_lang("vi", ["en", "ja"], preferred, requested)

    assert lang == expected
    assert allowed == {"en", "ja"}


def test_resolve_subscribe_lang_uses_source_language_when_room_has_no_targets() -> None:
    assert _resolve_subscribe_lang("vi", [], None, "en") == ("vi", {"vi"})
