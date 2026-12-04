"""Domain-specific exceptions for the authenticated user's profile, avatar, and account."""

from app.core.exceptions.base import (
    BadRequestException,
    ConflictException,
    ForbiddenException,
    NotFoundException,
    ServiceUnavailableException,
)


class UserProfileNotFoundException(NotFoundException):
    """The user has no profile row (HTTP 404)."""

    def __init__(self, message: str = "User profile not found") -> None:
        super().__init__(message=message, error_code="USER_PROFILE_NOT_FOUND")


class UserNotFoundException(NotFoundException):
    """No user exists for the given id (HTTP 404)."""

    def __init__(self, message: str = "User not found") -> None:
        super().__init__(message=message, error_code="USER_NOT_FOUND")


class AvatarKeyNotOwnedException(ForbiddenException):
    """The confirmed S3 avatar key does not belong to the authenticated user (HTTP 403)."""

    def __init__(
        self, message: str = "Avatar key does not belong to the authenticated user"
    ) -> None:
        super().__init__(message=message, error_code="AVATAR_KEY_NOT_OWNED")


class AvatarObjectMissingException(BadRequestException):
    """The client confirmed an avatar upload that is not actually present in S3 (HTTP 400)."""

    def __init__(
        self, message: str = "Uploaded avatar object was not found in storage"
    ) -> None:
        super().__init__(message=message, error_code="AVATAR_OBJECT_MISSING")


class AccountHasActiveRoomsException(ConflictException):
    """The account cannot be deleted while it still owns active rooms (HTTP 409)."""

    def __init__(
        self,
        message: str = (
            "Cannot delete account while you have active translation rooms. "
            "Please end all active rooms first."
        ),
    ) -> None:
        super().__init__(message=message, error_code="ACCOUNT_HAS_ACTIVE_ROOMS")


class AccountDeletionSubscriptionCancelFailedException(ServiceUnavailableException):
    """The paid Stripe subscription could not be cancelled, so the account was kept (HTTP 503)."""

    def __init__(
        self,
        message: str = (
            "Could not cancel your paid subscription, so your account was not deleted. "
            "Please try again shortly."
        ),
    ) -> None:
        super().__init__(
            message=message,
            error_code="ACCOUNT_DELETION_SUBSCRIPTION_CANCEL_FAILED",
        )


class MockStorageOnlyEndpointException(NotFoundException):
    """The mock-upload endpoint was called outside local mock storage mode (HTTP 404)."""

    def __init__(
        self, message: str = "Endpoint is only available in local mock storage mode"
    ) -> None:
        super().__init__(message=message, error_code="MOCK_STORAGE_ONLY_ENDPOINT")


class InvalidMockUploadKeyException(ForbiddenException):
    """The local mock-storage upload key does not match the expected signed value (HTTP 403)."""

    def __init__(self, message: str = "Invalid mock upload key") -> None:
        super().__init__(message=message, error_code="INVALID_MOCK_UPLOAD_KEY")


class AvatarFileSizeInvalidException(BadRequestException):
    """The uploaded avatar file is empty or exceeds the 2 MB limit (HTTP 400)."""

    def __init__(self, message: str = "Avatar file must be between 1 byte and 2 MB") -> None:
        super().__init__(message=message, error_code="AVATAR_FILE_SIZE_INVALID")


class AvatarFileTypeInvalidException(BadRequestException):
    """The uploaded avatar content type is not an allowed image MIME type (HTTP 400)."""

    def __init__(
        self, message: str = "Avatar file must be a JPEG, PNG, or WebP image"
    ) -> None:
        super().__init__(message=message, error_code="AVATAR_FILE_TYPE_INVALID")
