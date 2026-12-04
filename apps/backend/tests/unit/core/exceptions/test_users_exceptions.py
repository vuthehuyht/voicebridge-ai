"""Unit tests for domain-specific user exceptions (app.core.exceptions.users)."""

from app.core.exceptions.users import (
    AccountHasActiveRoomsException,
    AvatarFileSizeInvalidException,
    AvatarFileTypeInvalidException,
    AvatarKeyNotOwnedException,
    AvatarObjectMissingException,
    InvalidMockUploadKeyException,
    MockStorageOnlyEndpointException,
    UserNotFoundException,
    UserProfileNotFoundException,
)


def test_user_profile_not_found_matches_prior_not_found_exception() -> None:
    exc = UserProfileNotFoundException()
    assert exc.status_code == 404
    assert exc.error_code == "NOT_FOUND"
    assert exc.message == "User profile not found"


def test_user_not_found_matches_prior_not_found_exception() -> None:
    exc = UserNotFoundException()
    assert exc.status_code == 404
    assert exc.error_code == "NOT_FOUND"
    assert exc.message == "User not found"


def test_avatar_key_not_owned_matches_prior_forbidden_exception() -> None:
    exc = AvatarKeyNotOwnedException()
    assert exc.status_code == 403
    assert exc.error_code == "FORBIDDEN"
    assert exc.message == "Avatar key does not belong to the authenticated user"


def test_avatar_object_missing_matches_prior_bad_request_exception() -> None:
    exc = AvatarObjectMissingException()
    assert exc.status_code == 400
    assert exc.error_code == "BAD_REQUEST"
    assert exc.message == "Uploaded avatar object was not found in storage"


def test_account_has_active_rooms_matches_prior_conflict_exception() -> None:
    exc = AccountHasActiveRoomsException()
    assert exc.status_code == 409
    assert exc.error_code == "RESOURCE_CONFLICT"
    assert exc.message == (
        "Cannot delete account while you have active translation rooms. "
        "Please end all active rooms first."
    )


def test_mock_storage_only_endpoint_matches_prior_not_found_exception() -> None:
    exc = MockStorageOnlyEndpointException()
    assert exc.status_code == 404
    assert exc.message == "Endpoint is only available in local mock storage mode"


def test_invalid_mock_upload_key_matches_prior_forbidden_exception() -> None:
    exc = InvalidMockUploadKeyException()
    assert exc.status_code == 403
    assert exc.message == "Invalid mock upload key"


def test_avatar_file_size_invalid_matches_prior_bad_request_exception() -> None:
    exc = AvatarFileSizeInvalidException()
    assert exc.status_code == 400
    assert exc.message == "Avatar file must be between 1 byte and 2 MB"


def test_avatar_file_type_invalid_matches_prior_bad_request_exception() -> None:
    exc = AvatarFileTypeInvalidException()
    assert exc.status_code == 400
    assert exc.error_code == "BAD_REQUEST"
    assert exc.message == "Avatar file must be a JPEG, PNG, or WebP image"
