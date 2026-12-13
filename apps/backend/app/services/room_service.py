"""Room Lifecycle, Guest Ephemeral Auth, Presence, and Hot-Config Service (EP04-S2..S4).

Implements FR-106 and FR-201..FR-205:
- EntitlementGuard + 10-minute minimum Credit balance pre-flight checks (+ create lock)
- Room creation in IDLE Mic Check Lobby mode (0 Cr) with bcrypt passcode & QR generation
- Guest room lookup (410 Gone when ended), passcode brute-force rate limit & 429 maxListeners
- Atomic Redis Lua scripts for listener presence, 45s TTL auto-pruning & tts_count sync
- Hot-config (target languages, listener download permission) + AppSync CONFIG_UPDATED
- Room state machine (IDLE -> ACTIVE <-> PAUSED -> ENDED) with FREE 15m cap & 5m RESUME balance
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import json
import logging
import secrets
import time
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, cast

import redis.asyncio as aioredis
import segno
from redis.exceptions import RedisError, ResponseError
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import BillingConfig, get_settings
from app.core.exceptions import (
    InsufficientCreditsToOpenRoomException,
    InsufficientCreditsToResumeException,
    InvalidPasscodeException,
    InvalidRoomStateTransitionException,
    ListenerLanguageNotEnabledException,
    ListenerNotAuthorizedForRoomException,
    OneOnOneModeLanguageLimitException,
    PasscodeRateLimitedException,
    PasscodeRequiredException,
    RoomAccessForbiddenException,
    RoomAlreadyEndedActionException,
    RoomAuthenticationRequiredException,
    RoomCapacityExceededException,
    RoomConfigLockedException,
    RoomCreationConflictException,
    RoomDurationLimitReachedException,
    RoomEndedException,
    RoomNotFoundException,
    RoomNotOwnedByHostException,
    ServiceUnavailableException,
    TargetLanguageIncludesSourceException,
    TranscriptArchiveMissingException,
    TranscriptDeletedException,
    TranscriptDownloadNotAllowedException,
    TranscriptLanguageNotAvailableException,
    TranscriptNotFoundException,
    TranscriptNotReadyException,
    UnsupportedQrFormatException,
    WalletBalanceExhaustedException,
)
from app.core.security import (
    EPHEMERAL_LISTENER_EXPIRE_HOURS,
    create_ephemeral_listener_token,
    hash_password,
    verify_password,
)
from app.integrations.appsync import (
    AppSyncClient,
    NoOpAppSyncClient,
    get_appsync_client,
    get_or_create_room_channel_secret,
)
from app.integrations.s3 import S3Client, get_s3_client
from app.models.room import Room, RoomTranscript
from app.models.user import User
from app.models.wallet import Wallet
from app.repositories.admin_repository import AdminRepository
from app.repositories.room_repository import ENDED_ROOM_STATUSES, RoomRepository
from app.repositories.wallet_repository import WalletRepository
from app.schemas.entitlements import PlanEntitlements
from app.schemas.requests.room import (
    CreateRoomRequest,
    HeartbeatRequest,
    JoinRoomRequest,
    RoomStateActionRequest,
    UpdateRoomLanguagesRequest,
    UpdateRoomPermissionsRequest,
)
from app.schemas.responses.room import (
    DuplexRoutingInfo,
    HeartbeatResponse,
    JoinRoomResponse,
    RealtimeTransportConfig,
    RoomCheckResponse,
    RoomLanguageOption,
    RoomListResponse,
    RoomResponse,
    TranscriptDownloadResponse,
)
from app.services.admin_pricing_service import resolve_active_billing_config
from app.services.billing_engine import compute_room_rate_per_min
from app.services.entitlement_guard import EntitlementGuard
from app.services.listener_presence import (
    LISTENER_PRESENCE_TTL_SECONDS,
    LUA_PRUNE_HELPER,
    lang_count_key,
    listener_meta_key,
    listeners_key,
    prune_and_count_listeners,
    prune_and_count_listeners_fallback,
    tts_count_key,
)
from app.services.transcript_archive import TranscriptArchive, transcript_export_key
from app.services.transcript_log import TranscriptLog
from app.services.transcript_retention import TranscriptRetentionService
from app.utils.credits import TWO_DP
from app.utils.time import ensure_utc
from app.ws.audio_ingest import ingest_state_hash_key
from app.ws.subtitle_bus import (
    AppSyncFanoutSubtitlePublisher,
    SubtitlePublisher,
    build_subtitle_publisher,
)

logger = logging.getLogger(__name__)

# Billing pre-flight estimation constants (DOC-01-BRD §5 & EP07-S1)
MIN_PREFLIGHT_MINUTES = Decimal("10")
MIN_RESUME_MINUTES = Decimal("5")

ROOM_CODE_MAX_RETRIES = 5
CREATE_ROOM_LOCK_TTL_SECONDS = 10
PASSCODE_MAX_FAILURES = 5
PASSCODE_LOCKOUT_SECONDS = 300

ENDED_STATUSES: frozenset[str] = ENDED_ROOM_STATUSES

# Neural TTS supported language codes (Amazon Polly + Azure AI Speech vi-VN/th-TH/id-ID)
TTS_SUPPORTED_LANGUAGES: frozenset[str] = frozenset(
    {
        "vi-VN",
        "en-US",
        "en-GB",
        "ja-JP",
        "ko-KR",
        "zh-CN",
        "fr-FR",
        "de-DE",
        "es-ES",
        "th-TH",
        "id-ID",
        "pt-BR",
        "ru-RU",
        "ar-SA",
    }
)

_LUA_JOIN_ATOMIC = (
    LUA_PRUNE_HELPER
    + """
prune_stale(KEYS[1], KEYS[2], KEYS[3], KEYS[4], tonumber(ARGV[1]))
local current = redis.call('ZCARD', KEYS[1])
local max_listeners = tonumber(ARGV[2])
if current >= max_listeners then
  return -1
end
redis.call('ZADD', KEYS[1], tonumber(ARGV[3]), ARGV[4])
redis.call('HSET', KEYS[2], ARGV[4], ARGV[5])
local next_lang = ARGV[6] or ''
if next_lang ~= '' then
  redis.call('HINCRBY', KEYS[4], next_lang, 1)
end
return redis.call('ZCARD', KEYS[1])
"""
)

# Keep the EARLIEST PAUSE since the speaker was last seen online: a PAUSE/RESUME/PAUSE while
# the Host is offline must end the backfill window at the first PAUSE, not the last.
_LUA_SET_PAUSED_AT = """
local cur = tonumber(redis.call('HGET', KEYS[1], 'pausedAtMs'))
local seen = tonumber(redis.call('HGET', KEYS[2], 'ingest_seen_at_ms')) or 0
if (not cur) or cur < seen then
  redis.call('HSET', KEYS[1], 'pausedAtMs', ARGV[1])
end
return 1
"""

_LUA_HGET_AND_HDEL = """
local val = redis.call('HGET', KEYS[1], ARGV[1])
if val then
  redis.call('HDEL', KEYS[1], ARGV[1])
end
return val
"""

_LUA_HEARTBEAT_ATOMIC = (
    LUA_PRUNE_HELPER
    + """
prune_stale(KEYS[1], KEYS[2], KEYS[3], KEYS[4], tonumber(ARGV[1]))
local lid = ARGV[4]
local existing_score = redis.call('ZSCORE', KEYS[1], lid)
local max_listeners = tonumber(ARGV[2])
if not existing_score then
  local current = redis.call('ZCARD', KEYS[1])
  if current >= max_listeners then
    return -1
  end
end
local prev_raw = redis.call('HGET', KEYS[2], lid)
local prev_tts = false
local prev_lang = ''
if prev_raw then
  local ok, prev_meta = pcall(cjson.decode, prev_raw)
  if ok and prev_meta then
    prev_tts = (prev_meta['ttsEnabled'] == true)
    prev_lang = tostring(prev_meta['preferredLang'] or '')
  end
