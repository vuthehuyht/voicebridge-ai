"""User Avatar Upload/Confirm Request Schemas."""

from typing import Literal

from pydantic import AliasChoices, BaseModel, ConfigDict, Field

MAX_AVATAR_SIZE_BYTES = 2_097_152  # 2 MB
ALLOWED_AVATAR_MIME_TYPES = Literal["image/jpeg", "image/png", "image/webp"]


class AvatarUploadUrlRequest(BaseModel):
    """Payload to request a presigned S3 upload URL for a user avatar."""

    file_name: str = Field(
        ...,
        min_length=1,
        max_length=255,
        validation_alias=AliasChoices("fileName", "file_name"),
    )
    file_type: ALLOWED_AVATAR_MIME_TYPES = Field(
        ...,
        validation_alias=AliasChoices("fileType", "file_type"),
    )
    file_size_bytes: int = Field(
        ...,
        gt=0,
        le=MAX_AVATAR_SIZE_BYTES,
        validation_alias=AliasChoices("fileSizeBytes", "file_size_bytes"),
    )

    model_config = ConfigDict(populate_by_name=True)


class AvatarConfirmRequest(BaseModel):
    """Payload to confirm an uploaded S3 avatar object and persist its CDN URL."""

    s3_key: str = Field(
        ...,
        min_length=1,
        max_length=512,
        validation_alias=AliasChoices("s3Key", "s3_key"),
    )

    model_config = ConfigDict(populate_by_name=True)
