"""Domain-specific exceptions for room creation, lifecycle, and listener join flows."""

from typing import Any

from app.core.exceptions.base import (
    BadRequestException,
    ConflictException,
    ForbiddenException,
    GoneException,
    NotFoundException,
    ServiceUnavailableException,
    TooManyRequestsException,
    UnauthorizedException,
)
from app.core.exceptions.billing import PaymentRequiredException


class RoomCreationConflictException(ConflictException):
    """Room creation could not complete due to a code collision or lock contention (HTTP 409)."""

    def __init__(
        self, message: str = "Could not allocate a unique room code. Please retry."
    ) -> None:
        super().__init__(message=message, error_code="ROOM_CREATION_CONFLICT")


class RoomAccessForbiddenException(ForbiddenException):
    """The caller is not the room's host and has no listener grant for it (HTTP 403)."""

    def __init__(self, message: str = "You do not have access to this room") -> None:
        super().__init__(message=message, error_code="ROOM_ACCESS_FORBIDDEN")


class ListenerNotAuthorizedForRoomException(ForbiddenException):
    """The ephemeral listener token does not match the room being accessed (HTTP 403)."""

    def __init__(
        self, message: str = "Ephemeral token is not authorized for this room"
    ) -> None:
        super().__init__(message=message, error_code="LISTENER_NOT_AUTHORIZED_FOR_ROOM")


class RoomAuthenticationRequiredException(UnauthorizedException):
    """Neither a host session nor a listener token was presented (HTTP 401)."""

    def __init__(
        self, message: str = "Authentication required to inspect room details"
    ) -> None:
        super().__init__(message=message, error_code="ROOM_AUTHENTICATION_REQUIRED")


class UnsupportedQrFormatException(BadRequestException):
    """The requested room QR code format is neither 'svg' nor 'png' (HTTP 400)."""

    def __init__(self, message: str = "Unsupported QR format; use 'svg' or 'png'") -> None:
        super().__init__(message=message, error_code="UNSUPPORTED_QR_FORMAT")


class RoomNotFoundException(NotFoundException):
    """No room exists for the given id or room code (HTTP 404)."""

    def __init__(self, message: str) -> None:
        super().__init__(message=message, error_code="ROOM_NOT_FOUND")


class RoomEndedException(GoneException):
    """The room has already ended and can no longer be joined (HTTP 410)."""

    def __init__(self, message: str = "This translation room has already ended") -> None:
        super().__init__(message=message, error_code="ROOM_ENDED")


class PasscodeRequiredException(UnauthorizedException):
    """The room requires a listener passcode that was not supplied (HTTP 401)."""

    def __init__(self, message: str = "Room passcode is required") -> None:
        super().__init__(
            message=message,
            details={"reason": "PASSCODE_REQUIRED"},
            error_code="PASSCODE_REQUIRED",
        )


class InvalidPasscodeException(UnauthorizedException):
    """The supplied listener passcode does not match the room's passcode (HTTP 401)."""

    def __init__(self, message: str = "Invalid room passcode") -> None:
        super().__init__(
            message=message,
            details={"reason": "INVALID_PASSCODE"},
            error_code="INVALID_PASSCODE",
        )


class RoomCapacityExceededException(TooManyRequestsException):
    """The room's listener capacity is already at its configured maximum (HTTP 429)."""

    def __init__(
        self,
        message: str = "Room has reached its maximum listener capacity",
        *,
        max_listeners: int,
    ) -> None:
        super().__init__(
            message=message,
            details={"maxListeners": max_listeners},
            error_code="ROOM_CAPACITY_EXCEEDED",
        )


class PasscodeRateLimitedException(TooManyRequestsException):
    """Too many invalid passcode attempts from this listener/IP recently (HTTP 429)."""

    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message=message, details=details, error_code="PASSCODE_RATE_LIMITED")


class RoomConfigLockedException(ConflictException):
    """Room configuration cannot change once the session has left the IDLE lobby (HTTP 409)."""

    def __init__(
        self, message: str = "Room configuration is locked once the session has started"
    ) -> None:
        super().__init__(message=message, error_code="ROOM_CONFIG_LOCKED")


class TargetLanguageIncludesSourceException(BadRequestException):
    """A target language list wrongly includes the room's own source language (HTTP 400)."""

    def __init__(
        self, message: str = "Target languages must not include the source language"
    ) -> None:
        super().__init__(message=message, error_code="TARGET_LANGUAGE_INCLUDES_SOURCE")


