"""Listener/Host subtitle subscribe WebSocket endpoint (/ws/v1/rooms/{roomId}/subscribe)."""

import asyncio
import contextlib
import json
import logging
import time
from collections.abc import Awaitable, Callable
from typing import Annotated, Any

import redis.asyncio as aioredis
from fastapi import APIRouter, Depends, Query, WebSocket, WebSocketDisconnect
from redis.exceptions import RedisError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.deps import get_redis
from app.core.config import get_settings
from app.core.exceptions import UnauthorizedException
from app.core.lifecycle import get_drain_coordinator
from app.core.security import decode_ephemeral_listener_token
from app.services.listener_presence import is_listener_active
from app.services.transcript_log import TranscriptLog
from app.ws.backfill_gaps import room_state_key
from app.ws.backfill_session import room_meta_hash_key
from app.ws.handshake import (
    WS_CLOSE_CONFLICT,
    WS_CLOSE_FORBIDDEN,
    WS_CLOSE_SERVICE_RESTART,
    WS_CLOSE_SERVICE_UNAVAILABLE,
    WS_CLOSE_UNAUTHORIZED,
    authenticate_host_or_reject,
    extract_bearer_token,
    get_ws_session_factory,
    load_room_or_reject,
    reject_with_close_code,
)
from app.ws.speaker_presence import ingest_online_key, speaker_status_from
from app.ws.subtitle_bus import get_subtitle_relay
from app.ws.subtitle_hub import (
    WS_CLOSE_TRY_AGAIN_LATER,
    RoomSubtitleHub,
    SubtitleSubscriber,
    get_subtitle_hub,
)

logger = logging.getLogger(__name__)
router = APIRouter(tags=["WebSocket Subtitle Subscribe"])

SendJson = Callable[[dict[str, object]], Awaitable[None]]
LISTENER_PRESENCE_RECHECK_INTERVAL_SECONDS = 30.0
SUBSCRIBE_SEND_TIMEOUT_SECONDS = 10.0
# Cap on flushing already-queued subtitles before a bus-requested close (ROOM_ENDED, resync).
SUBSCRIBE_CLOSE_DRAIN_TIMEOUT_SECONDS = 2.0
SUBSCRIBE_CATCHUP_LIMIT = 500
RELAY_RESYNC_CLOSE_REASON = "Subtitle bus resync failed"


def _parse_after_seq(raw: str | None) -> int | None:
    """Parse non-negative ``afterSeq`` query cursor; invalid values become None."""
    if raw is None:
        return None
    try:
        parsed = int(raw.strip())
    except ValueError:
        return None
    return parsed if parsed >= 0 else None


def _should_skip(payload: dict[str, object], cursor: int) -> bool:
    """Skip realtime Finals already sent during catch-up, preserving TTS follow-ups."""
    if payload.get("event") != "SUBTITLE_SEGMENT" or payload.get("isFinal") is not True:
        return False
    seq_start = payload.get("seqStart")
    if not isinstance(seq_start, int) or isinstance(seq_start, bool):
        return False
    if payload.get("ttsAudioUrl"):
        return False
    return seq_start <= cursor


async def _send_catch_up(
    log: TranscriptLog,
    subscriber: SubtitleSubscriber,
    after_seq: int,
    send_json: SendJson,
) -> int | None:
    """Replay up to SUBSCRIBE_CATCHUP_LIMIT missed Finals; return count or None on error."""
    lang = subscriber.lang
    try:
        records = await log.list_records(
            subscriber.room_id,
            after_seq=after_seq,
            limit=SUBSCRIBE_CATCHUP_LIMIT + 1,
        )
    except RedisError as exc:
        logger.warning("Failed catch-up read for room %s: %s", subscriber.room_id, exc)
        return None

    truncated = len(records) > SUBSCRIBE_CATCHUP_LIMIT
    to_send = records[:SUBSCRIBE_CATCHUP_LIMIT]
    for record in to_send:
        await send_json(record.to_segment(subscriber.room_id, lang, replay=True))
        subscriber.last_sent_final_seq = max(subscriber.last_sent_final_seq, record.seq_start)
    if truncated and to_send:
        await send_json({"event": "CATCHUP_TRUNCATED", "nextAfterSeq": to_send[-1].seq_start})
    return len(to_send)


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