end
local next_tts = (ARGV[6] == '1')
local next_lang = ARGV[7]
if prev_tts ~= next_tts or (prev_tts and prev_lang ~= next_lang) then
  if prev_tts and prev_lang ~= '' then
    local dec = redis.call('HINCRBY', KEYS[3], prev_lang, -1)
    if dec < 0 then redis.call('HSET', KEYS[3], prev_lang, 0) end
  end
  if next_tts and next_lang ~= '' then
    redis.call('HINCRBY', KEYS[3], next_lang, 1)
  end
end
if not existing_score then
  if next_lang ~= '' then
    redis.call('HINCRBY', KEYS[4], next_lang, 1)
  end
elseif prev_lang ~= next_lang then
  if prev_lang ~= '' then
    local lc = redis.call('HINCRBY', KEYS[4], prev_lang, -1)
    if lc <= 0 then redis.call('HDEL', KEYS[4], prev_lang) end
  end
  if next_lang ~= '' then
    redis.call('HINCRBY', KEYS[4], next_lang, 1)
  end
end
redis.call('ZADD', KEYS[1], tonumber(ARGV[3]), lid)
redis.call('HSET', KEYS[2], lid, ARGV[5])
return redis.call('ZCARD', KEYS[1])
"""
)


def normalize_room_code(raw_code: str) -> str:
    """Normalize a user-entered room code into canonical 'XXX-XXX' form."""
    compact = raw_code.strip().upper().replace(" ", "").replace("-", "")
    if len(compact) == 6 and compact.isdigit():
        return f"{compact[:3]}-{compact[3:]}"
    return raw_code.strip().upper()


def generate_room_code() -> str:
    """Generate a cryptographically random 6-digit room share code ('XXX-XXX')."""
    value = secrets.randbelow(900000) + 100000
    return f"{value // 1000:03d}-{value % 1000:03d}"


def estimate_burn_rate_per_min(
    *,
    mode: str,
    target_lang_count: int,
    allow_tts: bool,
    pricing: BillingConfig | None = None,
) -> Decimal:
    """Return fixed Credits/min rate: 5 Cr/min for 1 target lang + 2 Cr/min per extra lang."""
    _ = (mode, allow_tts)
    return compute_room_rate_per_min(target_lang_count, pricing)


class RoomService:
    """Coordinates room creation, guest ephemeral access, presence, hot-config, and state."""

    def __init__(
        self,
        *,
        room_repo: RoomRepository,
        wallet_repo: WalletRepository,
        entitlement_guard: EntitlementGuard,
        redis_client: aioredis.Redis | None = None,
        appsync_client: AppSyncClient | None = None,
        subtitle_publisher: SubtitlePublisher | None = None,
        s3_client: S3Client | None = None,
    ) -> None:
        self.room_repo = room_repo
        self.wallet_repo = wallet_repo
        self.entitlement_guard = entitlement_guard
        self.redis = redis_client
        self.appsync = appsync_client or get_appsync_client()
        base_pub = subtitle_publisher or build_subtitle_publisher(redis_client)
        if (
            appsync_client is not None
            and not isinstance(appsync_client, NoOpAppSyncClient)
            and not isinstance(base_pub, AppSyncFanoutSubtitlePublisher)
        ):
            base_pub = AppSyncFanoutSubtitlePublisher(base_pub, appsync_client, redis_client)
        self.subtitle_publisher = base_pub
        self.s3 = s3_client or get_s3_client()

    # ------------------------------------------------------------------
    # Redis key helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _listeners_key(room_id: str) -> str:
        return listeners_key(room_id)

    @staticmethod
    def _listener_meta_key(room_id: str) -> str:
        return listener_meta_key(room_id)

    @staticmethod
    def _tts_count_key(room_id: str) -> str:
        return tts_count_key(room_id)

    @staticmethod
    def _lang_count_key(room_id: str) -> str:
        return lang_count_key(room_id)

    @staticmethod
    def _active_langs_key(room_id: str) -> str:
        return f"room:{{{room_id}}}:active_target_langs"

    @staticmethod
    def _room_state_key(room_id: str) -> str:
        return f"room:{{{room_id}}}:state"

    @staticmethod
    def _create_lock_key(host_id: str) -> str:
        return f"lock:create_room:{host_id}"

    @staticmethod
    def _passcode_fail_key(room_code: str, client_ip: str) -> str:
        return f"room:{{{room_code}}}:passcode_fail:{client_ip}"

    @staticmethod
    def _build_join_url(room_code: str) -> str:
        settings = get_settings()
        base = settings.stripe.frontend_base_url.rstrip("/")
        return f"{base}/r/{room_code}"

    # ------------------------------------------------------------------
    # EP04-S2: Create, List, Detail, QR
    # ------------------------------------------------------------------
    async def create_room(self, host: User, payload: CreateRoomRequest) -> RoomResponse:
        """Validate entitlements & 10-minute credit balance, then create room in IDLE lobby."""
        # 1. Plan entitlement checks (403 UPGRADE_REQUIRED on violation)
        resolved = await self.entitlement_guard.require_room_mode(host.id, payload.mode)
        await self.entitlement_guard.require_limit(
            host.id, "maxTargetLangs", len(payload.target_langs)
        )
        if payload.passcode:
            await self.entitlement_guard.require_feature(host.id, "allowRoomPasscode")
        if payload.allow_listener_download:
            await self.entitlement_guard.require_feature(host.id, "allowListenerDownload")

        # 2. Pre-flight Credit balance check (>= 10 estimated minutes) -> 402 Payment Required
        active_pricing = await self._resolve_billing_config()
        burn_rate = estimate_burn_rate_per_min(
            mode=payload.mode,
            target_lang_count=len(payload.target_langs),
            allow_tts=resolved.entitlements.allow_tts,
            pricing=active_pricing,
        )
        required_credits = (burn_rate * MIN_PREFLIGHT_MINUTES).quantize(
            TWO_DP, rounding=ROUND_HALF_UP
        )
        wallet = await self.wallet_repo.get_by_host_id(host.id)
        available_credits = wallet.total_credits if wallet is not None else Decimal("0.00")
        if available_credits < required_credits:
            raise InsufficientCreditsToOpenRoomException(
                message=(
                    f"Insufficient credits to open room. Need at least {required_credits:.2f} Cr "
                    f"(10 min estimate), available {available_credits:.2f} Cr."
                ),
                details={
                    "requiredCredits": f"{required_credits:.2f}",
                    "availableCredits": f"{available_credits:.2f}",
                    "estimatedBurnRatePerMinCredits": f"{burn_rate:.2f}",
                },
            )

        # 3. Hash passcode off the event loop (bcrypt is CPU-bound)
        passcode_hash: str | None = None
        if payload.passcode:
            passcode_hash = await asyncio.to_thread(hash_password, payload.passcode)

        # 4. Acquire short per-host lock to enforce maxConcurrentRooms under concurrency
        lock_acquired = await self._acquire_create_lock(host.id)
        try:
            open_rooms = await self.room_repo.count_open_rooms_by_host(host.id)
            await self.entitlement_guard.require_limit(
                host.id, "maxConcurrentRooms", open_rooms + 1
            )

            room_id = f"rm_{uuid.uuid4().hex[:16]}"
            host_token_hash = hashlib.sha256(
                f"{room_id}:{host.id}:{secrets.token_hex(16)}".encode()
            ).hexdigest()

            room: Room | None = None
            for _ in range(ROOM_CODE_MAX_RETRIES):
                candidate_code = generate_room_code()
                candidate = Room(
                    id=room_id,
                    host_id=host.id,
                    room_code=candidate_code,
                    title=payload.title,
                    mode=payload.mode,
                    source_language=payload.source_lang,
                    target_languages=list(payload.target_langs),
                    max_listeners=resolved.entitlements.max_listeners,
                    allow_listener_download=payload.allow_listener_download,
                    status="IDLE",
                    host_token_hash=host_token_hash,
                    listener_passcode=passcode_hash,
                )
                try:
                    async with self.room_repo.session.begin_nested():
                        room = await self.room_repo.create(candidate)
                    break
                except IntegrityError:
                    continue

            if room is None:
                raise RoomCreationConflictException()
        finally:
            if lock_acquired:
                await self._release_create_lock(host.id)

        await self._sync_room_config_to_redis(
            room,
            max_duration_minutes=resolved.entitlements.max_room_duration_minutes,
        )
        return self._to_room_response(
            room,
            active_listeners=0,
            allow_tts=resolved.entitlements.allow_tts,
            max_duration_minutes=resolved.entitlements.max_room_duration_minutes,
            pricing=active_pricing,
        )

    async def list_host_rooms(
        self,
        host: User,
        *,
        status: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> RoomListResponse:
        """List rooms created by the authenticated Host with optional status filter."""
        normalized_status = status.strip().upper() if status else None
        resolved = await self.entitlement_guard.get_entitlements(host.id)
        rooms = await self.room_repo.list_by_host(
            host.id,
            skip=offset,
            limit=limit,
            status=normalized_status,
        )
        total = await self.room_repo.count_by_host(host.id, status=normalized_status)

        active_pricing = await self._resolve_billing_config()
        items: list[RoomResponse] = []
        for room in rooms:
            active_count = (
                await self._prune_and_count_listeners(room.id)
                if room.status in ("IDLE", "ACTIVE", "PAUSED")
                else 0
            )
            items.append(
                self._to_room_response(
                    room,
                    active_listeners=active_count,
                    allow_tts=resolved.entitlements.allow_tts,
                    max_duration_minutes=resolved.entitlements.max_room_duration_minutes,
                    pricing=active_pricing,
                )
            )
        return RoomListResponse(items=items, total=total, limit=limit, offset=offset)

    async def _require_authorized_room(
        self,
        room_id: str,
        *,
        host_id: str | None = None,
        listener_room_id: str | None = None,
    ) -> Room:
        room = await self._require_room(room_id)
        if host_id is not None:
            if room.host_id != host_id:
                raise RoomAccessForbiddenException()
        elif listener_room_id is not None:
            if listener_room_id != room.id:
                raise ListenerNotAuthorizedForRoomException()
        else:
            raise RoomAuthenticationRequiredException()
        return room

    async def get_room_detail(
        self,
        room_id: str,
        *,
        host_id: str | None = None,
        listener_room_id: str | None = None,
    ) -> RoomResponse:
        """Fetch full room details for the owning Host or an authorized Listener."""
        room = await self._require_authorized_room(
            room_id,
            host_id=host_id,
            listener_room_id=listener_room_id,
        )

        resolved = await self.entitlement_guard.get_entitlements(room.host_id)
        active_count = (
            await self._prune_and_count_listeners(room.id)
            if room.status in ("IDLE", "ACTIVE", "PAUSED")
            else 0
        )
        return self._to_room_response(
            room,
            active_listeners=active_count,
            allow_tts=resolved.entitlements.allow_tts,
            max_duration_minutes=resolved.entitlements.max_room_duration_minutes,
            pricing=await self._resolve_billing_config(),
        )
    async def generate_room_qr(
        self,
        host: User,
        room_id: str,
        *,
        fmt: str = "svg",
    ) -> tuple[bytes, str]:
        """Generate a shareable QR code (SVG or PNG) encoding the room join URL."""
        room = await self._require_owned_room(host.id, room_id)
        room_code = room.room_code or room.id
        join_url = self._build_join_url(room_code)
        normalized_fmt = fmt.strip().lower()
        if normalized_fmt not in ("svg", "png"):
            raise UnsupportedQrFormatException()

        def _render() -> tuple[bytes, str]:
            qr = segno.make(join_url, error="m")
            buf = io.BytesIO()
            if normalized_fmt == "svg":
                qr.save(buf, kind="svg", scale=6, border=2, xmldecl=False)
                return buf.getvalue(), "image/svg+xml"
            qr.save(buf, kind="png", scale=8, border=2)
            return buf.getvalue(), "image/png"

        return await asyncio.to_thread(_render)

    # ------------------------------------------------------------------
    # EP04-S3: Guest Check, Join, Ephemeral Auth, Heartbeat
    # ------------------------------------------------------------------
    async def check_room_code(self, raw_code: str) -> RoomCheckResponse:
        """Public pre-join lookup by room code (TASK-ROOM-05; 410 Gone if ended)."""
        room_code = normalize_room_code(raw_code)
        room = await self.room_repo.get_by_room_code(room_code)
        if room is None:
            raise RoomNotFoundException(f"Room '{room_code}' not found")
        if room.status in ENDED_STATUSES:
            raise RoomEndedException()

        resolved = await self.entitlement_guard.get_entitlements(room.host_id)
        active_count = await self._prune_and_count_listeners(room.id)
        return self._to_room_check_response(
            room,
            active_listeners=active_count,
            allow_tts=resolved.entitlements.allow_tts,
        )

    async def join_room(
        self,
        payload: JoinRoomRequest,
        *,
        client_ip: str = "unknown",
    ) -> JoinRoomResponse:
        """Verify room passcode & capacity atomically, mint 4h Ephemeral JWT."""
        room_code = normalize_room_code(payload.room_code)
        room = await self.room_repo.get_by_room_code(room_code)
        if room is None:
            raise RoomNotFoundException(f"Room '{room_code}' not found")
        if room.status in ENDED_STATUSES:
            raise RoomEndedException()

        if room.listener_passcode:
            await self._check_passcode_rate_limit(room_code, client_ip)
            if not payload.passcode:
                raise PasscodeRequiredException()
            valid = await asyncio.to_thread(
                verify_password, payload.passcode, room.listener_passcode
            )
            if not valid:
                await self._record_passcode_failure(room_code, client_ip)
                raise InvalidPasscodeException()
            await self._clear_passcode_failures(room_code, client_ip)

        target_langs = list(room.target_languages or [])
        preferred_lang = payload.preferred_lang
        if not preferred_lang or preferred_lang not in target_langs:
            preferred_lang = target_langs[0] if target_langs else room.source_language

        listener_id = f"lst_{uuid.uuid4().hex[:16]}"
        new_active_count = await self._join_listener_atomic(
            room_id=room.id,
            max_listeners=room.max_listeners,
            listener_id=listener_id,
            display_name=payload.display_name,
            preferred_lang=preferred_lang,
        )
        if new_active_count < 0:
            raise RoomCapacityExceededException(max_listeners=room.max_listeners)

        ephemeral_token = create_ephemeral_listener_token(
            listener_id=listener_id,
            room_id=room.id,
            display_name=payload.display_name,
            preferred_lang=preferred_lang,
        )

        resolved = await self.entitlement_guard.get_entitlements(room.host_id)
        settings = get_settings()
        realtime: RealtimeTransportConfig | None = None
        channel_prefix = f"rooms/{room.id}/lang/"
        if (
            settings.appsync.realtime_url
            and settings.appsync.api_key
            and self.redis is not None
            and not isinstance(self.appsync, NoOpAppSyncClient)
        ):
            channel_secret = await get_or_create_room_channel_secret(self.redis, room.id)
            channel_prefix = f"/rooms/{room.id}/{channel_secret}"
            realtime = RealtimeTransportConfig(
                realtime_url=settings.appsync.realtime_url,
                api_key=settings.appsync.api_key,
                channel_prefix=channel_prefix,
            )
        room_check = self._to_room_check_response(
            room,
            active_listeners=new_active_count,
            allow_tts=resolved.entitlements.allow_tts,
        )
        return JoinRoomResponse(
            room_id=room.id,
            room_code=room.room_code or room_code,
            listener_id=listener_id,
            display_name=payload.display_name,
            preferred_lang=preferred_lang,
            ephemeral_token=ephemeral_token,
            expires_in=EPHEMERAL_LISTENER_EXPIRE_HOURS * 3600,
            app_sync_endpoint=settings.appsync.endpoint_url or "wss://localhost:8000/appsync",
            channel_prefix=channel_prefix,
            realtime=realtime,
            room=room_check,
        )

    async def listener_heartbeat(
        self,
        *,
        room_id: str,
        listener_id: str,
        display_name: str,
        default_lang: str,
        payload: HeartbeatRequest,
    ) -> HeartbeatResponse:
        """Refresh listener presence TTL (90s), enforce maxListeners & allowTts atomically."""
        room = await self._require_room(room_id)
        if room.status in ENDED_STATUSES:
            raise RoomEndedException()

        target_langs = list(room.target_languages or [])
        if payload.preferred_lang is not None and payload.preferred_lang not in target_langs:
            raise ListenerLanguageNotEnabledException(
                f"Language '{payload.preferred_lang}' is not enabled in this room"
            )

        existing_meta = await self._get_listener_meta(room.id, listener_id)
        prev_lang = (
            str(existing_meta.get("preferredLang"))
            if existing_meta and existing_meta.get("preferredLang") in target_langs
            else (
                default_lang
                if default_lang in target_langs
                else (target_langs[0] if target_langs else room.source_language)
            )
        )
        prev_tts = bool(existing_meta.get("ttsEnabled")) if existing_meta else False

        next_lang = payload.preferred_lang or prev_lang
        requested_tts = prev_tts if payload.tts_enabled is None else payload.tts_enabled

        # Enforce host plan allowTts entitlement & language TTS support
        resolved = await self.entitlement_guard.get_entitlements(room.host_id)
        tts_allowed = resolved.entitlements.allow_tts and (next_lang in TTS_SUPPORTED_LANGUAGES)
        next_tts = bool(requested_tts and tts_allowed)

        active_count = await self._heartbeat_listener_atomic(
            room_id=room.id,
            max_listeners=room.max_listeners,
            listener_id=listener_id,
            display_name=display_name,
            preferred_lang=next_lang,
            tts_enabled=next_tts,
        )
        if active_count < 0:
            raise RoomCapacityExceededException(max_listeners=room.max_listeners)

        return HeartbeatResponse(
            room_id=room.id,
            listener_id=listener_id,
            active_listeners=active_count,
            ttl_seconds=LISTENER_PRESENCE_TTL_SECONDS,
        )

    # ------------------------------------------------------------------
    # EP04-S4: Pre-start config (locked once started) & Room State Machine
    # ------------------------------------------------------------------
    @staticmethod
    def _ensure_config_editable(room: Room) -> None:
        """Reject config edits once the session left the IDLE lobby.

        Languages and permissions feed the STT/MT/TTS pipeline snapshot taken at START, so
        changing them mid-session (ACTIVE/PAUSED) or after it ended would desync workers.
        """
        if room.status != "IDLE":
            raise RoomConfigLockedException()

    async def update_languages(
        self,
        host: User,
        room_id: str,
        payload: UpdateRoomLanguagesRequest,
    ) -> RoomResponse:
        """Update target languages while the room is still in the IDLE lobby (FR-203)."""
        room = await self._require_owned_room(host.id, room_id, for_update=True)
        self._ensure_config_editable(room)
        if room.source_language in payload.target_langs:
            raise TargetLanguageIncludesSourceException()
        if room.mode == "1_ON_1" and len(payload.target_langs) > 1:
            raise OneOnOneModeLanguageLimitException()

        resolved = await self.entitlement_guard.require_limit(
            host.id, "maxTargetLangs", len(payload.target_langs)
        )
        room.target_languages = list(payload.target_langs)
        await self.room_repo.update(room)
        await self._sync_room_config_to_redis(
            room,
            max_duration_minutes=resolved.entitlements.max_room_duration_minutes,
        )
        await self._broadcast_room_event(
            room.id,
            event_type="CONFIG_UPDATED",
            payload={
                "targetLangs": room.target_languages,
                "allowListenerDownload": room.allow_listener_download,
            },
        )
        active_count = await self._prune_and_count_listeners(room.id)
        return self._to_room_response(
            room,
            active_listeners=active_count,
            allow_tts=resolved.entitlements.allow_tts,
            max_duration_minutes=resolved.entitlements.max_room_duration_minutes,
            pricing=await self._resolve_billing_config(),
        )

    async def update_permissions(
        self,
        host: User,
        room_id: str,
        payload: UpdateRoomPermissionsRequest,
    ) -> RoomResponse:
        """Update listener permissions such as transcript download while IDLE (TASK-ROOM-08)."""
        room = await self._require_owned_room(host.id, room_id, for_update=True)
        self._ensure_config_editable(room)

        if payload.allow_listener_download:
            resolved = await self.entitlement_guard.require_feature(
                host.id, "allowListenerDownload"
            )
        else:
            resolved = await self.entitlement_guard.get_entitlements(host.id)

        room.allow_listener_download = payload.allow_listener_download
        await self.room_repo.update(room)
        await self._sync_room_config_to_redis(
            room,
            max_duration_minutes=resolved.entitlements.max_room_duration_minutes,
        )
        await self._broadcast_room_event(
            room.id,
            event_type="CONFIG_UPDATED",
            payload={
                "targetLangs": room.target_languages,
                "allowListenerDownload": room.allow_listener_download,
            },
        )
        active_count = await self._prune_and_count_listeners(room.id)
        return self._to_room_response(
            room,
            active_listeners=active_count,
            allow_tts=resolved.entitlements.allow_tts,
            max_duration_minutes=resolved.entitlements.max_room_duration_minutes,
            pricing=await self._resolve_billing_config(),
        )

    async def list_transcript_segments(
        self,
        room_id: str,
        *,
        host_id: str | None,
        listener_room_id: str | None,
        lang: str | None,
        after_seq: int,
        limit: int,
    ) -> tuple[str, list[dict[str, object]]]:
        """Return `(resolved_lang, segments)` from Redis (live/pending) or S3 (exported)."""
        room = await self._require_authorized_room(
            room_id,
            host_id=host_id,
            listener_room_id=listener_room_id,
        )
        target_langs = list(room.target_languages or [])
        resolved_lang = lang or (target_langs[0] if target_langs else room.source_language)
        latest = room.transcripts[-1] if room.transcripts else None
        if latest is not None:
            if latest.export_status == "DELETED" or (
                latest.expires_at is not None and ensure_utc(latest.expires_at) <= datetime.now(UTC)
            ):
                return resolved_lang, []
            if latest.export_status == "READY":
                if not latest.s3_key_master:
                    raise TranscriptArchiveMissingException()
                segments = await TranscriptArchive(self.s3).read_segments(
                    latest.s3_key_master,
                    room_id=room_id,
                    lang=resolved_lang,
                    after_seq=after_seq,
                    limit=limit,
                )
                return resolved_lang, segments

        if self.redis is None:
            return resolved_lang, []
        store = TranscriptLog(redis_client=self.redis)
        segments = await store.list_segments(
            room_id,
            lang=resolved_lang,
            after_seq=after_seq,
            limit=limit,
        )
        return resolved_lang, segments

    async def delete_transcript(self, host: User, room_id: str) -> None:
        """Delete S3 transcript/summary artifacts and mark room transcript DELETED (FR-107)."""
        room = await self._require_owned_room(host.id, room_id, for_update=True)
        latest = room.transcripts[-1] if room.transcripts else None
        if latest is None:
            raise TranscriptNotFoundException()
        if latest.export_status == "DELETED":
            return
        retention = TranscriptRetentionService(
            session=self.room_repo.session,
            s3_client=self.s3,
            redis_client=self.redis,
        )
        await retention.purge(room.id, summary_s3_key=latest.summary_s3_key)
        self.room_repo.session.expire(room, ["transcripts"])
        await self.room_repo.session.commit()

    async def create_transcript_download(
        self,
        room_id: str,
        *,
        host_id: str | None,
        listener_room_id: str | None,
        fmt: str,
        lang: str | None,
        now: datetime | None = None,
    ) -> TranscriptDownloadResponse:
        """Validate access, readiness, plan snapshot, and language; return presigned S3 URL."""
        room = await self._require_authorized_room(
            room_id,
            host_id=host_id,
            listener_room_id=listener_room_id,
        )
        if listener_room_id is not None and not room.allow_listener_download:
            raise TranscriptDownloadNotAllowedException()

        current_time = ensure_utc(now) if now is not None else datetime.now(UTC)
        latest = self._require_ready_transcript(room, current_time)
        await self.entitlement_guard.require_export_format(
            room.host_id,
            fmt,
            granted_at_end=latest.export_formats,
        )
        resolved_lang = _resolve_export_language(room, fmt, lang)
        s3_key = transcript_export_key(
            room.id,
            fmt,
            resolved_lang if fmt in ("srt", "vtt") else None,
        )
        filename = _build_download_filename(room, fmt, resolved_lang)
        url = await self.s3.generate_presigned_download_url(
            s3_key,
            expires_in=3600,
            download_filename=filename,
        )
        return TranscriptDownloadResponse(download_url=url, expires_in_sec=3600)

    @staticmethod
    def _require_ready_transcript(room: Room, current_time: datetime) -> RoomTranscript:
        return require_ready_transcript(room, current_time)

    async def transition_state(
        self,
        host: User,
        room_id: str,
        payload: RoomStateActionRequest,
        *,
        reason: str | None = None,
    ) -> RoomResponse:
        """Execute strict room state transitions: START, PAUSE, RESUME, END_ROOM (FR-205).

        `reason` tags system-initiated transitions (e.g. `SPEAKER_OFFLINE`) in the broadcast
        so listeners can explain why the room stopped.
        """
        # Before the room row lock: the recovery flush locks the wallet, then the room.
        await self._recover_usage_journal(host.id, room_id)
        room = await self._require_owned_room(host.id, room_id, for_update=True)
        entitlements = (await self.entitlement_guard.get_entitlements(host.id)).entitlements
        max_duration_minutes = entitlements.max_room_duration_minutes
        now = datetime.now(UTC)
        action = payload.action

        if room.status in ENDED_STATUSES:
            raise RoomAlreadyEndedActionException()

        if action == "START":
            _require_room_status(room, "IDLE", action)
            await self._ensure_positive_balance(host.id)
            room.started_at = room.started_at or now
            await self._activate_room(host.id, room, now, action, max_duration_minutes)
        elif action == "PAUSE":
            await self._pause_room(room, now, max_duration_minutes, reason=reason)
        elif action == "RESUME":
            await self._ensure_can_resume(host.id, room, entitlements)
            await self._activate_room(host.id, room, now, action, max_duration_minutes)
        elif action == "END_ROOM":
            await self._end_room(
                host.id,
                room,
                now,
                retention_days=entitlements.transcript_retention_days,
                export_formats=entitlements.export_formats,
            )

        await self._refresh_transcript_log_ttl(room.id)

        active_count = (
            0 if room.status in ENDED_STATUSES else await self._prune_and_count_listeners(room.id)
        )
        return self._to_room_response(
            room,
            active_listeners=active_count,
            allow_tts=entitlements.allow_tts,
            max_duration_minutes=max_duration_minutes,
            pricing=await self._resolve_billing_config(),
        )

    async def _activate_room(
        self,
        host_id: str,
        room: Room,
        now: datetime,
        action: str,
        max_duration_minutes: int | None,
    ) -> None:
        """Shared START/RESUME step: go ACTIVE, open a billing segment and notify listeners."""
        room.status = "ACTIVE"
        await self.room_repo.update(room)
        await self._set_active_segment_start(room.id, now)
        await self._sync_room_config_to_redis(room, max_duration_minutes=max_duration_minutes)
        await self._ensure_redis_billing_wallet(host_id, room.id)
        await self._broadcast_room_event(
            room.id,
            event_type="ROOM_STATE_CHANGED",
            payload={"status": "ACTIVE", "action": action},
        )

    async def _ensure_can_resume(
        self, host_id: str, room: Room, entitlements: PlanEntitlements
    ) -> None:
        """RESUME guards: PAUSED state, plan duration cap, and 5 minutes of credits (ROOM-10)."""
        _require_room_status(room, "PAUSED", "RESUME")
        max_duration_minutes = entitlements.max_room_duration_minutes
        if (
            max_duration_minutes is not None
            and int(room.total_duration_sec) >= max_duration_minutes * 60
        ):
            raise RoomDurationLimitReachedException(
                f"Room reached the {max_duration_minutes}-minute limit for your plan"
            )
        burn_rate = estimate_burn_rate_per_min(
            mode=room.mode,
            target_lang_count=len(room.target_languages or []),
            allow_tts=entitlements.allow_tts,
            pricing=await self._resolve_billing_config(),
        )
        min_resume_credits = (burn_rate * MIN_RESUME_MINUTES).quantize(
            TWO_DP, rounding=ROUND_HALF_UP
        )
        await self._ensure_minimum_balance(host_id, min_resume_credits, minutes_label=5)

    async def _close_active_segment(self, room: Room, now: datetime) -> None:
        """Add the seconds of the current ACTIVE segment to the room's total duration."""
        elapsed = await self._consume_active_segment_seconds(
            room.id,
            now,
            fallback_start=room.started_at,
            already_accumulated_sec=int(room.total_duration_sec),
        )
        room.total_duration_sec = int(room.total_duration_sec) + elapsed

    async def _pause_room(
        self,
        room: Room,
        now: datetime,
        max_duration_minutes: int | None,
        *,
        reason: str | None = None,
    ) -> None:
        _require_room_status(room, "ACTIVE", "PAUSE")
        await self._close_active_segment(room, now)
        room.status = "PAUSED"
        await self.room_repo.update(room)
        await self._sync_room_config_to_redis(room, max_duration_minutes=max_duration_minutes)
        await self._set_paused_at(room.id, now)
        payload: dict[str, Any] = {
            "status": "PAUSED",
            "action": "PAUSE",
            "totalDurationSec": room.total_duration_sec,
        }
        if reason is not None:
            payload["reason"] = reason
        await self._broadcast_room_event(room.id, event_type="ROOM_STATE_CHANGED", payload=payload)

    async def _end_room(
        self,
        host_id: str,
        room: Room,
        now: datetime,
        *,
        retention_days: int = 7,
        export_formats: Sequence[str] = (),
    ) -> None:
        if room.status == "ACTIVE":
            await self._close_active_segment(room, now)
        room.status = "ENDED"
        room.ended_at = now
        await self.room_repo.update(room)
        await self.room_repo.ensure_transcript_outbox(
            room.id,
            now + timedelta(days=retention_days),
            export_formats=export_formats,
        )
        await self.room_repo.session.refresh(room, attribute_names=["transcripts"])
        await self._finalize_billing_on_end(room.id, host_id)
        await self._cleanup_room_redis(room.id)
        await self._broadcast_room_event(
            room.id,
            event_type="ROOM_ENDED",
            payload={
                "status": "ENDED",
                "totalDurationSec": room.total_duration_sec,
                "endedAt": now.isoformat(),
            },
        )

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------
    async def _require_room(self, room_id: str, *, for_update: bool = False) -> Room:
        room = (
            await self.room_repo.get_by_id_for_update(room_id)
            if for_update
            else await self.room_repo.get_by_id(room_id)
        )
        if room is None:
            raise RoomNotFoundException(f"Room '{room_id}' not found")
        return room

    async def _require_owned_room(
        self, host_id: str, room_id: str, *, for_update: bool = False
    ) -> Room:
        room = await self._require_room(room_id, for_update=for_update)
        if room.host_id != host_id:
            raise RoomNotOwnedByHostException()
        return room

    async def _ensure_redis_billing_wallet(self, host_id: str, room_id: str) -> None:
        if self.redis is None:
            return
        from app.services.billing_engine import RedisWalletLedger, seed_live_wallet_from_postgres

        async def load_wallet() -> Wallet | None:
            wallet = await self.wallet_repo.get_by_host_id(host_id)
            if wallet is not None:
                # A retry must see changes committed since this session first loaded the row.
                await self.wallet_repo.session.refresh(wallet)
            return wallet

        try:
            await seed_live_wallet_from_postgres(
                RedisWalletLedger(self.redis),
                host_id=host_id,
                room_id=room_id,
                load_wallet=load_wallet,
            )
        except RedisError as exc:
            logger.warning("Failed to seed Redis billing wallet for host %s: %s", host_id, exc)

    async def _recover_usage_journal(self, host_id: str, room_id: str) -> None:
        """Flush usage a crashed ingest session journaled in Redis but never flushed.

        Runs on every state change, so START/RESUME seed the live wallet from a PostgreSQL
        balance that includes it and END_ROOM bills it before the room closes. Recovering next
        to a live ingest session is safe: a claim is billed once whoever writes it. The journal
        key embeds the host id, so a caller who does not own the room finds nothing.
        """
        if self.redis is None:
            return
        from app.services.billing_engine import flush_usage_journal
        from app.services.usage_journal import UsageJournal

        journal = UsageJournal(self.redis)
        try:
            if not await journal.has_unflushed(host_id, room_id):
                return
            # A separate session on the same engine: the recovery commits on its own and a
            # failure must not roll back (and expire) the request's session.
            bind = self.room_repo.session.bind
            pricing = await self._resolve_billing_config()
            await flush_usage_journal(
                journal,
                lambda: AsyncSession(bind=bind, expire_on_commit=False),
                host_id=host_id,
                room_id=room_id,
                pricing=pricing,
                cap_to_balance=True,
            )
        except Exception as exc:
            # Changing the room state must not fail on this; the journal stays for later.
            logger.warning("Recovering journaled usage failed for room %s: %s", room_id, exc)

    async def _finalize_billing_on_end(self, room_id: str, host_id: str) -> None:
        from app.services.billing_engine import RedisWalletLedger, write_room_usage_credit_ledger
        from app.ws.audio_ingest import ingest_owner_lock_key

        await write_room_usage_credit_ledger(
            self.room_repo.session,
            room_id=room_id,
            host_id=host_id,
        )
        # Commit PostgreSQL BEFORE releasing Redis wallet state so a new room opened right
        # after END_ROOM cannot seed from stale pre-end PG state.
        await self.room_repo.session.commit()
        if self.redis is not None:
            try:
                # If an active WS ingest session still owns this room, let its own
                # RoomBillingSession.release() delete the Redis wallet after its final flush.
                if await self.redis.exists(ingest_owner_lock_key(room_id)):
                    return
                await RedisWalletLedger(self.redis).release_room(host_id, room_id)
            except RedisError as exc:
                logger.warning(
                    "Failed to release Redis billing wallet for room %s: %s", room_id, exc
                )

    async def _ensure_positive_balance(self, host_id: str) -> None:
        wallet = await self.wallet_repo.get_by_host_id(host_id)
        available = wallet.total_credits if wallet is not None else Decimal("0.00")
        if available <= Decimal("0.00"):
            raise WalletBalanceExhaustedException()

    async def _ensure_minimum_balance(
        self,
        host_id: str,
        required_credits: Decimal,
        *,
        minutes_label: int,
    ) -> None:
        wallet = await self.wallet_repo.get_by_host_id(host_id)
        available = wallet.total_credits if wallet is not None else Decimal("0.00")
        if available < required_credits:
            raise InsufficientCreditsToResumeException(
                message=(
                    f"Insufficient credits to resume room. Need at least {required_credits:.2f} Cr "
                    f"({minutes_label} min estimate), available {available:.2f} Cr."
                ),
                details={
                    "requiredCredits": f"{required_credits:.2f}",
                    "availableCredits": f"{available:.2f}",
                },
            )

    async def _acquire_create_lock(self, host_id: str) -> bool:
        if self.redis is None:
            return False
        try:
            acquired = await self.redis.set(
                self._create_lock_key(host_id),
                "1",
                ex=CREATE_ROOM_LOCK_TTL_SECONDS,
                nx=True,
            )
            if not acquired:
                raise RoomCreationConflictException(
                    "Another room creation is already in progress. Please retry."
                )
            return True
        except RedisError as exc:
            logger.warning("Redis create_room lock failed for %s: %s", host_id, exc)
            return False

    async def _release_create_lock(self, host_id: str) -> None:
        if self.redis is None:
            return
        try:
            await self.redis.delete(self._create_lock_key(host_id))
        except RedisError:
            pass

    async def _check_passcode_rate_limit(self, room_code: str, client_ip: str) -> None:
        if self.redis is None:
            return
        key = self._passcode_fail_key(room_code, client_ip)
        try:
            raw = await self.redis.get(key)
            if raw is not None and int(raw) >= PASSCODE_MAX_FAILURES:
                ttl = await self.redis.ttl(key)
                retry_after = ttl if ttl > 0 else PASSCODE_LOCKOUT_SECONDS
                raise PasscodeRateLimitedException(
                    f"Too many invalid passcode attempts. Retry after {retry_after} seconds.",
                    details={"retryAfter": retry_after},
                )
        except RedisError as exc:
            logger.warning("Passcode rate limit check failed for %s: %s", room_code, exc)

    async def _record_passcode_failure(self, room_code: str, client_ip: str) -> None:
        if self.redis is None:
            return
        key = self._passcode_fail_key(room_code, client_ip)
        try:
            count = await self.redis.incr(key)
            if int(count) == 1:
                await self.redis.expire(key, PASSCODE_LOCKOUT_SECONDS)
        except RedisError as exc:
            logger.warning("Failed to record passcode failure for %s: %s", room_code, exc)

    async def _clear_passcode_failures(self, room_code: str, client_ip: str) -> None:
        if self.redis is None:
            return
        try:
            await self.redis.delete(self._passcode_fail_key(room_code, client_ip))
        except RedisError:
            pass

    async def _get_listener_meta(self, room_id: str, listener_id: str) -> dict[str, Any] | None:
        if self.redis is None:
            return None
        try:
            raw = await self.redis.hget(self._listener_meta_key(room_id), listener_id)
            if not raw:
                return None
            parsed = json.loads(raw)
            return parsed if isinstance(parsed, dict) else None
        except (RedisError, ValueError):
            return None

    async def _prune_and_count_listeners_fallback(self, room_id: str, cutoff: float) -> int:
        """Transactional fallback when running against fakeredis without Lua (lupa)."""
        assert self.redis is not None
        return await prune_and_count_listeners_fallback(self.redis, room_id, cutoff)

    async def _prune_and_count_listeners(self, room_id: str) -> int:
        """Atomically evict stale listeners (>90s) and return active count."""
        return await prune_and_count_listeners(self.redis, room_id)

    async def _join_listener_atomic(
        self,
        *,
        room_id: str,
        max_listeners: int,
        listener_id: str,
        display_name: str,
        preferred_lang: str,
    ) -> int:
        """Atomically prune stale guests, enforce maxListeners, and register new guest."""
        if self.redis is None:
            return 1
        now_ts = time.time()
        cutoff = now_ts - LISTENER_PRESENCE_TTL_SECONDS
        meta = json.dumps(
            {
                "displayName": display_name,
                "preferredLang": preferred_lang,
                "ttsEnabled": False,
            }
        )
        try:
            res = await cast(
                Any,
                self.redis.eval(
                    _LUA_JOIN_ATOMIC,
                    4,
                    self._listeners_key(room_id),
                    self._listener_meta_key(room_id),
                    self._tts_count_key(room_id),
                    self._lang_count_key(room_id),
                    str(cutoff),
                    str(max_listeners),
                    str(now_ts),
                    listener_id,
                    meta,
                    preferred_lang,
                ),
            )
            return int(res)
        except ResponseError as exc:
            if "unknown command" not in str(exc).lower():
                logger.error("Redis error during atomic join for %s: %s", room_id, exc)
                raise ServiceUnavailableException(
                    "Presence store is temporarily unavailable"
                ) from exc
            current = await self._prune_and_count_listeners_fallback(room_id, cutoff)
            if current >= max_listeners:
                return -1
            async with self.redis.pipeline(transaction=True) as pipe:
                pipe.zadd(self._listeners_key(room_id), {listener_id: now_ts})
                pipe.hset(self._listener_meta_key(room_id), listener_id, meta)
                if preferred_lang:
                    pipe.hincrby(self._lang_count_key(room_id), preferred_lang, 1)
                await pipe.execute()
            return int(await self.redis.zcard(self._listeners_key(room_id)))
        except RedisError as exc:
            logger.error("Redis unavailable during atomic join for %s: %s", room_id, exc)
            raise ServiceUnavailableException("Presence store is temporarily unavailable") from exc

    async def _heartbeat_listener_atomic(
        self,
        *,
        room_id: str,
        max_listeners: int,
        listener_id: str,
        display_name: str,
        preferred_lang: str,
        tts_enabled: bool,
    ) -> int:
        """Atomically prune stale guests, enforce re-admit capacity, and sync tts_count."""
        if self.redis is None:
            return 1
        now_ts = time.time()
        cutoff = now_ts - LISTENER_PRESENCE_TTL_SECONDS
        meta = json.dumps(
            {
                "displayName": display_name,
                "preferredLang": preferred_lang,
                "ttsEnabled": tts_enabled,
            }
        )
        try:
            res = await cast(
                Any,
                self.redis.eval(
                    _LUA_HEARTBEAT_ATOMIC,
                    4,
                    self._listeners_key(room_id),
                    self._listener_meta_key(room_id),
                    self._tts_count_key(room_id),
                    self._lang_count_key(room_id),
                    str(cutoff),
                    str(max_listeners),
                    str(now_ts),
                    listener_id,
                    meta,
                    "1" if tts_enabled else "0",
                    preferred_lang,
                ),
            )
            return int(res)
        except ResponseError as exc:
            if "unknown command" not in str(exc).lower():
                logger.error("Redis error during heartbeat for %s: %s", room_id, exc)
                raise ServiceUnavailableException(
                    "Presence store is temporarily unavailable"
                ) from exc
            return await self._heartbeat_listener_fallback(
                room_id=room_id,
                cutoff=cutoff,
                now_ts=now_ts,
                max_listeners=max_listeners,
                listener_id=listener_id,
                preferred_lang=preferred_lang,
                tts_enabled=tts_enabled,
                meta=meta,
            )
        except RedisError as exc:
            logger.error("Redis unavailable during heartbeat for %s: %s", room_id, exc)
            raise ServiceUnavailableException("Presence store is temporarily unavailable") from exc

    async def _heartbeat_listener_fallback(
        self,
        *,
        room_id: str,
        cutoff: float,
        now_ts: float,
        max_listeners: int,
        listener_id: str,
        preferred_lang: str,
        tts_enabled: bool,
        meta: str,
    ) -> int:
        assert self.redis is not None
        current = await self._prune_and_count_listeners_fallback(room_id, cutoff)
        existing_score = await self.redis.zscore(self._listeners_key(room_id), listener_id)
        if existing_score is None and current >= max_listeners:
            return -1
        prev_meta = await self._get_listener_meta(room_id, listener_id)
        prev_tts = bool(prev_meta.get("ttsEnabled")) if prev_meta else False
        prev_lang = str(prev_meta.get("preferredLang") or "") if prev_meta else ""
        if prev_tts != tts_enabled or (prev_tts and prev_lang != preferred_lang):
            if prev_tts and prev_lang:
                dec = await self.redis.hincrby(self._tts_count_key(room_id), prev_lang, -1)
                if dec < 0:
                    await self.redis.hset(self._tts_count_key(room_id), prev_lang, "0")
            if tts_enabled and preferred_lang:
                await self.redis.hincrby(self._tts_count_key(room_id), preferred_lang, 1)
        await self._sync_lang_count_fallback(
            room_id=room_id,
            was_present=existing_score is not None,
            prev_lang=prev_lang,
            next_lang=preferred_lang,
        )
        async with self.redis.pipeline(transaction=True) as pipe:
            pipe.zadd(self._listeners_key(room_id), {listener_id: now_ts})
            pipe.hset(self._listener_meta_key(room_id), listener_id, meta)
            await pipe.execute()
        return int(await self.redis.zcard(self._listeners_key(room_id)))

    async def _sync_lang_count_fallback(
        self,
        *,
        room_id: str,
        was_present: bool,
        prev_lang: str,
        next_lang: str,
    ) -> None:
        assert self.redis is not None
        lc_key = self._lang_count_key(room_id)
        if not was_present:
            if next_lang:
                await self.redis.hincrby(lc_key, next_lang, 1)
            return
        if prev_lang != next_lang:
            if prev_lang:
                dec = await self.redis.hincrby(lc_key, prev_lang, -1)
                if dec <= 0:
                    await self.redis.hdel(lc_key, prev_lang)
            if next_lang:
                await self.redis.hincrby(lc_key, next_lang, 1)

    async def _sync_room_config_to_redis(
        self,
        room: Room,
        *,
        max_duration_minutes: int | None,
    ) -> None:
        if self.redis is None:
            return
        duplex_pair = (
            [room.source_language, room.target_languages[0]]
            if room.mode == "1_ON_1" and room.target_languages
            else []
        )
        state_payload: dict[Any, Any] = {
            "status": room.status,
            "mode": room.mode,
            "sourceLang": room.source_language,
            "allowListenerDownload": "1" if room.allow_listener_download else "0",
            "maxDurationSec": str(max_duration_minutes * 60) if max_duration_minutes else "",
            "duplexPair": json.dumps(duplex_pair),
        }
        try:
            async with self.redis.pipeline(transaction=True) as pipe:
                pipe.set(self._active_langs_key(room.id), json.dumps(room.target_languages))
                pipe.hset(self._room_state_key(room.id), mapping=state_payload)
                await pipe.execute()
        except RedisError as exc:
            logger.warning("Failed to sync room config to Redis for %s: %s", room.id, exc)

    async def _set_paused_at(self, room_id: str, when: datetime) -> None:
        """Remember when the room paused: offline backfill must stop at that moment.

        Speech after PAUSE is never metered, so the ingest gap that bounds free backfill
        (`ws/backfill_gaps.py`) ends here instead of at the reconnect after RESUME. Only the
        first PAUSE since the speaker was last online is kept (`_LUA_SET_PAUSED_AT`).
        """
        if self.redis is None:
            return
        try:
            await cast(
                Any,
                self.redis.eval(
                    _LUA_SET_PAUSED_AT,
                    2,
                    self._room_state_key(room_id),
                    ingest_state_hash_key(room_id),
                    str(int(when.timestamp() * 1000)),
                ),
            )
        except RedisError as exc:
            logger.warning("Failed to store pausedAtMs for %s: %s", room_id, exc)

    async def _set_active_segment_start(self, room_id: str, when: datetime) -> None:
        if self.redis is None:
            return
        try:
            await self.redis.hset(
                self._room_state_key(room_id), "segmentStartedAt", str(when.timestamp())
            )
        except RedisError as exc:
            logger.warning("Failed to store segmentStartedAt for %s: %s", room_id, exc)

    async def _pop_room_state_field(self, room_id: str, field: str) -> str | None:
        """Atomically read and delete one field from `room:{roomId}:state`."""
        if self.redis is None:
            return None
        state_key = self._room_state_key(room_id)
        try:
            try:
                raw = await cast(Any, self.redis.eval(_LUA_HGET_AND_HDEL, 1, state_key, field))
            except ResponseError as exc:
                if "unknown command" not in str(exc).lower():
                    logger.warning("Failed to pop %s for room %s: %s", field, room_id, exc)
                    return None
                async with self.redis.pipeline(transaction=True) as pipe:
                    pipe.hget(state_key, field)
                    pipe.hdel(state_key, field)
                    results = await pipe.execute()
                raw = results[0] if results else None
        except RedisError as exc:
            logger.warning("Failed to pop %s for room %s: %s", field, room_id, exc)
            return None
        if isinstance(raw, bytes):
            return raw.decode("utf-8")
        return str(raw) if raw is not None else None

    async def _consume_active_segment_seconds(
        self,
        room_id: str,
        now: datetime,
        *,
        fallback_start: datetime | None,
        already_accumulated_sec: int = 0,
    ) -> int:
        start_ts: float | None = None
        raw = await self._pop_room_state_field(room_id, "segmentStartedAt")
        if raw:
            try:
                start_ts = float(raw)
            except ValueError:
                start_ts = None
        if start_ts is not None:
            return max(0, int(now.timestamp() - start_ts))
        # Avoid double-counting previously accumulated duration if Redis lost segmentStartedAt.
        if fallback_start is not None:
            total_since_start = max(0, int(now.timestamp() - fallback_start.timestamp()))
            return max(0, total_since_start - already_accumulated_sec)
        return 0

    async def _refresh_transcript_log_ttl(self, room_id: str) -> None:
        # The transcript is deliberately excluded from _cleanup_room_redis on END_ROOM: it is
        # the only copy of the meeting until the S3 export (FR-406) has run.
        if self.redis is None:
            return
        log = TranscriptLog(
            redis_client=self.redis,
            ttl_seconds=get_settings().audio_ingest.transcript_ttl_seconds,
        )
        await log.refresh_ttl(room_id)

    async def _cleanup_room_redis(self, room_id: str) -> None:
        if self.redis is None:
            return
        try:
            await self.redis.delete(
                self._listeners_key(room_id),
                self._listener_meta_key(room_id),
                self._tts_count_key(room_id),
                self._lang_count_key(room_id),
                self._active_langs_key(room_id),
            )
            state_key = self._room_state_key(room_id)
            await self.redis.hset(state_key, mapping={"status": "ENDED"})
            await self.redis.expire(state_key, 60)
        except RedisError as exc:
            logger.warning("Failed to clean up Redis keys for ended room %s: %s", room_id, exc)

    async def _broadcast_room_event(
        self,
        room_id: str,
        *,
        event_type: str,
        payload: dict[str, Any],
    ) -> None:
        # Listeners on every task (and AppSync Events when active) learn about
        # PAUSE/RESUME/END through the unified subtitle bus.
        bus_payload: dict[str, object] = {"event": event_type, "roomId": room_id, **payload}
        try:
            await self.subtitle_publisher.publish_room_event(room_id, bus_payload)
        except Exception as exc:
            logger.warning("Subtitle bus %s failed for room %s: %s", event_type, room_id, exc)

    async def _resolve_billing_config(self) -> BillingConfig:
        return await resolve_active_billing_config(
            self.redis,
            AdminRepository(session=self.room_repo.session),
        )

    def _to_room_response(
        self,
        room: Room,
        *,
        active_listeners: int,
        allow_tts: bool,
        max_duration_minutes: int | None,
        pricing: BillingConfig | None = None,
    ) -> RoomResponse:
        target_langs = list(room.target_languages or [])
        burn_rate = estimate_burn_rate_per_min(
            mode=room.mode,
            target_lang_count=len(target_langs),
            allow_tts=allow_tts,
            pricing=pricing,
        )
        duplex_pair = (
            [room.source_language, target_langs[0]] if target_langs else [room.source_language]
        )
        duplex = (
            DuplexRoutingInfo(
                enabled=True,
                pair=duplex_pair,
                burn_rate_multiplier=1,
            )
            if room.mode == "1_ON_1"
            else DuplexRoutingInfo(enabled=False, pair=[], burn_rate_multiplier=1)
        )
        latest = room.transcripts[-1] if room.transcripts else None
        transcript_status = transcript_status_for(
            latest,
            max_attempts=get_settings().transcript_export.max_attempts,
        )
        summary_status = summary_status_for(latest)

        room_code = room.room_code or room.id
        return RoomResponse(
            room_id=room.id,
            room_code=room_code,
            host_id=room.host_id,
            title=room.title,
            mode=room.mode,
            status=room.status,
            source_lang=room.source_language,
            target_langs=target_langs,
            max_listeners=room.max_listeners,
            active_listeners=active_listeners,
            has_passcode=bool(room.listener_passcode),
            allow_listener_download=room.allow_listener_download,
            max_duration_minutes=max_duration_minutes,
            join_url=self._build_join_url(room_code),
            estimated_burn_rate_per_min_credits=burn_rate,
            duplex_routing=duplex,
            total_credits_used=Decimal(room.total_credits_used),
            total_duration_sec=int(room.total_duration_sec),
            transcript_status=transcript_status,
            summary_status=summary_status,
            started_at=room.started_at,
            ended_at=room.ended_at,
            created_at=room.created_at,
        )

    @staticmethod
    def _to_room_check_response(
        room: Room,
        *,
        active_listeners: int,
        allow_tts: bool,
    ) -> RoomCheckResponse:
        options = [
            RoomLanguageOption(
                code=lang,
                tts_supported=allow_tts and (lang in TTS_SUPPORTED_LANGUAGES),
            )
            for lang in (room.target_languages or [])
        ]
        return RoomCheckResponse(
            room_id=room.id,
            room_code=room.room_code or room.id,
            title=room.title,
            mode=room.mode,
            status=room.status,
            source_lang=room.source_language,
            target_langs=options,
            requires_passcode=bool(room.listener_passcode),
            active_listeners=active_listeners,
            max_listeners=room.max_listeners,
            is_full=active_listeners >= room.max_listeners,
        )


