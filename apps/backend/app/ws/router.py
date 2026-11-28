"""FastAPI WebSocket Router for Binary Audio Ingest (/ws/v1/rooms/{roomId}/ingest)."""

import logging
import uuid
from typing import Annotated

import redis.asyncio as aioredis
from fastapi import APIRouter, Depends, Query, WebSocket
from redis.exceptions import RedisError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.deps import authenticate_ws_host, get_binary_redis, get_redis
from app.core.config import get_settings
from app.core.db import get_session_factory
from app.core.exceptions import (
    ForbiddenException,
    ServiceUnavailableException,
    UnauthorizedException,
)
from app.repositories.plan_repository import PlanRepository
from app.repositories.room_repository import RoomRepository
from app.repositories.user_repository import UserRepository
from app.repositories.wallet_repository import WalletRepository
from app.schemas.requests.room import RoomStateActionRequest
from app.services.entitlement_guard import EntitlementGuard
from app.services.room_service import RoomService
from app.ws.audio_ingest import AudioIngestService, AudioIngestSession

logger = logging.getLogger(__name__)

router = APIRouter(tags=["WebSocket Audio Ingest"])

WS_CLOSE_UNAUTHORIZED = 4401
WS_CLOSE_FORBIDDEN = 4403
WS_CLOSE_NOT_FOUND = 4404
WS_CLOSE_CONFLICT = 4409
WS_CLOSE_SERVICE_UNAVAILABLE = 4503


def _extract_bearer_token(websocket: WebSocket, query_token: str | None) -> str | None:
    if query_token and query_token.strip():
        return query_token.strip()
    auth_header = websocket.headers.get("authorization")
    if auth_header and auth_header.startswith("Bearer "):
        return auth_header.split(" ", 1)[1].strip()
    return None


async def _reject_with_close_code(websocket: WebSocket, code: int, reason: str) -> None:
    """Accept and immediately close with a custom 4xxx code so browsers receive it cleanly."""
    await websocket.accept()
    await websocket.close(code=code, reason=reason)


def get_ws_session_factory() -> async_sessionmaker[AsyncSession]:
    """Dependency returning the async session factory for short-lived WS DB operations."""
    return get_session_factory()


@router.websocket("/ws/v1/rooms/{room_id}/ingest")
async def websocket_audio_ingest(
    websocket: WebSocket,
    room_id: str,
    redis_client: Annotated[aioredis.Redis, Depends(get_redis)],
    binary_redis_client: Annotated[aioredis.Redis, Depends(get_binary_redis)],
    session_factory: Annotated[
        async_sessionmaker[AsyncSession], Depends(get_ws_session_factory)
    ],
    token: Annotated[str | None, Query()] = None,
    last_committed_seq: Annotated[int, Query(alias="lastCommittedSeq", ge=0)] = 0,
) -> None:
    """Authenticate Host/Speaker and stream 16-byte binary PCM frames into Redis Stream."""
    resolved_token = _extract_bearer_token(websocket, token)

    # Open a short-lived DB session strictly for handshake auth & room validation so a long
    # WebSocket session never holds a PostgreSQL connection from the pool.
    async with session_factory() as db:
        user_repo = UserRepository(session=db)
        room_repo = RoomRepository(session=db)
        try:
            host_user = await authenticate_ws_host(
                token=resolved_token,
                redis_client=redis_client,
                user_repo=user_repo,
            )
        except UnauthorizedException:
            await _reject_with_close_code(websocket, WS_CLOSE_UNAUTHORIZED, "Unauthorized")
            return
        except ForbiddenException:
            await _reject_with_close_code(websocket, WS_CLOSE_FORBIDDEN, "Account suspended")
            return
        except ServiceUnavailableException:
            await _reject_with_close_code(
                websocket,
                WS_CLOSE_SERVICE_UNAVAILABLE,
                "Auth state unavailable",
            )
            return

        room = await room_repo.get_by_id(room_id)
        if room is None:
            await _reject_with_close_code(websocket, WS_CLOSE_NOT_FOUND, "Room not found")
            return
        if room.host_id != host_user.id:
            await _reject_with_close_code(websocket, WS_CLOSE_FORBIDDEN, "Forbidden")
            return
        if room.status != "ACTIVE":
            await _reject_with_close_code(
                websocket,
                WS_CLOSE_CONFLICT,
                f"Room must be ACTIVE to ingest audio (current: {room.status})",
            )
            return

    settings = get_settings().audio_ingest
    ingest_service = AudioIngestService(
        redis_client=redis_client,
        binary_redis_client=binary_redis_client,
        stream_maxlen=settings.stream_maxlen,
        state_ttl_seconds=settings.state_ttl_seconds,
    )

    owner_id = uuid.uuid4().hex
    try:
        acquired = await ingest_service.acquire_owner_lock(room_id, owner_id)
        if not acquired:
            await _reject_with_close_code(
                websocket,
                WS_CLOSE_CONFLICT,
                "Another active speaker connection is already streaming for this room",
            )
            return

        initial_state = await ingest_service.read_state(
            room_id,
            client_last_committed_seq=last_committed_seq,
        )
    except RedisError:
        await ingest_service.release_owner_lock(room_id, owner_id)
        await _reject_with_close_code(
            websocket,
            WS_CLOSE_SERVICE_UNAVAILABLE,
            "Audio buffer unavailable",
        )
        return

    async def pause_room_on_silence() -> None:
        async with session_factory() as pause_db:
            room_repo = RoomRepository(session=pause_db)
            wallet_repo = WalletRepository(session=pause_db)
            plan_repo = PlanRepository(session=pause_db)
            entitlement_guard = EntitlementGuard(
                plan_repo=plan_repo,
                redis_client=redis_client,
            )
            room_service = RoomService(
                room_repo=room_repo,
                wallet_repo=wallet_repo,
                entitlement_guard=entitlement_guard,
                redis_client=redis_client,
            )
            await room_service.transition_state(
                host=host_user,
                room_id=room_id,
                payload=RoomStateActionRequest(action="PAUSE"),
            )
            await pause_db.commit()

    await websocket.accept()
    session = AudioIngestSession(
        room_id=room_id,
        ingest_service=ingest_service,
        owner_id=owner_id,
        ack_interval_seconds=settings.ack_interval_ms / 1000.0,
        silence_timeout_seconds=float(settings.silence_auto_pause_seconds),
        max_frame_bytes=settings.max_frame_bytes,
        on_silence_timeout=pause_room_on_silence,
        initial_last_received_seq=initial_state.last_received_seq,
        initial_last_committed_seq=initial_state.last_committed_seq,
    )
    logger.info("Audio ingest WS connected for room %s by host %s", room_id, host_user.id)
    try:
        await session.run(websocket)
    finally:
        await ingest_service.release_owner_lock(room_id, owner_id)
        logger.info(
            "Audio ingest WS closed for room %s (frames=%d, lastSeq=%d)",
            room_id,
            session.frames_ingested,
            session.last_received_seq,
        )