async def _deliver_realtime_payload(
    subscriber: SubtitleSubscriber,
    payload: dict[str, object],
    send_json: SendJson,
) -> None:
    if _should_skip(payload, subscriber.last_sent_final_seq):
        return
    await send_json(payload)
    if (
        payload.get("event") == "SUBTITLE_SEGMENT"
        and payload.get("isFinal") is True
        and not payload.get("ttsAudioUrl")
    ):
        seq_start = payload.get("seqStart")
        if isinstance(seq_start, int) and not isinstance(seq_start, bool):
            subscriber.last_sent_final_seq = max(subscriber.last_sent_final_seq, seq_start)


async def _handle_resync(
    log: TranscriptLog,
    subscriber: SubtitleSubscriber,
    send_json: SendJson,
) -> bool:
    subscriber.resync_requested.clear()
    count = await _send_catch_up(log, subscriber, subscriber.last_sent_final_seq, send_json)
    if count is None:
        subscriber.request_close(WS_CLOSE_SERVICE_RESTART, RELAY_RESYNC_CLOSE_REASON)
        return False
    return True


async def _next_send_step(
    log: TranscriptLog,
    subscriber: SubtitleSubscriber,
    send_json: SendJson,
) -> bool:
    """Process one resync/queue iteration; return False when the loop must stop."""
    if subscriber.resync_requested.is_set():
        return await _handle_resync(log, subscriber, send_json)
    queue_task = asyncio.create_task(subscriber.queue.get())
    resync_task = asyncio.create_task(subscriber.resync_requested.wait())
    try:
        done, _ = await asyncio.wait(
            {queue_task, resync_task}, return_when=asyncio.FIRST_COMPLETED
        )
    finally:
        for task in (queue_task, resync_task):
            if not task.done():
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await task
    if resync_task in done and not await _handle_resync(log, subscriber, send_json):
        if queue_task in done:
            subscriber.queue.task_done()
        return False
    if queue_task in done:
        payload = queue_task.result()
        try:
            await _deliver_realtime_payload(subscriber, payload, send_json)
        finally:
            subscriber.queue.task_done()
    return True


async def _run_send_loop(
    log: TranscriptLog,
    subscriber: SubtitleSubscriber,
    send_json: SendJson,
) -> None:
    while await _next_send_step(log, subscriber, send_json):
        pass
    # Wait for _wait_for_close_request to send close(1012) and cancel this task cleanly.
    await asyncio.Event().wait()


async def _run_recv_loop(
    websocket: WebSocket,
    hub: RoomSubtitleHub,
    subscriber: SubtitleSubscriber,
    room_id: str,
    allowed_langs: set[str],
    send_json: SendJson,
) -> None:
    while True:
        message = await websocket.receive()
        if message.get("type") == "websocket.disconnect":
            return
        data = _parse_json_object(message.get("text"))
        if data is not None:
            await _handle_subscriber_message(
                data, hub, subscriber, room_id, allowed_langs, send_json
            )


async def _wait_for_close_request(
    websocket: WebSocket,
    subscriber: SubtitleSubscriber,
    send_lock: asyncio.Lock,
) -> None:
    # The bus asks for a close on ROOM_ENDED (4409), slow subscriber (1013), or resync (1012).
    await subscriber.close_requested.wait()
    # Deliver what is already queued (e.g. last Finals before ROOM_ENDED), except on 1013/1012.
    if subscriber.close_code not in {WS_CLOSE_TRY_AGAIN_LATER, WS_CLOSE_SERVICE_RESTART}:
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(
                subscriber.queue.join(), timeout=SUBSCRIBE_CLOSE_DRAIN_TIMEOUT_SECONDS
            )
    async with send_lock:
        with contextlib.suppress(RuntimeError, WebSocketDisconnect):
            await websocket.close(
                code=subscriber.close_code or 1000, reason=subscriber.close_reason
            )


async def _read_speaker_fields(redis_client: aioredis.Redis, room_id: str) -> dict[str, object]:
    """Live room status, speaker banner state and backfill version for SUBSCRIBED.

    A reconnecting client may have missed ROOM_STATE_CHANGED/SPEAKER_STATUS (at-most-once
    bus), so the handshake restates them (spec 03 §2.6.5). Best-effort: on a Redis error the
    fields are omitted and the client keeps what it had.
    """
    try:
        pipe = redis_client.pipeline(transaction=False)
        pipe.exists(ingest_online_key(room_id))
        pipe.hget(room_state_key(room_id), "status")
        pipe.hget(room_meta_hash_key(room_id), "backfill_version")
        online, room_status, raw_version = await pipe.execute()
        version = int(raw_version or 0)
    except (RedisError, ValueError) as exc:
        logger.warning("Speaker fields unavailable for room %s: %s", room_id, exc)
        return {}
    fields: dict[str, object] = {
        "speakerStatus": speaker_status_from(room_status, online),
        "backfillVersion": version,
    }
    if isinstance(room_status, str) and room_status:
        fields["roomStatus"] = room_status
    return fields


