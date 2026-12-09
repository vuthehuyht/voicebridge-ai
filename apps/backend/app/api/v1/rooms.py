"""Rooms REST API Router: Lifecycle, QR Sharing, Guest Ephemeral Auth, Presence, and Hot-Config."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request, Response, status

from app.api.deps import (
    ListenerTokenContext,
    RoomActorContext,
    get_ai_summary_service,
    get_analytics_pdf_service,
    get_current_listener,
    get_current_user,
    get_room_actor,
    get_room_analytics_service,
    get_room_service,
)
from app.core.exceptions import ListenerNotAuthorizedForRoomException
from app.models.user import User
from app.schemas.requests.room import (
    CreateRoomRequest,
    HeartbeatRequest,
    JoinRoomRequest,
    RoomStateActionRequest,
    UpdateRoomLanguagesRequest,
    UpdateRoomPermissionsRequest,
)
from app.schemas.responses.analytics import RoomAnalyticsResponse
from app.schemas.responses.room import (
    HeartbeatResponse,
    JoinRoomResponse,
    RoomCheckResponse,
    RoomListResponse,
    RoomResponse,
    RoomTranscriptListResponse,
    TranscriptDownloadResponse,
    TranscriptExportFormat,
    TranscriptSegmentResponse,
)
from app.schemas.responses.summary import AiSummaryResponse
from app.services.ai_summary_service import AiSummaryService
from app.services.analytics_pdf_service import AnalyticsPdfService
from app.services.room_analytics_service import RoomAnalyticsService
from app.services.room_service import RoomService

router = APIRouter(prefix="/rooms", tags=["rooms"])


@router.post(
    "",
    response_model=RoomResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new translation room in IDLE Mic Check Lobby mode",
)
async def create_room(
    payload: CreateRoomRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    room_service: Annotated[RoomService, Depends(get_room_service)],
) -> RoomResponse:
    """Validate plan entitlements and >=10 min credit balance, then create an IDLE room."""
    return await room_service.create_room(current_user, payload)


@router.get(
    "",
    response_model=RoomListResponse,
    status_code=status.HTTP_200_OK,
    summary="List rooms created by the authenticated Host",
)
async def list_rooms(
    current_user: Annotated[User, Depends(get_current_user)],
    room_service: Annotated[RoomService, Depends(get_room_service)],
    room_status: Annotated[str | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> RoomListResponse:
    """Return paginated rooms owned by the Host with optional status filtering."""
    return await room_service.list_host_rooms(
        current_user,
        status=room_status,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/check/{room_code}",
    response_model=RoomCheckResponse,
    status_code=status.HTTP_200_OK,
    summary="Public pre-join room inspection by room code",
)
async def check_room_code(
    room_code: str,
    room_service: Annotated[RoomService, Depends(get_room_service)],
) -> RoomCheckResponse:
    """Inspect room title, passcode requirement, languages, and capacity before joining."""
    return await room_service.check_room_code(room_code)


@router.post(
    "/join",
    response_model=JoinRoomResponse,
    status_code=status.HTTP_200_OK,
    summary="Guest listener joins a room and receives a 4h subscribe-only Ephemeral JWT",
)
async def join_room(
    payload: JoinRoomRequest,
    request: Request,
    room_service: Annotated[RoomService, Depends(get_room_service)],
) -> JoinRoomResponse:
    """Authenticate room passcode, enforce maxListeners, and issue ephemeral listener JWT."""
    client_ip = request.client.host if request.client else "unknown"
    return await room_service.join_room(payload, client_ip=client_ip)


@router.get(
    "/{room_id}",
    response_model=RoomResponse,
    status_code=status.HTTP_200_OK,
    summary="Get room configuration, live listener count, and transcript status",
)
async def get_room(
    room_id: str,
    actor: Annotated[RoomActorContext, Depends(get_room_actor)],
    room_service: Annotated[RoomService, Depends(get_room_service)],
) -> RoomResponse:
    """Return room details to the owning Host or an authorized Listener."""
    return await room_service.get_room_detail(
        room_id,
        host_id=actor.host_id,
        listener_room_id=actor.listener_room_id,
    )


@router.get(
    "/{room_id}/qr",
    status_code=status.HTTP_200_OK,
    summary="Generate shareable QR code (SVG or PNG) for a room",
)
async def get_room_qr(
    room_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    room_service: Annotated[RoomService, Depends(get_room_service)],
    fmt: Annotated[str, Query(alias="format")] = "svg",
) -> Response:
    """Return a scannable SVG or PNG QR code pointing to the room's public join URL."""
    content, media_type = await room_service.generate_room_qr(current_user, room_id, fmt=fmt)
    return Response(
        content=content,
        media_type=media_type,
        headers={"Cache-Control": "private, max-age=300"},
    )


