"""Unit tests for domain-specific room exceptions (app.core.exceptions.rooms)."""

from app.core.exceptions.rooms import (
    InsufficientCreditsToOpenRoomException,
    InsufficientCreditsToResumeException,
    InvalidPasscodeException,
    InvalidRoomStateTransitionException,
    ListenerLanguageNotEnabledException,
    ListenerNotAuthorizedForRoomException,
    OneOnOneModeLanguageLimitException,
    PasscodeRateLimitedException,
    PasscodeRequiredException,
    RoomAccessForbiddenException,
    RoomAlreadyEndedActionException,
    RoomAuthenticationRequiredException,
    RoomCapacityExceededException,
    RoomConfigLockedException,
    RoomCreationConflictException,
    RoomDurationLimitReachedException,
    RoomEndedException,
    RoomNotFoundException,
    RoomNotOwnedByHostException,
    TargetLanguageIncludesSourceException,
    TranscriptArchiveMissingException,
    TranscriptDeletedException,
    TranscriptDownloadNotAllowedException,
    TranscriptLanguageNotAvailableException,
    TranscriptNotFoundException,
    TranscriptNotReadyException,
    UnsupportedQrFormatException,
    WalletBalanceExhaustedException,
)


def test_transcript_archive_missing_exception() -> None:
    exc = TranscriptArchiveMissingException()
    assert exc.status_code == 503
    assert exc.error_code == "TRANSCRIPT_ARCHIVE_MISSING"


def test_transcript_download_and_retention_exceptions() -> None:
    assert TranscriptNotFoundException().status_code == 404
    assert TranscriptNotFoundException().error_code == "TRANSCRIPT_NOT_FOUND"

    not_ready = TranscriptNotReadyException(details={"transcriptStatus": "PENDING"})
    assert not_ready.status_code == 409
    assert not_ready.error_code == "TRANSCRIPT_NOT_READY"
    assert not_ready.details == {"transcriptStatus": "PENDING"}

    assert TranscriptDeletedException().status_code == 410
    assert TranscriptDeletedException().error_code == "TRANSCRIPT_DELETED"

    assert TranscriptDownloadNotAllowedException().status_code == 403
    assert TranscriptDownloadNotAllowedException().error_code == "TRANSCRIPT_DOWNLOAD_NOT_ALLOWED"

    assert TranscriptLanguageNotAvailableException().status_code == 400
    assert (
        TranscriptLanguageNotAvailableException().error_code == "TRANSCRIPT_LANGUAGE_NOT_AVAILABLE"
    )


def test_room_creation_conflict_matches_prior_conflict_exception() -> None:
    exc = RoomCreationConflictException()
    assert exc.status_code == 409
    assert exc.error_code == "ROOM_CREATION_CONFLICT"
    assert exc.message == "Could not allocate a unique room code. Please retry."


def test_room_creation_conflict_message_override() -> None:
    message = "Another room creation is already in progress. Please retry."
    exc = RoomCreationConflictException(message)
    assert exc.status_code == 409
    assert exc.message == message


def test_room_access_forbidden_matches_prior_forbidden_exception() -> None:
    exc = RoomAccessForbiddenException()
    assert exc.status_code == 403
    assert exc.error_code == "ROOM_ACCESS_FORBIDDEN"
    assert exc.message == "You do not have access to this room"


def test_listener_not_authorized_for_room_matches_prior_forbidden_exception() -> None:
    exc = ListenerNotAuthorizedForRoomException()
    assert exc.status_code == 403
    assert exc.error_code == "LISTENER_NOT_AUTHORIZED_FOR_ROOM"
    assert exc.message == "Ephemeral token is not authorized for this room"


def test_listener_not_authorized_for_room_message_override() -> None:
    exc = ListenerNotAuthorizedForRoomException("Ephemeral token does not match the target room")
    assert exc.status_code == 403
    assert exc.message == "Ephemeral token does not match the target room"


def test_room_authentication_required_matches_prior_unauthorized_exception() -> None:
    exc = RoomAuthenticationRequiredException()
    assert exc.status_code == 401
    assert exc.error_code == "ROOM_AUTHENTICATION_REQUIRED"
    assert exc.message == "Authentication required to inspect room details"


def test_unsupported_qr_format_matches_prior_bad_request_exception() -> None:
    exc = UnsupportedQrFormatException()
    assert exc.status_code == 400
    assert exc.error_code == "UNSUPPORTED_QR_FORMAT"
    assert exc.message == "Unsupported QR format; use 'svg' or 'png'"


def test_room_not_found_requires_explicit_message() -> None:
    exc = RoomNotFoundException("Room 'ABC123' not found")
    assert exc.status_code == 404
    assert exc.error_code == "ROOM_NOT_FOUND"
    assert exc.message == "Room 'ABC123' not found"


def test_room_ended_matches_prior_gone_exception() -> None:
    exc = RoomEndedException()
    assert exc.status_code == 410
    assert exc.error_code == "ROOM_ENDED"
    assert exc.message == "This translation room has already ended"


def test_passcode_required_matches_prior_unauthorized_exception() -> None:
    exc = PasscodeRequiredException()
    assert exc.status_code == 401
    assert exc.error_code == "PASSCODE_REQUIRED"
    assert exc.message == "Room passcode is required"
    assert exc.details == {"reason": "PASSCODE_REQUIRED"}