async def _send_handshake(
    log: TranscriptLog,
    subscriber: SubtitleSubscriber,
    room_id: str,
    lang: str,
    after_seq: int | None,
    send_json: SendJson,
    redis_client: aioredis.Redis,
) -> None:
    catch_up_count: int | None = None
    if after_seq is not None:
        subscriber.last_sent_final_seq = after_seq
        catch_up_count = await _send_catch_up(log, subscriber, after_seq, send_json)
    subscribed_payload: dict[str, object] = {
        "event": "SUBSCRIBED",
        "roomId": room_id,
        "lang": lang,
        "lastSeq": subscriber.last_sent_final_seq,
    }
    if catch_up_count is not None:
        subscribed_payload["catchUpCount"] = catch_up_count
    subscribed_payload.update(await _read_speaker_fields(redis_client, room_id))
    await send_json(subscribed_payload)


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
    after_seq: int | None = None,
) -> None:
    """Fan subtitles out to one accepted subscriber until either side disconnects."""
    send_lock = asyncio.Lock()
    log = TranscriptLog(
        redis_client=redis_client,
        ttl_seconds=get_settings().audio_ingest.transcript_ttl_seconds,
    )

    async def send_json(payload: dict[str, object]) -> None:
        async with send_lock:
            await asyncio.wait_for(
                websocket.send_json(payload),
                timeout=SUBSCRIBE_SEND_TIMEOUT_SECONDS,
            )

    await _send_handshake(log, subscriber, room_id, lang, after_seq, send_json, redis_client)
    tasks: set[asyncio.Task[None]] = {
        asyncio.create_task(
            _run_send_loop(log, subscriber, send_json),
            name=f"ws-sub-send-{room_id}",
        ),
        asyncio.create_task(
            _run_recv_loop(websocket, hub, subscriber, room_id, allowed_langs, send_json),
            name=f"ws-sub-recv-{room_id}",
        ),
        asyncio.create_task(
            _wait_for_close_request(websocket, subscriber, send_lock),
            name=f"ws-sub-close-{room_id}",
        ),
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


async def _reject_if_draining(websocket: WebSocket) -> bool:
    if not get_drain_coordinator().is_draining:
        return False
    await reject_with_close_code(websocket, WS_CLOSE_SERVICE_RESTART, "Server shutting down")
    return True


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
    after_seq: Annotated[str | None, Query(alias="afterSeq")] = None,
) -> None:
    """Subscribe a Listener or Host to live `SUBTITLE_SEGMENT` fan-out for a room."""
    if await _reject_if_draining(websocket):
        return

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

    await _run_subscribe_session(
        websocket=websocket,
        hub=hub,
        subscriber=subscriber,
        room_id=room_id,
        resolved_lang=resolved_lang,
        allowed_langs=allowed_langs,
        redis_client=redis_client,
        listener_id=listener_id,
        after_seq=after_seq,
    )


async def _run_subscribe_session(
    *,
    websocket: WebSocket,
    hub: RoomSubtitleHub,
    subscriber: SubtitleSubscriber,
    room_id: str,
    resolved_lang: str,
    allowed_langs: set[str],
    redis_client: aioredis.Redis,
    listener_id: str | None,
    after_seq: str | None,
) -> None:
    relay = get_subtitle_relay()
    relay_acquired = False
    try:
        if await _reject_if_draining(websocket):
            return
        if relay is not None:
            # Send the room channel SUBSCRIBE before accepting. A Final published in the
            # brief gap before Redis applies it is covered by the client's REST hydrate.
            await relay.acquire_room(room_id)
            relay_acquired = True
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
            after_seq=_parse_after_seq(after_seq),
        )
    finally:
        hub.unsubscribe(room_id, subscriber)
        if relay is not None and relay_acquired:
            await relay.release_room(room_id)
