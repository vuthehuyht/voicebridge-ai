"""FastAPI WebSocket Router for Binary Audio Ingest (/ws/v1/rooms/{roomId}/ingest)."""

import asyncio
import contextlib
import json
import logging
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from decimal import Decimal
from typing import Annotated, Any, Literal

import redis.asyncio as aioredis
from fastapi import APIRouter, Depends, Query, WebSocket, WebSocketDisconnect
from redis.exceptions import RedisError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.deps import authenticate_ws_host, get_binary_redis, get_redis
from app.core.config import get_settings
from app.core.db import get_session_factory
from app.core.exceptions import (
    ForbiddenException,
    InvalidRoomStateTransitionException,
    ServiceUnavailableException,
    UnauthorizedException,
)
from app.core.security import decode_ephemeral_listener_token
from app.integrations.appsync import get_appsync_client
from app.integrations.s3 import get_s3_client
from app.integrations.transcribe import get_transcribe_client
from app.integrations.translate import get_translate_client
from app.integrations.tts import get_tts_client
from app.models.room import Room
from app.models.user import User
from app.models.wallet import Wallet
from app.repositories.plan_repository import PlanRepository
from app.repositories.room_repository import RoomRepository
from app.repositories.user_repository import UserRepository
from app.repositories.wallet_repository import WalletRepository
from app.schemas.entitlements import PlanEntitlements
from app.schemas.requests.room import RoomStateActionRequest
from app.services.billing_engine import RoomBillingSession
from app.services.entitlement_guard import EntitlementGuard
from app.services.live_transcript_store import LiveTranscriptStore
from app.services.room_service import RoomService, estimate_burn_rate_per_min
from app.services.tts_pipeline import RealtimeTtsPipeline
from app.utils.credits import ZERO_CREDITS
from app.utils.time import ensure_utc
from app.ws.audio_ingest import AudioIngestService, AudioIngestSession, IngestStateSnapshot
from app.ws.subtitle_hub import RoomSubtitleHub, SubtitleSubscriber, get_subtitle_hub

logger = logging.getLogger(__name__)

router = APIRouter(tags=["WebSocket Audio Ingest"])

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


@dataclass(frozen=True, slots=True)
class _IngestContext:
    """Everything the ingest session needs from PostgreSQL, loaded during the handshake."""

    room: Room
    entitlements: PlanEntitlements
    wallet: Wallet | None
    prior_duration_seconds: int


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


