"""Unit tests for subtitle subscribe endpoint helpers (app.ws.v1.subscribe)."""

import pytest

from app.ws.v1.subscribe import _parse_json_object, _resolve_subscribe_lang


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


@pytest.mark.parametrize(
    ("raw_text", "expected"),
    [
        ('{"event": "CHANGE_LANG", "lang": "en-US"}', {"event": "CHANGE_LANG", "lang": "en-US"}),
        (None, None),
        ("", None),
        ("not json", None),
        ("[1, 2]", None),
        ('"PING"', None),
    ],
)
def test_parse_json_object_only_accepts_json_objects(
    raw_text: str | None, expected: dict[str, str] | None
) -> None:
    assert _parse_json_object(raw_text) == expected