class OneOnOneModeLanguageLimitException(BadRequestException):
    """1-on-1 rooms support exactly one target language (HTTP 400)."""

    def __init__(
        self, message: str = "1_ON_1 mode supports exactly 1 target language"
    ) -> None:
        super().__init__(message=message, error_code="ONE_ON_ONE_MODE_LANGUAGE_LIMIT")


class ListenerLanguageNotEnabledException(BadRequestException):
    """The listener's requested language is not one of the room's enabled target languages."""

    def __init__(self, message: str) -> None:
        super().__init__(message=message, error_code="LISTENER_LANGUAGE_NOT_ENABLED")


class RoomAlreadyEndedActionException(BadRequestException):
    """A lifecycle action (START/PAUSE/RESUME/END_ROOM) was requested on an ended room."""

    def __init__(self, message: str = "Room has already ended") -> None:
        super().__init__(message=message, error_code="ROOM_ALREADY_ENDED_ACTION")


class InvalidRoomStateTransitionException(BadRequestException):
    """The requested lifecycle action does not apply to the room's current status."""

    def __init__(self, message: str) -> None:
        super().__init__(message=message, error_code="INVALID_ROOM_STATE_TRANSITION")


class RoomDurationLimitReachedException(BadRequestException):
    """The room has already used up its plan's maximum session duration."""

    def __init__(self, message: str) -> None:
        super().__init__(message=message, error_code="ROOM_DURATION_LIMIT_REACHED")


class RoomNotOwnedByHostException(ForbiddenException):
    """The authenticated host does not own the target room (HTTP 403)."""

    def __init__(
        self, message: str = "Only the room host can perform this operation"
    ) -> None:
        super().__init__(message=message, error_code="ROOM_NOT_OWNED_BY_HOST")


class WalletBalanceExhaustedException(PaymentRequiredException):
    """The host's wallet has no credits left to start a room (HTTP 402)."""

    def __init__(
        self,
        message: str = "Wallet balance is exhausted. Please top up credits before starting.",
    ) -> None:
        super().__init__(message=message, error_code="WALLET_BALANCE_EXHAUSTED")


class InsufficientCreditsToResumeException(PaymentRequiredException):
    """The host lacks the minimum estimated credits required to resume a paused room."""

    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(
            message=message,
            details=details,
            error_code="INSUFFICIENT_CREDITS_TO_RESUME",
        )


class InsufficientCreditsToOpenRoomException(PaymentRequiredException):
    """The host lacks the minimum estimated credits required to open a new room."""

    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(
            message=message,
            details=details,
            error_code="INSUFFICIENT_CREDITS_TO_OPEN_ROOM",
        )


class TranscriptArchiveMissingException(ServiceUnavailableException):
    """Expected transcript master archive is missing from S3 (HTTP 503)."""

    def __init__(
        self,
        message: str = "Transcript archive could not be found in storage",
    ) -> None:
        super().__init__(message=message, error_code="TRANSCRIPT_ARCHIVE_MISSING")


class TranscriptNotFoundException(NotFoundException):
    """The room has no transcript record yet (HTTP 404)."""

    def __init__(self, message: str = "Transcript not found for this room") -> None:
        super().__init__(message=message, error_code="TRANSCRIPT_NOT_FOUND")


class TranscriptNotReadyException(ConflictException):
    """The transcript export is still pending or failed (HTTP 409)."""

    def __init__(
        self,
        message: str = "Transcript export is not ready yet",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(
            message=message,
            details=details,
            error_code="TRANSCRIPT_NOT_READY",
        )


class TranscriptDeletedException(GoneException):
    """The transcript has been deleted or expired (HTTP 410)."""

    def __init__(
        self,
        message: str = "Transcript has been deleted or expired",
    ) -> None:
        super().__init__(message=message, error_code="TRANSCRIPT_DELETED")


class TranscriptDownloadNotAllowedException(ForbiddenException):
    """Listener transcript downloads are disabled for this room (HTTP 403)."""

    def __init__(
        self,
        message: str = "Transcript download is not enabled for listeners in this room",
    ) -> None:
        super().__init__(message=message, error_code="TRANSCRIPT_DOWNLOAD_NOT_ALLOWED")


class TranscriptLanguageNotAvailableException(BadRequestException):
    """The requested subtitle language is not enabled in this room (HTTP 400)."""

    def __init__(
        self,
        message: str = "Requested language is not available in this room",
    ) -> None:
        super().__init__(message=message, error_code="TRANSCRIPT_LANGUAGE_NOT_AVAILABLE")


class RoomNotEndedException(ConflictException):
    """Action requires the room to be in ENDED state (HTTP 409)."""

    def __init__(
        self,
        message: str = "Share links can only be created after the room has ended",
    ) -> None:
        super().__init__(message=message, error_code="ROOM_NOT_ENDED")