@router.post(
    "/{room_id}/heartbeat",
    response_model=HeartbeatResponse,
    status_code=status.HTTP_200_OK,
    summary="Refresh guest listener presence TTL (45s) and TTS demand count",
)
async def listener_heartbeat(
    room_id: str,
    payload: HeartbeatRequest,
    listener: Annotated[ListenerTokenContext, Depends(get_current_listener)],
    room_service: Annotated[RoomService, Depends(get_room_service)],
) -> HeartbeatResponse:
    """Keep listener presence alive and prune stale guests older than 45 seconds."""
    if listener.room_id != room_id:
        raise ListenerNotAuthorizedForRoomException(
            "Ephemeral token does not match the target room"
        )
    return await room_service.listener_heartbeat(
        room_id=room_id,
        listener_id=listener.listener_id,
        display_name=listener.display_name,
        default_lang=listener.preferred_lang,
        payload=payload,
    )


@router.patch(
    "/{room_id}/languages",
    response_model=RoomResponse,
    status_code=status.HTTP_200_OK,
    summary="Update target languages (only while the room is IDLE; 409 once started)",
)
async def update_room_languages(
    room_id: str,
    payload: UpdateRoomLanguagesRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    room_service: Annotated[RoomService, Depends(get_room_service)],
) -> RoomResponse:
    """Change target languages in the IDLE lobby and broadcast CONFIG_UPDATED."""
    return await room_service.update_languages(current_user, room_id, payload)


@router.patch(
    "/{room_id}/permissions",
    response_model=RoomResponse,
    status_code=status.HTTP_200_OK,
    summary="Update listener permissions (only while the room is IDLE; 409 once started)",
)
async def update_room_permissions(
    room_id: str,
    payload: UpdateRoomPermissionsRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    room_service: Annotated[RoomService, Depends(get_room_service)],
) -> RoomResponse:
    """Toggle allowListenerDownload in the IDLE lobby and broadcast CONFIG_UPDATED."""
    return await room_service.update_permissions(current_user, room_id, payload)


@router.post(
    "/{room_id}/state",
    response_model=RoomResponse,
    status_code=status.HTTP_200_OK,
    summary="Transition room state (START, PAUSE, RESUME, END_ROOM)",
)
async def transition_room_state(
    room_id: str,
    payload: RoomStateActionRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    room_service: Annotated[RoomService, Depends(get_room_service)],
) -> RoomResponse:
    """Execute strict room lifecycle state transitions and broadcast updates."""
    return await room_service.transition_state(current_user, room_id, payload)


@router.get(
    "/{room_id}/transcripts",
    response_model=RoomTranscriptListResponse,
    status_code=status.HTTP_200_OK,
    summary="Fetch Final live transcript segments for late joiners or F5 reload (FR-402)",
)
async def list_room_transcripts(
    room_id: str,
    actor: Annotated[RoomActorContext, Depends(get_room_actor)],
    room_service: Annotated[RoomService, Depends(get_room_service)],
    lang: str | None = None,
    after_seq: Annotated[int, Query(alias="afterSeq", ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=500)] = 200,
) -> RoomTranscriptListResponse:
    """Return buffered Final segments from Redis (live/pending) or S3 (after export)."""
    resolved_lang, raw_segments = await room_service.list_transcript_segments(
        room_id,
        host_id=actor.host_id,
        listener_room_id=actor.listener_room_id,
        lang=lang,
        after_seq=after_seq,
        limit=limit,
    )
    segments = [TranscriptSegmentResponse.model_validate(item) for item in raw_segments]
    return RoomTranscriptListResponse(room_id=room_id, lang=resolved_lang, segments=segments)


