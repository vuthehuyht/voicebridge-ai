"""WebSocket handshake steps shared by the ingest and subscribe endpoints.

Every rejection accepts and then closes with a custom 4xxx code so browsers can read it.
"""

import redis.asyncio as aioredis
from fastapi import WebSocket
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.deps import authenticate_ws_host
from app.core.db import get_session_factory
from app.core.exceptions import (
    ForbiddenException,
    ServiceUnavailableException,
    UnauthorizedException,
)
from app.core.lifecycle import WS_CLOSE_SERVICE_RESTART as WS_CLOSE_SERVICE_RESTART
from app.core.security import extract_bearer_token as parse_bearer_header
from app.models.room import Room
from app.models.user import User
from app.repositories.room_repository import RoomRepository
from app.repositories.user_repository import UserRepository

WS_CLOSE_UNAUTHORIZED = 4401
WS_CLOSE_FORBIDDEN = 4403
WS_CLOSE_NOT_FOUND = 4404
WS_CLOSE_CONFLICT = 4409
WS_CLOSE_SERVICE_UNAVAILABLE = 4503

# Handshake auth failures and the close frame each one maps to.
_AUTH_REJECTIONS: tuple[tuple[type[Exception], int, str], ...] = (
    (UnauthorizedException, WS_CLOSE_UNAUTHORIZED, "Unauthorized"),
    (ForbiddenException, WS_CLOSE_FORBIDDEN, "Account suspended"),
    (ServiceUnavailableException, WS_CLOSE_SERVICE_UNAVAILABLE, "Auth state unavailable"),
)


def get_ws_session_factory() -> async_sessionmaker[AsyncSession]:
    """Dependency returning the async session factory for short-lived WS DB operations."""
    return get_session_factory()


def extract_bearer_token(websocket: WebSocket, query_token: str | None) -> str | None:
    """Prefer the ``?token=`` query param (browsers cannot set WS headers), then the header."""
    if query_token and query_token.strip():
        return query_token.strip()
    return parse_bearer_header(websocket.headers.get("authorization"))


async def reject_with_close_code(websocket: WebSocket, code: int, reason: str) -> None:
    """Accept and immediately close with a custom 4xxx code so browsers receive it cleanly."""
    await websocket.accept()
    await websocket.close(code=code, reason=reason)


async def authenticate_host_or_reject(
    websocket: WebSocket,
    token: str | None,
    redis_client: aioredis.Redis,
    db: AsyncSession,
) -> User | None:
    """Return the authenticated Host, or close the socket and return None."""
    try:
        return await authenticate_ws_host(
            token=token,
            redis_client=redis_client,
            user_repo=UserRepository(session=db),
        )
    except (UnauthorizedException, ForbiddenException, ServiceUnavailableException) as exc:
        for exc_type, code, reason in _AUTH_REJECTIONS:
            if isinstance(exc, exc_type):
                await reject_with_close_code(websocket, code, reason)
                break
        return None


async def load_room_or_reject(
    websocket: WebSocket, db: AsyncSession, room_id: str, host_id: str | None
) -> Room | None:
    """Return the room, or close the socket when it is missing or not owned by ``host_id``."""
    room = await RoomRepository(session=db).get_by_id(room_id)
    if room is None:
        await reject_with_close_code(websocket, WS_CLOSE_NOT_FOUND, "Room not found")
        return None
    if host_id is not None and room.host_id != host_id:
        await reject_with_close_code(websocket, WS_CLOSE_FORBIDDEN, "Forbidden")
        return None
    return room
