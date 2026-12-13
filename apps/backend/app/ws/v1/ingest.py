"""Host audio ingest WebSocket endpoint (/ws/v1/rooms/{roomId}/ingest, FR-301..FR-306)."""

import contextlib
import logging
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Annotated, Literal

import redis.asyncio as aioredis
from fastapi import APIRouter, Depends, Query, WebSocket
from redis.exceptions import RedisError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.deps import get_binary_redis, get_redis
from app.core.config import BillingConfig, get_settings
from app.core.exceptions import InvalidRoomStateTransitionException
from app.core.lifecycle import get_drain_coordinator
from app.integrations.appsync import get_appsync_client
from app.integrations.s3 import get_s3_client
from app.integrations.transcribe import get_transcribe_client
from app.integrations.translate import get_translate_client
from app.integrations.tts import get_tts_client
from app.models.room import Room
from app.models.user import User
from app.models.wallet import Wallet
from app.repositories.admin_repository import AdminRepository
from app.repositories.plan_repository import PlanRepository
from app.repositories.room_repository import RoomRepository
from app.repositories.wallet_repository import WalletRepository
from app.schemas.entitlements import PlanEntitlements
from app.schemas.requests.room import RoomStateActionRequest
from app.services.admin_pricing_service import resolve_active_billing_config
from app.services.billing_engine import RoomBillingSession
from app.services.entitlement_guard import EntitlementGuard
from app.services.room_service import RoomService, estimate_burn_rate_per_min
from app.services.tts_pipeline import RealtimeTtsPipeline
from app.utils.credits import ZERO_CREDITS
from app.utils.time import ensure_utc
from app.ws.audio_ingest import AudioIngestService, AudioIngestSession, IngestStateSnapshot
from app.ws.handshake import (
    WS_CLOSE_CONFLICT,
    WS_CLOSE_SERVICE_RESTART,
    WS_CLOSE_SERVICE_UNAVAILABLE,
    authenticate_host_or_reject,
    extract_bearer_token,
    get_ws_session_factory,
    load_room_or_reject,
    reject_with_close_code,
)
from app.ws.subtitle_bus import build_subtitle_publisher

logger = logging.getLogger(__name__)

router = APIRouter(tags=["WebSocket Audio Ingest"])


@dataclass(frozen=True, slots=True)
class _IngestContext:
    """Everything the ingest session needs from PostgreSQL, loaded during the handshake."""

    room: Room
    entitlements: PlanEntitlements
    wallet: Wallet | None
    prior_duration_seconds: int
    active_pricing: BillingConfig


async def _prior_duration_seconds(redis_client: aioredis.Redis, room: Room, now: float) -> int:
    """Billed seconds before this connection: stored total plus the live segment so far."""
    prior = int(room.total_duration_sec or 0)
    seg_started_ts: float | None = None
    try:
        raw_seg = await redis_client.hget(f"room:{{{room.id}}}:state", "segmentStartedAt")
        if raw_seg is not None:
            seg_started_ts = float(raw_seg)
    except (RedisError, ValueError, TypeError):
        seg_started_ts = None
    if seg_started_ts is not None:
        return prior + max(0, int(now - seg_started_ts))
    if room.started_at is not None:
        total_since_start = max(0, int(now - ensure_utc(room.started_at).timestamp()))
        return max(prior, total_since_start)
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
        active_pricing=await resolve_active_billing_config(
            redis_client,
            AdminRepository(session=db),
        ),
    )


