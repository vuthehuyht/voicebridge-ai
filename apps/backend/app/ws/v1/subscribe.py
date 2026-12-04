"""Listener/Host subtitle subscribe WebSocket endpoint (/ws/v1/rooms/{roomId}/subscribe)."""

import asyncio
import contextlib
import json
import time
from collections.abc import Awaitable, Callable
from typing import Annotated, Any

import redis.asyncio as aioredis
from fastapi import APIRouter, Depends, Query, WebSocket, WebSocketDisconnect
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.deps import get_redis
from app.core.exceptions import UnauthorizedException
from app.core.security import decode_ephemeral_listener_token
from app.services.listener_presence import is_listener_active
from app.ws.handshake import (
    WS_CLOSE_CONFLICT,
    WS_CLOSE_FORBIDDEN,
    WS_CLOSE_SERVICE_UNAVAILABLE,
    WS_CLOSE_UNAUTHORIZED,
    authenticate_host_or_reject,
    extract_bearer_token,
    get_ws_session_factory,
    load_room_or_reject,
    reject_with_close_code,
)
from app.ws.subtitle_hub import RoomSubtitleHub, SubtitleSubscriber, get_subtitle_hub

router = APIRouter(tags=["WebSocket Subtitle Subscribe"])

SendJson = Callable[[dict[str, object]], Awaitable[None]]
LISTENER_PRESENCE_RECHECK_INTERVAL_SECONDS = 30.0
SUBSCRIBE_SEND_TIMEOUT_SECONDS = 10.0


def _resolve_subscribe_lang(
    source_lang: str,
    target_langs: list[str],
    preferred: str | None,
    requested: str | None,
) -> tuple[str, set[str]]:
    """Pick the subtitle language: valid ``?lang`` > valid token preference > first target."""
    allowed = set(target_langs) if target_langs else {source_lang}
    if requested and requested in allowed:
        return requested, allowed
    if preferred and preferred in allowed:
        return preferred, allowed
    return (target_langs[0] if target_langs else source_lang), allowed


async def _handle_subscriber_message(
    data: dict[str, Any],
    hub: RoomSubtitleHub,
    subscriber: SubtitleSubscriber,
    room_id: str,
    allowed_langs: set[str],
    send_json: SendJson,
) -> None:
    """Answer PING and SWITCH_LANG control frames from a subscriber."""
    msg_type = str(data.get("type") or "").upper()
    if msg_type == "PING":
        await send_json({"event": "PONG", "ts": int(time.time() * 1000)})
    elif msg_type == "SWITCH_LANG":
        next_lang = str(data.get("lang") or "").strip()
        if not next_lang or next_lang not in allowed_langs:
            await send_json(
                {
                    "event": "ERROR",
                    "code": "UNSUPPORTED_LANGUAGE",
                    "message": f"Unsupported target language: {next_lang or 'missing'}",
                }
            )
            return
        hub.switch_lang(subscriber, next_lang)
        await send_json({"event": "SUBSCRIBED", "roomId": room_id, "lang": next_lang})


def _parse_json_object(raw_text: str | None) -> dict[str, Any] | None:
    """Decode a client text frame; binary, empty, malformed or non-object frames are ignored."""
    if not raw_text:
        return None
    try:
        data = json.loads(raw_text)
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


async def _admit_subscriber_or_reject(
    *,
    websocket: WebSocket,
    redis_client: aioredis.Redis,
    hub: RoomSubtitleHub,
    room_id: str,
    lang: str,
    listener_id: str | None,
) -> SubtitleSubscriber | None:
    """Validate active presence and per-listener cap for Listener tokens before accept."""
    if listener_id is None:
        return hub.subscribe(room_id, lang)

    active = await is_listener_active(redis_client, room_id, listener_id)
    if active is None:
        await reject_with_close_code(
            websocket, WS_CLOSE_SERVICE_UNAVAILABLE, "Presence state unavailable"
        )
        return None
    if not active:
        await reject_with_close_code(
            websocket, WS_CLOSE_FORBIDDEN, "Listener session is not active"
        )
        return None

    subscriber = hub.try_subscribe(room_id, lang, listener_id=listener_id)
    if subscriber is None:
        await reject_with_close_code(
            websocket, WS_CLOSE_CONFLICT, "Too many connections for listener"
        )
        return None
    return subscriber


async def _presence_recheck_loop(
    websocket: WebSocket,
    redis_client: aioredis.Redis,
    room_id: str,
    listener_id: str,
    send_lock: asyncio.Lock,
) -> None:
    """Close the subscribe socket if the listener stops heartbeating past the TTL."""
    while True:
        await asyncio.sleep(LISTENER_PRESENCE_RECHECK_INTERVAL_SECONDS)
        active = await is_listener_active(redis_client, room_id, listener_id)
        if active is False:
            async with send_lock:
                with contextlib.suppress(RuntimeError, WebSocketDisconnect):
                    await websocket.close(
                        code=WS_CLOSE_FORBIDDEN,
                        reason="Listener session expired",
                    )
            return


