"""Unit tests for AI summary domain exceptions."""

import pytest


@pytest.mark.parametrize(
    ("name", "expected_status", "expected_code"),
    [
        ("SummaryNotFoundException", 404, "SUMMARY_NOT_FOUND"),
        ("SummaryInProgressException", 409, "SUMMARY_IN_PROGRESS"),
        ("SummaryTranscriptEmptyException", 409, "SUMMARY_TRANSCRIPT_EMPTY"),
        ("SummaryLanguageNotAvailableException", 400, "SUMMARY_LANGUAGE_NOT_AVAILABLE"),
        ("SummaryGenerationFailedException", 502, "SUMMARY_GENERATION_FAILED"),
    ],
)
def test_summary_exceptions_status_and_codes(
    name: str,
    expected_status: int,
    expected_code: str,
) -> None:
    import app.core.exceptions as exceptions_pkg

    exc_cls = getattr(exceptions_pkg, name)
    exc = exc_cls()
    assert exc.status_code == expected_status
    assert exc.error_code == expected_code
    assert exc.message

    custom = exc_cls("custom detail")
    assert custom.message == "custom detail"