def require_ready_transcript(room: Room, current_time: datetime) -> RoomTranscript:
    """Return the room's READY transcript or raise 404/409/410."""
    latest = room.transcripts[-1] if room.transcripts else None
    if latest is None:
        raise TranscriptNotFoundException()
    if latest.export_status == "DELETED" or (
        latest.expires_at is not None and ensure_utc(latest.expires_at) <= current_time
    ):
        raise TranscriptDeletedException()
    if latest.export_status != "READY":
        status_str = transcript_status_for(
            latest,
            max_attempts=get_settings().transcript_export.max_attempts,
        )
        raise TranscriptNotReadyException(details={"transcriptStatus": status_str})
    if not latest.s3_key_master:
        raise TranscriptArchiveMissingException()
    return latest


def transcript_status_for(
    transcript: RoomTranscript | None,
    *,
    now: datetime | None = None,
    max_attempts: int = 5,
) -> str:
    """Map an outbox RoomTranscript row to the public API `transcriptStatus` enum."""
    if transcript is None:
        return "NONE"
    if transcript.export_status == "DELETED":
        return "DELETED"
    current_time = ensure_utc(now) if now is not None else datetime.now(UTC)
    if transcript.expires_at is not None and ensure_utc(transcript.expires_at) <= current_time:
        return "DELETED"
    if transcript.export_status == "READY":
        return "READY"
    if transcript.export_status == "FAILED" and (
        (transcript.export_attempts or 0) >= max_attempts or transcript.next_retry_at is None
    ):
        return "FAILED"
    if transcript.export_status in ("PENDING", "PROCESSING", "FAILED"):
        return "PENDING"
    return "READY" if transcript.s3_key_master else "PENDING"


