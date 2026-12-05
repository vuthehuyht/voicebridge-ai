"""Authenticated User Profile, Preferences, Billing Info, Avatar & Security Endpoints."""

from email.parser import BytesParser
from email.policy import default as default_email_policy
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status

from app.api.cookies import clear_refresh_cookies, set_no_store_headers
from app.api.deps import (
    AccessTokenContext,
    get_access_token_context,
    get_current_user,
    get_user_service,
)
from app.core.exceptions import (
    AvatarFileSizeInvalidException,
    AvatarFileTypeInvalidException,
    InvalidMockUploadKeyException,
    MockStorageOnlyEndpointException,
)
from app.integrations.s3 import MockS3Client, get_s3_client
from app.models.user import User
from app.schemas.requests.avatar import (
    MAX_AVATAR_SIZE_BYTES,
    AvatarConfirmRequest,
    AvatarUploadUrlRequest,
)
from app.schemas.requests.billing_info import UpdateBillingInfoRequest
from app.schemas.requests.preferences import UpdatePreferencesRequest
from app.schemas.requests.profile import UpdateProfileRequest
from app.schemas.requests.security import ChangePasswordRequest, DeleteAccountRequest
from app.schemas.responses.user import (
    AvatarConfirmResponse,
    AvatarUploadUrlResponse,
    ChangePasswordResponse,
    UserMeResponse,
)
from app.services.user_service import MIME_TO_EXTENSION, UserService

router = APIRouter(prefix="/users", tags=["users"])


@router.get(
    "/me",
    response_model=UserMeResponse,
    status_code=status.HTTP_200_OK,
    summary="Get authenticated user's profile and wallet summary",
)
async def get_me(
    current_user: Annotated[User, Depends(get_current_user)],
    user_service: Annotated[UserService, Depends(get_user_service)],
) -> UserMeResponse:
    """Return profile, translation preferences, VAT billing info, and wallet balance."""
    return await user_service.get_me(current_user.id)


@router.patch(
    "/me/profile",
    response_model=UserMeResponse,
    status_code=status.HTTP_200_OK,
    summary="Update basic profile information",
)
async def update_profile(
    payload: UpdateProfileRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    user_service: Annotated[UserService, Depends(get_user_service)],
) -> UserMeResponse:
    """Partially update fullName, phoneNumber, timezone, and bio."""
    return await user_service.update_profile(current_user.id, payload)


@router.patch(
    "/me/preferences",
    response_model=UserMeResponse,
    status_code=status.HTTP_200_OK,
    summary="Update default translation languages and preferences",
)
async def update_preferences(
    payload: UpdatePreferencesRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    user_service: Annotated[UserService, Depends(get_user_service)],
) -> UserMeResponse:
    """Update defaultSourceLang, defaultTargetLangs, and UI/VAD preferences."""
    return await user_service.update_preferences(current_user.id, payload)


@router.put(
    "/me/billing-info",
    response_model=UserMeResponse,
    status_code=status.HTTP_200_OK,
    summary="Update company and VAT billing information",
)
async def update_billing_info(
    payload: UpdateBillingInfoRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    user_service: Annotated[UserService, Depends(get_user_service)],
) -> UserMeResponse:
    """Replace companyName, taxCode, and companyAddress used on VAT invoices."""
    return await user_service.update_billing_info(current_user.id, payload)


@router.post(
    "/me/avatar/upload-url",
    response_model=AvatarUploadUrlResponse,
    status_code=status.HTTP_200_OK,
    summary="Generate presigned S3 upload URL for avatar",
)
async def create_avatar_upload_url(
    payload: AvatarUploadUrlRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    user_service: Annotated[UserService, Depends(get_user_service)],
) -> AvatarUploadUrlResponse:
    """Return a time-limited S3 presigned POST policy for direct client-side avatar upload."""
    return await user_service.create_avatar_upload_url(current_user.id, payload)


@router.post(
    "/me/avatar/confirm",
    response_model=AvatarConfirmResponse,
    status_code=status.HTTP_200_OK,
    summary="Confirm uploaded avatar object and update profile CDN URL",
)
async def confirm_avatar(
    payload: AvatarConfirmRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    user_service: Annotated[UserService, Depends(get_user_service)],
) -> AvatarConfirmResponse:
    """Verify the avatar exists in S3 and persist its CDN URL on the user profile."""
    return await user_service.confirm_avatar(current_user.id, payload)