async def _authenticate_host_or_reject(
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
                await _reject_with_close_code(websocket, code, reason)
                break
        return None


async def _load_room_or_reject(
    websocket: WebSocket, db: AsyncSession, room_id: str, host_id: str | None
) -> Room | None:
    """Return the room, or close the socket when it is missing or not owned by ``host_id``."""
    room = await RoomRepository(session=db).get_by_id(room_id)
    if room is None:
        await _reject_with_close_code(websocket, WS_CLOSE_NOT_FOUND, "Room not found")
        return None
    if host_id is not None and room.host_id != host_id:
        await _reject_with_close_code(websocket, WS_CLOSE_FORBIDDEN, "Forbidden")
        return None
    return room


async def _prior_duration_seconds(redis_client: aioredis.Redis, room: Room, now: float) -> int:
    """Billed seconds before this connection: stored total plus the live segment so far."""
    prior = int(room.total_duration_sec or 0)
    seg_started_ts: float | None = None
    try:
        raw_seg = await redis_client.hget(f"room:{room.id}:state", "segmentStartedAt")
        if raw_seg is not None:
            seg_started_ts = float(raw_seg)
    except (RedisError, ValueError, TypeError):
        seg_started_ts = None
    if seg_started_ts is None and room.started_at is not None:
        seg_started_ts = ensure_utc(room.started_at).timestamp()
    if seg_started_ts is not None:
        prior += max(0, int(now - seg_started_ts))
    return prior


async def _load_ingest_context(
    db: AsyncSession, redis_client: aioredis.Redis, room: Room, host_id: str
) -> _IngestContext:
    guard = EntitlementGuard(plan_repo=PlanRepository(session=db), redis_client=redis_client)
    resolved = await guard.get_entitlements(host_id)
    return _IngestContext(
        room=room,
        entitlements=resolved.entitlements,
        wallet=await WalletRepository(session=db).get_by_host_id(host_id),
        prior_duration_seconds=await _prior_duration_seconds(redis_client, room, time.time()),
    )


async def _transition_room_state(
    session_factory: async_sessionmaker[AsyncSession],
    redis_client: aioredis.Redis,
    host: User,
    room_id: str,
    action: Literal["PAUSE", "END_ROOM"],
) -> None:
    """Apply a room state transition in its own short-lived DB session."""
    async with session_factory() as db:
        room_service = RoomService(
            room_repo=RoomRepository(session=db),
            wallet_repo=WalletRepository(session=db),
            entitlement_guard=EntitlementGuard(
                plan_repo=PlanRepository(session=db),
                redis_client=redis_client,
            ),
            redis_client=redis_client,
        )
        await room_service.transition_state(
            host=host,
            room_id=room_id,
            payload=RoomStateActionRequest(action=action),
        )
        await db.commit()


def _build_billing_session(
    ctx: _IngestContext,
    host_id: str,
    redis_client: aioredis.Redis,
    session_factory: async_sessionmaker[AsyncSession],
) -> RoomBillingSession:
    entitlements = ctx.entitlements
    wallet = ctx.wallet
    max_minutes = entitlements.max_room_duration_minutes
    return RoomBillingSession(
        room_id=ctx.room.id,
        host_id=host_id,
        redis_client=redis_client,
        session_factory=session_factory,
        baseline_burn_rate_per_min=estimate_burn_rate_per_min(
            mode=ctx.room.mode,
            target_lang_count=len(ctx.room.target_languages or []),
            allow_tts=entitlements.allow_tts,
        ),
        allow_auto_topup=entitlements.allow_auto_topup,
        auto_topup_enabled=wallet.auto_topup_enabled if wallet is not None else False,
        auto_topup_threshold_credits=(
            wallet.auto_topup_threshold_credits if wallet is not None else None
        ),
        allow_auto_degrade_tts=entitlements.allow_auto_degrade_tts,
        auto_degrade_tts=wallet.auto_degrade_tts if wallet is not None else True,
        max_duration_seconds=max_minutes * 60 if max_minutes is not None else None,
        prior_duration_seconds=ctx.prior_duration_seconds,
        pricing=get_settings().billing,
    )


def _wallet_buckets(wallet: Wallet | None) -> dict[str, Decimal]:
    if wallet is None:
        return {
            "promo_credits": ZERO_CREDITS,
            "plan_credits": ZERO_CREDITS,
            "topup_credits": ZERO_CREDITS,
        }
    return {
        "promo_credits": wallet.promo_credits,
        "plan_credits": wallet.plan_credits,
        "topup_credits": wallet.topup_credits,
    }


async def _claim_ingest_owner_or_reject(
    websocket: WebSocket,
    ingest_service: AudioIngestService,
    room_id: str,
    owner_id: str,
    last_committed_seq: int,
) -> IngestStateSnapshot | None:
    """Take the single-speaker lock and read resume state, or close the socket."""
    try:
        if not await ingest_service.acquire_owner_lock(room_id, owner_id):
            await _reject_with_close_code(
                websocket,
                WS_CLOSE_CONFLICT,
                "Another active speaker connection is already streaming for this room",
            )
            return None
        return await ingest_service.read_state(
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
        return None


def _build_ingest_session(
    ctx: _IngestContext,
    *,
    ingest_service: AudioIngestService,
    owner_id: str,
    initial_state: IngestStateSnapshot,
    redis_client: aioredis.Redis,
    billing_session: RoomBillingSession,
    on_silence_timeout: Callable[[], Awaitable[None]],
    on_quota_exhausted: Callable[[str], Awaitable[None]],
) -> AudioIngestSession:
    settings = get_settings()
    ingest_settings = settings.audio_ingest
    room = ctx.room
    return AudioIngestSession(
        room_id=room.id,
        ingest_service=ingest_service,
        owner_id=owner_id,
        ack_interval_seconds=ingest_settings.ack_interval_ms / 1000.0,
        silence_timeout_seconds=float(ingest_settings.silence_auto_pause_seconds),
        max_frame_bytes=ingest_settings.max_frame_bytes,
        on_silence_timeout=on_silence_timeout,
        initial_last_received_seq=initial_state.last_received_seq,
        initial_last_committed_seq=initial_state.last_committed_seq,
        source_lang=room.source_language,
        target_langs=list(room.target_languages),
        session_started_at=room.started_at,
        transcribe_client=get_transcribe_client(),
        translate_client=get_translate_client(),
        live_transcript_store=LiveTranscriptStore(
            redis_client=redis_client,
            ttl_seconds=ingest_settings.transcript_ttl_seconds,
        ),
        appsync_client=get_appsync_client(),
        subtitle_hub=get_subtitle_hub(),
        tts_pipeline=(
            RealtimeTtsPipeline(
                tts_client=get_tts_client(),
                s3_client=get_s3_client(),
                redis_client=redis_client,
            )
            if ctx.entitlements.allow_tts
            else None
        ),
        billing_session=billing_session,
        billing_tick_interval_seconds=settings.billing.tick_interval_seconds,
        billing_flush_interval_seconds=settings.billing.flush_interval_seconds,
        on_quota_exhausted=on_quota_exhausted,
    )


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
        host_user = await _authenticate_host_or_reject(websocket, resolved_token, redis_client, db)
        if host_user is None:
            return
        room = await _load_room_or_reject(websocket, db, room_id, host_user.id)
        if room is None:
            return
        if room.status != "ACTIVE":
            await _reject_with_close_code(
                websocket,
                WS_CLOSE_CONFLICT,
                f"Room must be ACTIVE to ingest audio (current: {room.status})",
            )
            return
        ctx = await _load_ingest_context(db, redis_client, room, host_user.id)

    settings = get_settings().audio_ingest
    ingest_service = AudioIngestService(
        redis_client=redis_client,
        binary_redis_client=binary_redis_client,
        stream_maxlen=settings.stream_maxlen,
        state_ttl_seconds=settings.state_ttl_seconds,
    )

    owner_id = uuid.uuid4().hex
    initial_state = await _claim_ingest_owner_or_reject(
        websocket, ingest_service, room_id, owner_id, last_committed_seq
    )
    if initial_state is None:
        return

    async def pause_room_on_silence() -> None:
        await _transition_room_state(session_factory, redis_client, host_user, room_id, "PAUSE")

    async def end_room_on_quota_exhausted(_reason: str) -> None:
        # The Host may already have ended or paused the room concurrently.
        with contextlib.suppress(InvalidRoomStateTransitionException):
            await _transition_room_state(
                session_factory, redis_client, host_user, room_id, "END_ROOM"
            )

    billing_session = _build_billing_session(ctx, host_user.id, redis_client, session_factory)
    await billing_session.initialize(**_wallet_buckets(ctx.wallet))

    await websocket.accept()
    session = _build_ingest_session(
        ctx,
        ingest_service=ingest_service,
        owner_id=owner_id,
        initial_state=initial_state,
        redis_client=redis_client,
        billing_session=billing_session,
        on_silence_timeout=pause_room_on_silence,
        on_quota_exhausted=end_room_on_quota_exhausted,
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


def _decode_listener_claims(token: str) -> dict[str, Any] | None:
    """Return listener JWT claims, or None when the token is not a listener token."""
    try:
        return dict(decode_ephemeral_listener_token(token))
    except (UnauthorizedException, ValueError):
        return None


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


def _parse_client_message(raw_text: str | None) -> dict[str, Any] | None:
    """Decode a client text frame; anything that is not a JSON object is ignored."""
    if not raw_text:
        return None
    try:
        data = json.loads(raw_text)
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


async def _serve_subtitle_subscriber(
    websocket: WebSocket,
    room_id: str,
    lang: str,
    allowed_langs: set[str],
) -> None:
    """Fan subtitles out to one accepted subscriber until either side disconnects."""
    hub = get_subtitle_hub()
    subscriber = hub.subscribe(room_id, lang)
    send_lock = asyncio.Lock()

    async def send_json(payload: dict[str, object]) -> None:
        async with send_lock:
            await websocket.send_json(payload)

    async def send_loop() -> None:
        while True:
            await send_json(await subscriber.queue.get())

    async def recv_loop() -> None:
        while True:
            message = await websocket.receive()
            if message.get("type") == "websocket.disconnect":
                return
            data = _parse_client_message(message.get("text"))
            if data is not None:
                await _handle_subscriber_message(
                    data, hub, subscriber, room_id, allowed_langs, send_json
                )

    await send_json({"event": "SUBSCRIBED", "roomId": room_id, "lang": lang})
    send_task = asyncio.create_task(send_loop(), name=f"ws-sub-send-{room_id}")
    recv_task = asyncio.create_task(recv_loop(), name=f"ws-sub-recv-{room_id}")
    try:
        done, pending = await asyncio.wait(
            {send_task, recv_task},
            return_when=asyncio.FIRST_COMPLETED,
        )
        for task in pending:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError, WebSocketDisconnect):
                await task
        for task in done:
            task_exc = task.exception()
            if task_exc is not None and not isinstance(
                task_exc, (WebSocketDisconnect, RuntimeError)
            ):
                raise task_exc
    finally:
        hub.unsubscribe(room_id, subscriber)


async def _handle_subscriber_message(
    data: dict[str, Any],
    hub: RoomSubtitleHub,
    subscriber: SubtitleSubscriber,
    room_id: str,
    allowed_langs: set[str],
    send_json: Callable[[dict[str, object]], Awaitable[None]],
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
    resolved_token = _extract_bearer_token(websocket, token)
    if not resolved_token:
        await _reject_with_close_code(websocket, WS_CLOSE_UNAUTHORIZED, "Unauthorized")
        return

    claims = _decode_listener_claims(resolved_token)
    if claims is not None and claims.get("room_id") != room_id:
        await _reject_with_close_code(websocket, WS_CLOSE_FORBIDDEN, "Forbidden")
        return

    async with session_factory() as db:
        host_id: str | None = None
        if claims is None:
            host_user = await _authenticate_host_or_reject(
                websocket, resolved_token, redis_client, db
            )
            if host_user is None:
                return
            host_id = host_user.id
        room = await _load_room_or_reject(websocket, db, room_id, host_id)
        if room is None:
            return
        if room.status == "ENDED":
            await _reject_with_close_code(websocket, WS_CLOSE_CONFLICT, "Room has already ended")
            return
        preferred = claims.get("preferred_lang") if claims is not None else None
        resolved_lang, allowed_langs = _resolve_subscribe_lang(
            room.source_language,
            list(room.target_languages),
            str(preferred) if preferred else None,
            lang,
        )

    await websocket.accept()
    await _serve_subtitle_subscriber(websocket, room_id, resolved_lang, allowed_langs)