def summary_status_for(
    transcript: RoomTranscript | None,
    *,
    now: datetime | None = None,
) -> str:
    """Map a RoomTranscript row to the public API `summaryStatus` enum."""
    if transcript is None:
        return "NONE"
    if transcript.export_status == "DELETED":
        return "DELETED"
    current_time = ensure_utc(now) if now is not None else datetime.now(UTC)
    if transcript.expires_at is not None and ensure_utc(transcript.expires_at) <= current_time:
        return "DELETED"
    if transcript.summary_status == "PENDING":
        return "NONE"
    return transcript.summary_status


def _resolve_export_language(room: Room, fmt: str, lang: str | None) -> str | None:
    """Resolve and validate subtitle language for `srt`/`vtt`; ignored for multi-lang formats."""
    if fmt not in ("srt", "vtt"):
        return None
    target_langs = list(room.target_languages or [])
    cleaned = lang.strip() if lang else ""
    resolved = cleaned or (target_langs[0] if target_langs else room.source_language)
    allowed = {room.source_language, *target_langs}
    if resolved not in allowed:
        raise TranscriptLanguageNotAvailableException()
    return resolved


def _build_download_filename(room: Room, fmt: str, resolved_lang: str | None) -> str:
    """Build ASCII download filename from roomCode/roomId (never room title)."""
    stem = room.room_code or room.id
    if resolved_lang:
        return f"{stem}-{resolved_lang}.{fmt}"
    return f"{stem}.{fmt}"


def _require_room_status(room: Room, expected: str, action: str) -> None:
    if room.status != expected:
        raise InvalidRoomStateTransitionException(
            f"Cannot {action} room from status '{room.status}'; expected '{expected}'"
        )
