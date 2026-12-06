"""Domain-specific exceptions for on-demand AI meeting summary flows."""

from app.core.exceptions.base import (
    BadGatewayException,
    BadRequestException,
    ConflictException,
    NotFoundException,
)


class SummaryNotFoundException(NotFoundException):
    """AI summary has not been generated yet or is no longer available (HTTP 404)."""

    def __init__(self, message: str = "AI summary not found for this room") -> None:
        super().__init__(message=message, error_code="SUMMARY_NOT_FOUND")


class SummaryInProgressException(ConflictException):
    """Another AI summary generation request is already running (HTTP 409)."""

    def __init__(
        self, message: str = "AI summary generation is already in progress"
    ) -> None:
        super().__init__(message=message, error_code="SUMMARY_IN_PROGRESS")


class SummaryTranscriptEmptyException(ConflictException):
    """Transcript contains no segments to summarize (HTTP 409)."""

    def __init__(
        self, message: str = "Transcript is empty and cannot be summarized"
    ) -> None:
        super().__init__(message=message, error_code="SUMMARY_TRANSCRIPT_EMPTY")


class SummaryLanguageNotAvailableException(BadRequestException):
    """Requested summary language is not present in this summary (HTTP 400)."""

    def __init__(
        self, message: str = "Requested language is not available in this summary"
    ) -> None:
        super().__init__(message=message, error_code="SUMMARY_LANGUAGE_NOT_AVAILABLE")


class SummaryGenerationFailedException(BadGatewayException):
    """Bedrock, Translate, or S3 failed while generating the AI summary (HTTP 502)."""

    def __init__(
        self, message: str = "Failed to generate AI meeting summary"
    ) -> None:
        super().__init__(message=message, error_code="SUMMARY_GENERATION_FAILED")