async def _await_first_task(tasks: set[asyncio.Task[None]]) -> None:
    """Wait until any subscriber loop ends, cancel siblings, and surface real errors."""
    done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    for task in pending:
        task.cancel()
        with contextlib.suppress(
            asyncio.CancelledError, WebSocketDisconnect, RuntimeError, TimeoutError
        ):
            await task
    for task in done:
        task_exc = task.exception()
        if task_exc is not None and not isinstance(
            task_exc, (WebSocketDisconnect, RuntimeError, TimeoutError)
        ):
            raise task_exc


async def _serve_subtitle_subscriber(
    websocket: WebSocket,
    hub: RoomSubtitleHub,
    subscriber: SubtitleSubscriber,
    room_id: str,
    lang: str,
    allowed_langs: set[str],
    *,
    redis_client: aioredis.Redis,
    listener_id: str | None,
) -> None:
    """Fan subtitles out to one accepted subscriber until either side disconnects."""
    send_lock = asyncio.Lock()

    async def send_json(payload: dict[str, object]) -> None:
        async with send_lock:
            await asyncio.wait_for(
                websocket.send_json(payload),
                timeout=SUBSCRIBE_SEND_TIMEOUT_SECONDS,
            )

    async def send_loop() -> None:
        while True:
            await send_json(await subscriber.queue.get())

    async def recv_loop() -> None:
        while True:
            message = await websocket.receive()
            if message.get("type") == "websocket.disconnect":
                return
            data = _parse_json_object(message.get("text"))
            if data is not None:
                await _handle_subscriber_message(
                    data, hub, subscriber, room_id, allowed_langs, send_json
                )

    await send_json({"event": "SUBSCRIBED", "roomId": room_id, "lang": lang})
    tasks: set[asyncio.Task[None]] = {
        asyncio.create_task(send_loop(), name=f"ws-sub-send-{room_id}"),
        asyncio.create_task(recv_loop(), name=f"ws-sub-recv-{room_id}"),
    }
    if listener_id is not None:
        tasks.add(
            asyncio.create_task(
                _presence_recheck_loop(
                    websocket, redis_client, room_id, listener_id, send_lock
                ),
                name=f"ws-sub-presence-{room_id}",
            )
        )
    await _await_first_task(tasks)


@router.websocket("/ws/v1/rooms/{room_id}/subscribe")
async def websocket_subtitle_subscribe(
    websocket: WebSocket,
    room_id: str,
    redis_client: Annotated[aioredis.Redis, Depends(get_redis)],
    session_factory: Annotated[
        async_sessionmaker[AsyncSession], Depends(get_ws_session_factory)
    ],
    token: Annotated[str | None, Query()] = None,
    lang: Annotated[str | None, Query()] = None,
) -> None:
    """Subscribe a Listener or Host to live `SUBTITLE_SEGMENT` fan-out for a room."""
    resolved_token = extract_bearer_token(websocket, token)
    if not resolved_token:
        await reject_with_close_code(websocket, WS_CLOSE_UNAUTHORIZED, "Unauthorized")
        return

    # A token that is not a valid listener JWT is tried as a Host access token below.
    claims: dict[str, Any] | None
    try:
        claims = decode_ephemeral_listener_token(resolved_token)
    except (UnauthorizedException, ValueError):
        claims = None
    if claims is not None and claims.get("room_id") != room_id:
        await reject_with_close_code(websocket, WS_CLOSE_FORBIDDEN, "Forbidden")
        return

    async with session_factory() as db:
        host_id: str | None = None
        if claims is None:
            host_user = await authenticate_host_or_reject(
                websocket, resolved_token, redis_client, db
            )
            if host_user is None:
                return
            host_id = host_user.id
        room = await load_room_or_reject(websocket, db, room_id, host_id)
        if room is None:
            return
        if room.status == "ENDED":
            await reject_with_close_code(websocket, WS_CLOSE_CONFLICT, "Room has already ended")
            return
        preferred = claims.get("preferred_lang") if claims is not None else None
        resolved_lang, allowed_langs = _resolve_subscribe_lang(
            room.source_language,
            list(room.target_languages),
            str(preferred) if preferred else None,
            lang,
        )

    listener_id = str(claims["sub"]) if claims is not None else None
    hub = get_subtitle_hub()
    subscriber = await _admit_subscriber_or_reject(
        websocket=websocket,
        redis_client=redis_client,
        hub=hub,
        room_id=room_id,
        lang=resolved_lang,
        listener_id=listener_id,
    )
    if subscriber is None:
        return

    try:
        await websocket.accept()
        await _serve_subtitle_subscriber(
            websocket,
            hub,
            subscriber,
            room_id,
            resolved_lang,
            allowed_langs,
            redis_client=redis_client,
            listener_id=listener_id,
        )
    finally:
        hub.unsubscribe(room_id, subscriber)
