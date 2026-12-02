"""FastAPI WebSocket Router for Binary Audio Ingest (/ws/v1/rooms/{roomId}/ingest)."""

import asyncio
import contextlib
import json
import logging
import time
import uuid
from datetime import UTC
from decimal import Decimal
from typing import Annotated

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
from app.repositories.plan_repository import PlanRepository
from app.repositories.room_repository import RoomRepository
from app.repositories.user_repository import UserRepository
from app.repositories.wallet_repository import WalletRepository
from app.schemas.requests.room import RoomStateActionRequest
from app.services.billing_engine import RoomBillingSession
from app.services.entitlement_guard import EntitlementGuard
from app.services.live_transcript_store import LiveTranscriptStore
from app.services.room_service import RoomService, estimate_burn_rate_per_min
from app.services.tts_pipeline import RealtimeTtsPipeline
from app.ws.audio_ingest import AudioIngestService, AudioIngestSession
from app.ws.subtitle_hub import get_subtitle_hub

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

        plan_repo = PlanRepository(session=db)
        entitlement_guard = EntitlementGuard(plan_repo=plan_repo, redis_client=redis_client)
        resolved = await entitlement_guard.get_entitlements(host_user.id)
        allow_tts = resolved.entitlements.allow_tts
        allow_auto_degrade_tts = resolved.entitlements.allow_auto_degrade_tts
        allow_auto_topup = resolved.entitlements.allow_auto_topup
        max_duration_minutes = resolved.entitlements.max_room_duration_minutes
        max_duration_seconds = (
            max_duration_minutes * 60 if max_duration_minutes is not None else None
        )
        prior_duration_seconds = int(room.total_duration_sec or 0)
        if room.status == "ACTIVE":
            seg_started_ts: float | None = None
            try:
                raw_seg = await redis_client.hget(f"room:{room_id}:state", "segmentStartedAt")
                if raw_seg is not None:
                    seg_started_ts = float(raw_seg)
            except (RedisError, ValueError, TypeError):
                seg_started_ts = None
            if seg_started_ts is None and room.started_at is not None:
                started_at = (
                    room.started_at.replace(tzinfo=UTC)
                    if room.started_at.tzinfo is None
                    else room.started_at
                )
                seg_started_ts = started_at.timestamp()
            if seg_started_ts is not None:
                prior_duration_seconds += max(0, int(time.time() - seg_started_ts))
        wallet = await WalletRepository(session=db).get_by_host_id(host_user.id)
        promo_credits = wallet.promo_credits if wallet is not None else Decimal("0.00")
        plan_credits = wallet.plan_credits if wallet is not None else Decimal("0.00")
        topup_credits = wallet.topup_credits if wallet is not None else Decimal("0.00")
        auto_degrade_tts = wallet.auto_degrade_tts if wallet is not None else True
        auto_topup_enabled = wallet.auto_topup_enabled if wallet is not None else False
        auto_topup_threshold = wallet.auto_topup_threshold_credits if wallet is not None else None
        baseline_burn_rate = estimate_burn_rate_per_min(
            mode=room.mode,
            target_lang_count=len(room.target_languages or []),
            allow_tts=allow_tts,
        )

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

    async def end_room_on_quota_exhausted(_reason: str) -> None:
        async with session_factory() as end_db:
            room_repo = RoomRepository(session=end_db)
            wallet_repo = WalletRepository(session=end_db)
            plan_repo = PlanRepository(session=end_db)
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
            try:
                await room_service.transition_state(
                    host=host_user,
                    room_id=room_id,
                    payload=RoomStateActionRequest(action="END_ROOM"),
                )
                await end_db.commit()
            except InvalidRoomStateTransitionException:
                await end_db.rollback()

    billing_settings = get_settings().billing
    billing_session = RoomBillingSession(
        room_id=room_id,
        host_id=host_user.id,
        redis_client=redis_client,
        session_factory=session_factory,
        baseline_burn_rate_per_min=baseline_burn_rate,
        allow_auto_topup=allow_auto_topup,
        auto_topup_enabled=auto_topup_enabled,
        auto_topup_threshold_credits=auto_topup_threshold,
        allow_auto_degrade_tts=allow_auto_degrade_tts,
        auto_degrade_tts=auto_degrade_tts,
        max_duration_seconds=max_duration_seconds,
        prior_duration_seconds=prior_duration_seconds,
        pricing=billing_settings,
    )
    await billing_session.initialize(
        promo_credits=promo_credits,
        plan_credits=plan_credits,
        topup_credits=topup_credits,
    )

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
        source_lang=room.source_language,
        target_langs=list(room.target_languages),
        session_started_at=room.started_at,
        transcribe_client=get_transcribe_client(),
        translate_client=get_translate_client(),
        live_transcript_store=LiveTranscriptStore(
            redis_client=redis_client,
            ttl_seconds=settings.transcript_ttl_seconds,
        ),
        appsync_client=get_appsync_client(),
        subtitle_hub=get_subtitle_hub(),
        tts_pipeline=(
            RealtimeTtsPipeline(
                tts_client=get_tts_client(),
                s3_client=get_s3_client(),
                redis_client=redis_client,
            )
            if allow_tts
            else None
        ),
        billing_session=billing_session,
        billing_tick_interval_seconds=billing_settings.tick_interval_seconds,
        billing_flush_interval_seconds=billing_settings.flush_interval_seconds,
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

    default_lang: str | None = None
    is_listener = False
    try:
        claims = decode_ephemeral_listener_token(resolved_token)
        if claims.get("room_id") != room_id:
            await _reject_with_close_code(websocket, WS_CLOSE_FORBIDDEN, "Forbidden")
            return
        raw_lang = claims.get("preferred_lang")
        default_lang = str(raw_lang) if raw_lang else None
        is_listener = True
    except (UnauthorizedException, ValueError):
        is_listener = False

    async with session_factory() as db:
        room_repo = RoomRepository(session=db)
        if not is_listener:
            user_repo = UserRepository(session=db)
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
        if not is_listener and room.host_id != host_user.id:
            await _reject_with_close_code(websocket, WS_CLOSE_FORBIDDEN, "Forbidden")
            return
        if room.status == "ENDED":
            await _reject_with_close_code(
                websocket,
                WS_CLOSE_CONFLICT,
                "Room has already ended",
            )
            return

        target_langs = list(room.target_languages)
        allowed_langs = set(target_langs) if target_langs else {room.source_language}
        fallback_lang = (
            default_lang
            if default_lang and default_lang in allowed_langs
            else (target_langs[0] if target_langs else room.source_language)
        )
        resolved_lang = lang if lang and lang in allowed_langs else fallback_lang

    await websocket.accept()
    hub = get_subtitle_hub()
    subscriber = hub.subscribe(room_id, resolved_lang)
    send_lock = asyncio.Lock()

    async def _send_json(payload: dict[str, object]) -> None:
        async with send_lock:
            await websocket.send_json(payload)

    await _send_json(
        {
            "event": "SUBSCRIBED",
            "roomId": room_id,
            "lang": resolved_lang,
        }
    )

    async def _send_loop() -> None:
        while True:
            payload = await subscriber.queue.get()
            await _send_json(payload)

    async def _recv_loop() -> None:
        while True:
            message = await websocket.receive()
            if message.get("type") == "websocket.disconnect":
                return
            raw_text = message.get("text")
            if not raw_text:
                continue
            try:
                data = json.loads(raw_text)
            except json.JSONDecodeError:
                continue
            if not isinstance(data, dict):
                continue
            msg_type = str(data.get("type") or "").upper()
            if msg_type == "PING":
                await _send_json({"event": "PONG", "ts": int(time.time() * 1000)})
            elif msg_type == "SWITCH_LANG":
                next_lang = str(data.get("lang") or "").strip()
                if not next_lang or next_lang not in allowed_langs:
                    await _send_json(
                        {
                            "event": "ERROR",
                            "code": "UNSUPPORTED_LANGUAGE",
                            "message": f"Unsupported target language: {next_lang or 'missing'}",
                        }
                    )
                    continue
                hub.switch_lang(subscriber, next_lang)
                await _send_json(
                    {
                        "event": "SUBSCRIBED",
                        "roomId": room_id,
                        "lang": next_lang,
                    }
                )

    send_task = asyncio.create_task(_send_loop(), name=f"ws-sub-send-{room_id}")
    recv_task = asyncio.create_task(_recv_loop(), name=f"ws-sub-recv-{room_id}")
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
