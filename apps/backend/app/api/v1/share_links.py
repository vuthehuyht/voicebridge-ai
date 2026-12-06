"""Transcript Share Link REST API Endpoints (Host CRUD + Public Read — FR-409)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, status

from app.api.client_ip import extract_client_ip
from app.api.deps import get_current_user, get_share_link_service
from app.models.user import User
from app.schemas.requests.share_link import CreateShareLinkRequest
from app.schemas.responses.room import (
    RoomTranscriptListResponse,
    TranscriptDownloadResponse,
    TranscriptExportFormat,
    TranscriptSegmentResponse,
)
from app.schemas.responses.share_link import (
    SharedTranscriptMetaResponse,
    ShareLinkCreatedResponse,
    ShareLinkItemResponse,
    ShareLinkListResponse,
)
from app.schemas.responses.summary import AiSummaryResponse
from app.services.share_link_service import ShareLinkService

router = APIRouter(tags=["Share Links"])


@router.post(
    "/rooms/{room_id}/share-links",
    response_model=ShareLinkCreatedResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a view-only transcript share link for an ended room",
)
async def create_share_link(
    room_id: str,
    payload: CreateShareLinkRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    share_link_service: Annotated[ShareLinkService, Depends(get_share_link_service)],
) -> ShareLinkCreatedResponse:
    """Create a view-only share link and return the raw URL once."""
    created = await share_link_service.create(
        current_user,
        room_id,
        expires_in_days=payload.expires_in_days,
        include_summary=payload.include_summary,
        allow_download=payload.allow_download,
    )
    link = created.link
    return ShareLinkCreatedResponse(
        id=link.id,
        url=created.url,
        token_hint=link.token_hint,
        include_summary=link.include_summary,
        allow_download=link.allow_download,
        expires_at=link.expires_at,
        created_at=link.created_at,
    )


@router.get(
    "/rooms/{room_id}/share-links",
    response_model=ShareLinkListResponse,
    summary="List transcript share links for a room",
)
async def list_share_links(
    room_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    share_link_service: Annotated[ShareLinkService, Depends(get_share_link_service)],
) -> ShareLinkListResponse:
    """List Host-created share links for a room without exposing raw tokens."""
    links = await share_link_service.list(current_user, room_id)
    return ShareLinkListResponse(
        items=[
            ShareLinkItemResponse(
                id=link.id,
                token_hint=link.token_hint,
                include_summary=link.include_summary,
                allow_download=link.allow_download,
                expires_at=link.expires_at,
                revoked_at=link.revoked_at,
                access_count=link.access_count,
                last_accessed_at=link.last_accessed_at,
                created_at=link.created_at,
            )
            for link in links
        ]
    )


@router.delete(
    "/rooms/{room_id}/share-links/{link_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Revoke a transcript share link",
)
async def revoke_share_link(
    room_id: str,
    link_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    share_link_service: Annotated[ShareLinkService, Depends(get_share_link_service)],
) -> None:
    """Idempotently revoke a share link (effective immediately)."""
    await share_link_service.revoke(current_user, room_id, link_id)


@router.get(
    "/shared/{token}",
    response_model=SharedTranscriptMetaResponse,
    summary="Fetch public metadata for a shared transcript",
)
async def get_shared_transcript_meta(
    token: str,
    request: Request,
    share_link_service: Annotated[ShareLinkService, Depends(get_share_link_service)],
) -> SharedTranscriptMetaResponse:
    """Resolve share token metadata and record page open best-effort."""
    await share_link_service.check_rate_limit(extract_client_ip(request) or "unknown")
    meta = await share_link_service.open_metadata(token)
    return SharedTranscriptMetaResponse(
        room_title=meta.room_title,
        source_lang=meta.source_lang,
        target_langs=meta.target_langs,
        started_at=meta.started_at,
        ended_at=meta.ended_at,
        total_duration_sec=meta.total_duration_sec,
        export_status=meta.export_status,
        summary_available=meta.summary_available,
        include_summary=meta.include_summary,
        allow_download=meta.allow_download,
        export_formats=meta.export_formats,
        link_expires_at=meta.link_expires_at,
    )


@router.get(
    "/shared/{token}/transcripts",
    response_model=RoomTranscriptListResponse,
    summary="Read transcript segments via a public share link",
)
async def get_shared_transcript_segments(
    token: str,
    request: Request,
    share_link_service: Annotated[ShareLinkService, Depends(get_share_link_service)],
    lang: Annotated[str | None, Query()] = None,
    after_seq: Annotated[int, Query(alias="afterSeq", ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=200)] = 200,
) -> RoomTranscriptListResponse:
    """Return transcript segments for the requested language without auth."""
    await share_link_service.check_rate_limit(extract_client_ip(request) or "unknown")
    room_id, resolved_lang, raw_segments = await share_link_service.list_segments(
        token, lang=lang, after_seq=after_seq, limit=limit
    )
    return RoomTranscriptListResponse(
        room_id=room_id,
        lang=resolved_lang,
        segments=[TranscriptSegmentResponse.model_validate(item) for item in raw_segments],
    )


@router.get(
    "/shared/{token}/summary",
    response_model=AiSummaryResponse,
    summary="Read cached AI summary via a public share link",
)
async def get_shared_summary(
    token: str,
    request: Request,
    share_link_service: Annotated[ShareLinkService, Depends(get_share_link_service)],
    lang: Annotated[str | None, Query()] = None,
) -> AiSummaryResponse:
    """Return cached AI summary without invoking Bedrock or charging Credits."""
    await share_link_service.check_rate_limit(extract_client_ip(request) or "unknown")
    doc = await share_link_service.read_summary(token, lang=lang)
    return AiSummaryResponse.model_validate(doc)


@router.get(
    "/shared/{token}/export",
    response_model=TranscriptDownloadResponse,
    summary="Download exported transcript via a public share link",
)
async def export_shared_transcript(
    token: str,
    request: Request,
    fmt: Annotated[TranscriptExportFormat, Query(alias="format")],
    share_link_service: Annotated[ShareLinkService, Depends(get_share_link_service)],
    lang: Annotated[str | None, Query()] = None,
) -> TranscriptDownloadResponse:
    """Return a presigned S3 URL when allowDownload is enabled for the link."""
    await share_link_service.check_rate_limit(extract_client_ip(request) or "unknown")
    return await share_link_service.create_download(token, fmt=fmt, lang=lang)