async def _start_billing_session(
    ctx: _IngestContext,
    host_id: str,
    redis_client: aioredis.Redis,
    session_factory: async_sessionmaker[AsyncSession],
) -> RoomBillingSession:
    """Create the per-second billing session and seed it with the wallet's buckets."""
    entitlements = ctx.entitlements
    wallet = ctx.wallet
    max_minutes = entitlements.max_room_duration_minutes
    target_lang_count = len(ctx.room.target_languages or [])
    active_pricing = getattr(ctx, "active_pricing", None) or get_settings().billing
    billing_session = RoomBillingSession(
        room_id=ctx.room.id,
        host_id=host_id,
        redis_client=redis_client,
        session_factory=session_factory,
        baseline_burn_rate_per_min=estimate_burn_rate_per_min(
            mode=ctx.room.mode,
            target_lang_count=target_lang_count,
            allow_tts=entitlements.allow_tts,
            pricing=active_pricing,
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
        target_lang_count=target_lang_count,
        pricing=active_pricing,
    )
    try:
        await billing_session.initialize(
            promo_credits=wallet.promo_credits if wallet is not None else ZERO_CREDITS,
            plan_credits=wallet.plan_credits if wallet is not None else ZERO_CREDITS,
            topup_credits=wallet.topup_credits if wallet is not None else ZERO_CREDITS,
            version=wallet.version if wallet is not None else 0,
        )
    except BaseException:
        with contextlib.suppress(Exception):
            await billing_session.release(
                check_room_lifecycle=False,
                force_release_room=True,
            )
        raise
    return billing_session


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


async def _claim_ingest_owner_or_reject(
    websocket: WebSocket,
    ingest_service: AudioIngestService,
    room_id: str,
    owner_id: str,
    last_committed_seq: int,
) -> IngestStateSnapshot | None:
    """Take the single-speaker lock (superseding any older connection) and read resume state."""
    try:
        previous_owner = await ingest_service.claim_owner_lock(room_id, owner_id)
        if previous_owner is not None and previous_owner != owner_id:
            logger.info("Ingest for room %s taken over from an older connection", room_id)
        return await ingest_service.read_state(
            room_id,
            client_last_committed_seq=last_committed_seq,
        )
    except RedisError:
        await ingest_service.release_owner_lock(room_id, owner_id)
        await reject_with_close_code(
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
        initial_last_frame_at_ms=initial_state.last_frame_at_ms,
        source_lang=room.source_language,
        target_langs=list(room.target_languages),
        session_started_at=room.started_at,
        transcribe_client=get_transcribe_client(),
        translate_client=get_translate_client(),
        appsync_client=get_appsync_client(),
        subtitle_publisher=build_subtitle_publisher(redis_client),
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
        drain_utterance_timeout_seconds=settings.audio_ingest.drain_utterance_timeout_seconds,
        handover_close_grace_seconds=settings.audio_ingest.handover_close_grace_seconds,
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
    if get_drain_coordinator().is_draining:
        await reject_with_close_code(websocket, WS_CLOSE_SERVICE_RESTART, "Server shutting down")
        return

    resolved_token = extract_bearer_token(websocket, token)

    # Open a short-lived DB session strictly for handshake auth & room validation so a long
    # WebSocket session never holds a PostgreSQL connection from the pool.
    async with session_factory() as db:
        host_user = await authenticate_host_or_reject(websocket, resolved_token, redis_client, db)
        if host_user is None:
            return
        room = await load_room_or_reject(websocket, db, room_id, host_user.id)
        if room is None:
            return
        if room.status != "ACTIVE":
            await reject_with_close_code(
                websocket,
                WS_CLOSE_CONFLICT,
                f"Room must be ACTIVE to ingest audio (current: {room.status})",
            )
            return
        ctx = await _load_ingest_context(db, redis_client, room, host_user.id)

    ingest_settings = get_settings().audio_ingest
    ingest_service = AudioIngestService(
        redis_client=redis_client,
        binary_redis_client=binary_redis_client,
        stream_maxlen=ingest_settings.stream_maxlen,
        state_ttl_seconds=ingest_settings.state_ttl_seconds,
        transcript_ttl_seconds=ingest_settings.transcript_ttl_seconds,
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

    drain_coordinator = get_drain_coordinator()
    billing_session: RoomBillingSession | None = None
    session: AudioIngestSession | None = None
    session_ran = False
    try:
        billing_session = await _start_billing_session(
            ctx, host_user.id, redis_client, session_factory
        )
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
        drain_coordinator.register_ingest_session(session)
        logger.info("Audio ingest WS connected for room %s by host %s", room_id, host_user.id)
        session_ran = True
        await session.run(websocket)
    finally:
        if session is not None:
            drain_coordinator.unregister_ingest_session(session)
        if billing_session is not None and not session_ran:
            with contextlib.suppress(Exception):
                await billing_session.release()
        await ingest_service.release_owner_lock(room_id, owner_id)
        if billing_session is not None:
            with contextlib.suppress(Exception):
                await billing_session.release_redis_if_inactive()
        if session is not None:
            logger.info(
                "Audio ingest WS closed for room %s (frames=%d, lastSeq=%d)",
                room_id,
                session.frames_ingested,
                session.last_received_seq,
            )