def test_invalid_passcode_matches_prior_unauthorized_exception() -> None:
    exc = InvalidPasscodeException()
    assert exc.status_code == 401
    assert exc.error_code == "INVALID_PASSCODE"
    assert exc.message == "Invalid room passcode"
    assert exc.details == {"reason": "INVALID_PASSCODE"}


def test_room_capacity_exceeded_matches_prior_too_many_requests_exception() -> None:
    exc = RoomCapacityExceededException(max_listeners=50)
    assert exc.status_code == 429
    assert exc.error_code == "ROOM_CAPACITY_EXCEEDED"
    assert exc.message == "Room has reached its maximum listener capacity"
    assert exc.details == {"maxListeners": 50}


def test_passcode_rate_limited_requires_explicit_message() -> None:
    exc = PasscodeRateLimitedException(
        "Too many invalid passcode attempts. Retry after 30 seconds.",
        details={"retryAfter": 30},
    )
    assert exc.status_code == 429
    assert exc.error_code == "PASSCODE_RATE_LIMITED"
    assert exc.details == {"retryAfter": 30}


def test_room_config_locked_matches_prior_conflict_exception() -> None:
    exc = RoomConfigLockedException()
    assert exc.status_code == 409
    assert exc.error_code == "ROOM_CONFIG_LOCKED"
    assert exc.message == "Room configuration is locked once the session has started"


def test_target_language_includes_source_matches_prior_bad_request_exception() -> None:
    exc = TargetLanguageIncludesSourceException()
    assert exc.status_code == 400
    assert exc.error_code == "TARGET_LANGUAGE_INCLUDES_SOURCE"
    assert exc.message == "Target languages must not include the source language"


def test_one_on_one_mode_language_limit_matches_prior_bad_request_exception() -> None:
    exc = OneOnOneModeLanguageLimitException()
    assert exc.status_code == 400
    assert exc.error_code == "ONE_ON_ONE_MODE_LANGUAGE_LIMIT"
    assert exc.message == "1_ON_1 mode supports exactly 1 target language"


def test_listener_language_not_enabled_requires_explicit_message() -> None:
    exc = ListenerLanguageNotEnabledException("Language 'fr-FR' is not enabled in this room")
    assert exc.status_code == 400
    assert exc.error_code == "LISTENER_LANGUAGE_NOT_ENABLED"
    assert exc.message == "Language 'fr-FR' is not enabled in this room"


def test_room_already_ended_action_matches_prior_bad_request_exception() -> None:
    exc = RoomAlreadyEndedActionException()
    assert exc.status_code == 400
    assert exc.error_code == "ROOM_ALREADY_ENDED_ACTION"
    assert exc.message == "Room has already ended"


def test_invalid_room_state_transition_requires_explicit_message() -> None:
    exc = InvalidRoomStateTransitionException(
        "Cannot START room from status 'ACTIVE'; expected 'IDLE'"
    )
    assert exc.status_code == 400
    assert exc.error_code == "INVALID_ROOM_STATE_TRANSITION"
    assert exc.message == "Cannot START room from status 'ACTIVE'; expected 'IDLE'"


def test_room_duration_limit_reached_requires_explicit_message() -> None:
    exc = RoomDurationLimitReachedException("Room reached the 60-minute limit for your plan")
    assert exc.status_code == 400
    assert exc.error_code == "ROOM_DURATION_LIMIT_REACHED"
    assert exc.message == "Room reached the 60-minute limit for your plan"


def test_room_not_owned_by_host_matches_prior_forbidden_exception() -> None:
    exc = RoomNotOwnedByHostException()
    assert exc.status_code == 403
    assert exc.error_code == "ROOM_NOT_OWNED_BY_HOST"
    assert exc.message == "Only the room host can perform this operation"


def test_wallet_balance_exhausted_matches_prior_payment_required_exception() -> None:
    exc = WalletBalanceExhaustedException()
    assert exc.status_code == 402
    assert exc.error_code == "WALLET_BALANCE_EXHAUSTED"
    assert exc.message == "Wallet balance is exhausted. Please top up credits before starting."


def test_insufficient_credits_to_resume_requires_explicit_message() -> None:
    exc = InsufficientCreditsToResumeException(
        "Insufficient credits to resume room. Need at least 5.00 Cr (5 min estimate), "
        "available 1.00 Cr.",
        details={"requiredCredits": "5.00", "availableCredits": "1.00"},
    )
    assert exc.status_code == 402
    assert exc.error_code == "INSUFFICIENT_CREDITS_TO_RESUME"
    assert exc.details == {"requiredCredits": "5.00", "availableCredits": "1.00"}


def test_insufficient_credits_to_open_room_requires_explicit_message() -> None:
    exc = InsufficientCreditsToOpenRoomException(
        "Insufficient credits to open room. Need at least 10.00 Cr (10 min estimate), "
        "available 1.00 Cr.",
        details={"requiredCredits": "10.00", "availableCredits": "1.00"},
    )
    assert exc.status_code == 402
    assert exc.error_code == "INSUFFICIENT_CREDITS_TO_OPEN_ROOM"
    assert exc.details == {"requiredCredits": "10.00", "availableCredits": "1.00"}