@router.get(
    "/{room_id}/transcripts/export",
    response_model=TranscriptDownloadResponse,
    status_code=status.HTTP_200_OK,
    summary="Generate presigned S3 download URL for exported transcript (FR-406)",
)
async def export_room_transcript(
    room_id: str,
    actor: Annotated[RoomActorContext, Depends(get_room_actor)],
    room_service: Annotated[RoomService, Depends(get_room_service)],
    fmt: Annotated[TranscriptExportFormat, Query(alias="format")],
    lang: str | None = None,
) -> TranscriptDownloadResponse:
    """Return a 3600s presigned download URL for the requested transcript format."""
    return await room_service.create_transcript_download(
        room_id,
        host_id=actor.host_id,
        listener_room_id=actor.listener_room_id,
        fmt=fmt,
        lang=lang,
    )


@router.delete(
    "/{room_id}/transcripts",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete exported transcripts and AI summary from S3 (FR-107 GDPR/PDPA)",
)
async def delete_room_transcripts(
    room_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    room_service: Annotated[RoomService, Depends(get_room_service)],
) -> Response:
    """Host-only endpoint to permanently delete transcript artifacts and mark DELETED."""
    await room_service.delete_transcript(current_user, room_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{room_id}/summary",
    response_model=AiSummaryResponse,
    status_code=status.HTTP_200_OK,
    summary="Generate or return cached AI meeting summary (Host only, FR-407)",
)
async def generate_room_summary(
    room_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    summary_service: Annotated[AiSummaryService, Depends(get_ai_summary_service)],
) -> AiSummaryResponse:
    """Generate an AI summary via Bedrock once (charged in Credits) or return cached READY."""
    result = await summary_service.generate(current_user, room_id)
    return AiSummaryResponse.model_validate({**result.document, "cached": result.cached})


@router.get(
    "/{room_id}/summary",
    response_model=AiSummaryResponse,
    status_code=status.HTTP_200_OK,
    summary="Read a previously generated AI meeting summary (FR-407)",
)
async def get_room_summary(
    room_id: str,
    actor: Annotated[RoomActorContext, Depends(get_room_actor)],
    summary_service: Annotated[AiSummaryService, Depends(get_ai_summary_service)],
    lang: str | None = None,
) -> AiSummaryResponse:
    """Return the stored AI summary (Host or authorized Listener) without calling Bedrock."""
    doc = await summary_service.read(
        room_id,
        host_id=actor.host_id,
        listener_room_id=actor.listener_room_id,
        lang=lang,
    )
    return AiSummaryResponse.model_validate({**doc, "cached": True})


@router.get(
    "/{room_id}/analytics",
    response_model=RoomAnalyticsResponse,
    status_code=status.HTTP_200_OK,
    summary="Get session analytics and tier-gated CSV/PDF exports (Host only, FR-408)",
)
async def get_room_analytics(
    room_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    analytics_service: Annotated[RoomAnalyticsService, Depends(get_room_analytics_service)],
    pdf_service: Annotated[AnalyticsPdfService, Depends(get_analytics_pdf_service)],
    output_format: Annotated[Literal["json", "csv", "pdf"], Query(alias="format")] = "json",
) -> RoomAnalyticsResponse | Response:
    """Return session analytics JSON or downloadable CSV (BUSINESS+) / PDF (ENTERPRISE)."""
    if output_format == "csv":
        csv_bytes, filename = await analytics_service.export_analytics_csv(current_user.id, room_id)
        return Response(
            content=csv_bytes,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if output_format == "pdf":
        pdf_bytes, filename = await analytics_service.export_analytics_pdf(
            current_user.id, room_id, pdf_service=pdf_service
        )
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    return await analytics_service.get_room_analytics(current_user.id, room_id)