def _parse_mock_multipart_upload(raw_content_type: str, raw_body: bytes) -> tuple[bytes, str]:
    """Extract file bytes and declared Content-Type from a multipart/form-data body."""
    header = f"Content-Type: {raw_content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode("latin-1")
    msg = BytesParser(policy=default_email_policy).parsebytes(header + raw_body)
    file_bytes = b""
    file_ct = "application/octet-stream"
    field_ct: str | None = None
    for part in msg.iter_parts():
        name = part.get_param("name", header="content-disposition")
        if name == "Content-Type":
            val = part.get_content()
            if isinstance(val, str) and val.strip():
                field_ct = val.strip()
        elif name == "file":
            payload = part.get_payload(decode=True)
            if isinstance(payload, (bytes, bytearray)):
                file_bytes = bytes(payload)
            part_ct = part.get_content_type()
            if part_ct:
                file_ct = part_ct
    return file_bytes, field_ct or file_ct


@router.put(
    "/me/avatar/mock-upload/{s3_key:path}",
    status_code=status.HTTP_204_NO_CONTENT,
    include_in_schema=False,
)
@router.post(
    "/me/avatar/mock-upload/{s3_key:path}",
    status_code=status.HTTP_204_NO_CONTENT,
    include_in_schema=False,
)
async def mock_upload_avatar(
    s3_key: str,
    request: Request,
) -> Response:
    """Accept direct PUT or multipart POST uploads during local/test offline mode."""
    s3_client = get_s3_client()
    if not isinstance(s3_client, MockS3Client):
        raise MockStorageOnlyEndpointException()

    if not s3_key.startswith("avatars/") or ".." in s3_key or "\\" in s3_key:
        raise InvalidMockUploadKeyException()

    raw_body = await request.body()
    raw_ct = request.headers.get("content-type", "application/octet-stream")
    if raw_ct.lower().startswith("multipart/form-data"):
        body, content_type = _parse_mock_multipart_upload(raw_ct, raw_body)
    else:
        body, content_type = raw_body, raw_ct

    if not body or len(body) > MAX_AVATAR_SIZE_BYTES:
        raise AvatarFileSizeInvalidException()
    normalized_ct = content_type.split(";")[0].strip().lower()
    if normalized_ct not in MIME_TO_EXTENSION:
        raise AvatarFileTypeInvalidException()

    await s3_client.upload_bytes(s3_key=s3_key, data=body, content_type=normalized_ct)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/me/change-password",
    response_model=ChangePasswordResponse,
    status_code=status.HTTP_200_OK,
    summary="Change authenticated user's password",
)
async def change_password(
    payload: ChangePasswordRequest,
    response: Response,
    current_user: Annotated[User, Depends(get_current_user)],
    token_context: Annotated[AccessTokenContext, Depends(get_access_token_context)],
    user_service: Annotated[UserService, Depends(get_user_service)],
) -> ChangePasswordResponse:
    """Change the active user's password via Cognito and revoke all sessions."""
    result = await user_service.change_password(
        user_id=current_user.id,
        access_token=token_context.token,
        expires_at=token_context.expires_at,
        payload=payload,
    )
    set_no_store_headers(response)
    clear_refresh_cookies(response)
    return result


@router.delete(
    "/me",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Permanently delete account and anonymize personal data (GDPR/PDPA)",
)
async def delete_me(
    payload: DeleteAccountRequest,
    response: Response,
    current_user: Annotated[User, Depends(get_current_user)],
    token_context: Annotated[AccessTokenContext, Depends(get_access_token_context)],
    user_service: Annotated[UserService, Depends(get_user_service)],
) -> None:
    """Delete Cognito identity, revoke all sessions, anonymize PII, and clear auth cookies."""
    await user_service.delete_account(
        user_id=current_user.id,
        password=payload.password,
        access_token=token_context.token,
        expires_at=token_context.expires_at,
    )
    set_no_store_headers(response)
    clear_refresh_cookies(response)
