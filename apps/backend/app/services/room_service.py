"""Room Lifecycle, Guest Ephemeral Auth, Presence, and Hot-Config Service (EP04-S2..S4).

Implements FR-106 and FR-201..FR-205:
- EntitlementGuard + 10-minute minimum Credit balance pre-flight checks
- Room creation in IDLE Mic Check Lobby mode (0 Cr) with bcrypt passcode & QR generation
- Guest room lookup, passcode & maxListeners enforcement, 4h subscribe-only Ephemeral JWT
- Redis ZSET presence heartbeat with 45s TTL auto-pruning & tts_count synchronization
- Hot-config (target languages, listener download permission) + AppSync CONFIG_UPDATED
- Room state machine (IDLE -> ACTIVE <-> PAUSED -> ENDED) with FREE 15m cap & 1-on-1 duplex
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
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

import redis.asyncio as aioredis
import segno
from redis.exceptions import RedisError
from sqlalchemy.exc import IntegrityError

from app.core.config import get_settings
from app.core.exceptions import (
    BadRequestException,
    ConflictException,
    ForbiddenException,
    NotFoundException,
    PaymentRequiredException,
    UnauthorizedException,
)
from app.core.security import (
    EPHEMERAL_LISTENER_EXPIRE_HOURS,
    create_ephemeral_listener_token,
    hash_password,
    verify_password,
)
from app.integrations.appsync import AppSyncClient, get_appsync_client
from app.models.room import Room
from app.models.user import User
from app.repositories.room_repository import RoomRepository
from app.repositories.wallet_repository import WalletRepository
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
    RoomCheckResponse,
    RoomLanguageOption,
    RoomListResponse,
    RoomResponse,
)
from app.services.entitlement_guard import EntitlementGuard

logger = logging.getLogger(__name__)

# Billing pre-flight estimation constants (DOC-01-BRD §5 & EP07-S1)
STT_CREDITS_PER_MIN = Decimal("5.50")
MT_CREDITS_PER_MIN_PER_LANG = Decimal("0.40")
TTS_CREDITS_PER_MIN_PER_LANG = Decimal("1.00")
MIN_PREFLIGHT_MINUTES = Decimal("10")
TWO_DP = Decimal("0.01")

LISTENER_PRESENCE_TTL_SECONDS = 45
ROOM_CODE_MAX_RETRIES = 5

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
) -> Decimal:
    """Estimate Credits burned per minute for pre-flight balance checks (FR-201, FR-204)."""
    langs = max(1, target_lang_count)
    tts_part = TTS_CREDITS_PER_MIN_PER_LANG * langs if allow_tts else Decimal("0.00")
    base = STT_CREDITS_PER_MIN + (MT_CREDITS_PER_MIN_PER_LANG * langs) + tts_part
    multiplier = Decimal("2") if mode == "1_ON_1" else Decimal("1")
    return (base * multiplier).quantize(TWO_DP, rounding=ROUND_HALF_UP)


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
    ) -> None:
        self.room_repo = room_repo
        self.wallet_repo = wallet_repo
        self.entitlement_guard = entitlement_guard
        self.redis = redis_client
        self.appsync = appsync_client or get_appsync_client()

    # ------------------------------------------------------------------
    # Redis key helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _listeners_key(room_id: str) -> str:
        return f"room:{room_id}:listeners"

    @staticmethod
    def _listener_meta_key(room_id: str) -> str:
        return f"room:{room_id}:listener_meta"

    @staticmethod
    def _tts_count_key(room_id: str) -> str:
        return f"room:{room_id}:tts_count"

    @staticmethod
    def _active_langs_key(room_id: str) -> str:
        return f"room:{room_id}:active_target_langs"

    @staticmethod
    def _room_state_key(room_id: str) -> str:
        return f"room:{room_id}:state"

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
        open_rooms = await self.room_repo.count_open_rooms_by_host(host.id)
        await self.entitlement_guard.require_limit(
            host.id, "maxConcurrentRooms", open_rooms + 1
        )
        if payload.passcode:
            await self.entitlement_guard.require_feature(host.id, "allowRoomPasscode")
        if payload.allow_listener_download:
            await self.entitlement_guard.require_feature(host.id, "allowListenerDownload")

        # 2. Pre-flight Credit balance check (>= 10 estimated minutes) -> 402 Payment Required
        burn_rate = estimate_burn_rate_per_min(
            mode=payload.mode,
            target_lang_count=len(payload.target_langs),
            allow_tts=resolved.entitlements.allow_tts,
        )
        required_credits = (burn_rate * MIN_PREFLIGHT_MINUTES).quantize(
            TWO_DP, rounding=ROUND_HALF_UP
        )
        wallet = await self.wallet_repo.get_by_host_id(host.id)
        available_credits = wallet.total_credits if wallet is not None else Decimal("0.00")
        if available_credits < required_credits:
            raise PaymentRequiredException(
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

        room_id = f"rm_{uuid.uuid4().hex[:16]}"
        host_token_hash = hashlib.sha256(
            f"{room_id}:{host.id}:{secrets.token_hex(16)}".encode()
        ).hexdigest()

        # 4. Persist Room in IDLE (Mic Check Lobby, 0 Cr) with collision-safe room_code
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
            raise ConflictException("Could not allocate a unique room code. Please retry.")

        await self._sync_room_config_to_redis(
            room,
            max_duration_minutes=resolved.entitlements.max_room_duration_minutes,
        )
        return self._to_room_response(
            room,
            active_listeners=0,
            allow_tts=resolved.entitlements.allow_tts,
            max_duration_minutes=resolved.entitlements.max_room_duration_minutes,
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
                )
            )
        return RoomListResponse(items=items, total=total, limit=limit, offset=offset)

    async def get_room_detail(
        self,
        room_id: str,
        *,
        host_id: str | None = None,
        listener_room_id: str | None = None,
    ) -> RoomResponse:
        """Fetch full room details for the owning Host or an authorized Listener."""
        room = await self._require_room(room_id)
        if host_id is not None:
            if room.host_id != host_id:
                raise ForbiddenException("You do not have access to this room")
        elif listener_room_id is not None:
            if listener_room_id != room.id:
                raise ForbiddenException("Ephemeral token is not authorized for this room")
        else:
            raise UnauthorizedException("Authentication required to inspect room details")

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
            raise BadRequestException("Unsupported QR format; use 'svg' or 'png'")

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
        """Public pre-join lookup by room code (TASK-ROOM-05)."""
        room_code = normalize_room_code(raw_code)
        room = await self.room_repo.get_by_room_code(room_code)
        if room is None:
            raise NotFoundException(f"Room '{room_code}' not found")
        if room.status == "ENDED":
            raise BadRequestException("This translation room has already ended")

        resolved = await self.entitlement_guard.get_entitlements(room.host_id)
        active_count = await self._prune_and_count_listeners(room.id)
        return self._to_room_check_response(
            room,
            active_listeners=active_count,
            allow_tts=resolved.entitlements.allow_tts,
        )

    async def join_room(self, payload: JoinRoomRequest) -> JoinRoomResponse:
        """Verify room passcode & capacity, register Redis presence, mint 4h Ephemeral JWT."""
        room_code = normalize_room_code(payload.room_code)
        room = await self.room_repo.get_by_room_code(room_code)
        if room is None:
            raise NotFoundException(f"Room '{room_code}' not found")
        if room.status == "ENDED":
            raise BadRequestException("This translation room has already ended")

        if room.listener_passcode:
            if not payload.passcode:
                raise UnauthorizedException(
                    "Room passcode is required",
                    details={"reason": "PASSCODE_REQUIRED"},
                )
            valid = await asyncio.to_thread(
                verify_password, payload.passcode, room.listener_passcode
            )
            if not valid:
                raise UnauthorizedException(
                    "Invalid room passcode",
                    details={"reason": "INVALID_PASSCODE"},
                )

        active_count = await self._prune_and_count_listeners(room.id)
        if active_count >= room.max_listeners:
            raise ConflictException(
                message="Room has reached its maximum listener capacity",
                details={
                    "maxListeners": room.max_listeners,
                    "activeListeners": active_count,
                },
            )

        target_langs = list(room.target_languages or [])
        preferred_lang = payload.preferred_lang
        if not preferred_lang or preferred_lang not in target_langs:
            preferred_lang = target_langs[0] if target_langs else room.source_language

        listener_id = f"lst_{uuid.uuid4().hex[:16]}"
        await self._register_listener_presence(
            room_id=room.id,
            listener_id=listener_id,
            display_name=payload.display_name,
            preferred_lang=preferred_lang,
            tts_enabled=False,
        )
        new_active_count = await self._prune_and_count_listeners(room.id)

        ephemeral_token = create_ephemeral_listener_token(
            listener_id=listener_id,
            room_id=room.id,
            display_name=payload.display_name,
            preferred_lang=preferred_lang,
        )

        resolved = await self.entitlement_guard.get_entitlements(room.host_id)
        settings = get_settings()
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
            channel_prefix=f"rooms/{room.id}/lang/",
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
        """Refresh listener presence TTL (45s), sync TTS demand counter, and prune stale guests."""
        room = await self._require_room(room_id)
        if room.status == "ENDED":
            raise BadRequestException("This translation room has already ended")

        existing_meta = await self._get_listener_meta(room.id, listener_id)
        prev_lang = (
            str(existing_meta.get("preferredLang")) if existing_meta else default_lang
        )
        prev_tts = bool(existing_meta.get("ttsEnabled")) if existing_meta else False

        next_lang = payload.preferred_lang or prev_lang
        next_tts = prev_tts if payload.tts_enabled is None else payload.tts_enabled

        await self._register_listener_presence(
            room_id=room.id,
            listener_id=listener_id,
            display_name=display_name,
            preferred_lang=next_lang,
            tts_enabled=next_tts,
        )
        if prev_tts != next_tts or (prev_tts and prev_lang != next_lang):
            if prev_tts:
                await self._adjust_tts_count(room.id, prev_lang, -1)
            if next_tts:
                await self._adjust_tts_count(room.id, next_lang, 1)

        active_count = await self._prune_and_count_listeners(room.id)
        return HeartbeatResponse(
            room_id=room.id,
            listener_id=listener_id,
            active_listeners=active_count,
            ttl_seconds=LISTENER_PRESENCE_TTL_SECONDS,
        )

    # ------------------------------------------------------------------
    # EP04-S4: Hot-Config & Room State Machine
    # ------------------------------------------------------------------
    async def update_languages(
        self,
        host: User,
        room_id: str,
        payload: UpdateRoomLanguagesRequest,
    ) -> RoomResponse:
        """Hot-update active target languages while room is open (FR-203, TASK-ROOM-07)."""
        room = await self._require_owned_room(host.id, room_id)
        if room.status == "ENDED":
            raise BadRequestException("Cannot update languages of an ended room")
        if room.source_language in payload.target_langs:
            raise BadRequestException("Target languages must not include the source language")
        if room.mode == "1_ON_1" and len(payload.target_langs) > 1:
            raise BadRequestException("1_ON_1 mode supports exactly 1 target language")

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
        )

    async def update_permissions(
        self,
        host: User,
        room_id: str,
        payload: UpdateRoomPermissionsRequest,
    ) -> RoomResponse:
        """Hot-update listener permissions such as transcript download (TASK-ROOM-08)."""
        room = await self._require_owned_room(host.id, room_id)
        if room.status == "ENDED":
            raise BadRequestException("Cannot update permissions of an ended room")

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
        )

    async def transition_state(
        self,
        host: User,
        room_id: str,
        payload: RoomStateActionRequest,
    ) -> RoomResponse:
        """Execute strict room state transitions: START, PAUSE, RESUME, END_ROOM (FR-205)."""
        room = await self._require_owned_room(host.id, room_id)
        resolved = await self.entitlement_guard.get_entitlements(host.id)
        max_duration_minutes = resolved.entitlements.max_room_duration_minutes
        now = datetime.now(UTC)
        action = payload.action

        if room.status == "ENDED":
            raise BadRequestException("Room has already ended")

        if action == "START":
            if room.status != "IDLE":
                raise BadRequestException(
                    f"Cannot START room from status '{room.status}'; expected 'IDLE'"
                )
            await self._ensure_positive_balance(host.id)
            room.status = "ACTIVE"
            room.started_at = room.started_at or now
            await self.room_repo.update(room)
            await self._set_active_segment_start(room.id, now)
            await self._sync_room_config_to_redis(room, max_duration_minutes=max_duration_minutes)
            await self._broadcast_room_event(
                room.id,
                event_type="ROOM_STATE_CHANGED",
                payload={"status": "ACTIVE", "action": "START"},
            )

        elif action == "PAUSE":
            if room.status != "ACTIVE":
                raise BadRequestException(
                    f"Cannot PAUSE room from status '{room.status}'; expected 'ACTIVE'"
                )
            elapsed = await self._consume_active_segment_seconds(
                room.id, now, fallback_start=room.started_at
            )
            room.total_duration_sec = int(room.total_duration_sec) + elapsed
            room.status = "PAUSED"
            await self.room_repo.update(room)
            await self._sync_room_config_to_redis(room, max_duration_minutes=max_duration_minutes)
            await self._broadcast_room_event(
                room.id,
                event_type="ROOM_STATE_CHANGED",
                payload={
                    "status": "PAUSED",
                    "action": "PAUSE",
                    "totalDurationSec": room.total_duration_sec,
                },
            )

        elif action == "RESUME":
            if room.status != "PAUSED":
                raise BadRequestException(
                    f"Cannot RESUME room from status '{room.status}'; expected 'PAUSED'"
                )
            if (
                max_duration_minutes is not None
                and int(room.total_duration_sec) >= max_duration_minutes * 60
            ):
                raise BadRequestException(
                    f"Room reached the {max_duration_minutes}-minute limit for your plan"
                )
            await self._ensure_positive_balance(host.id)
            room.status = "ACTIVE"
            await self.room_repo.update(room)
            await self._set_active_segment_start(room.id, now)
            await self._sync_room_config_to_redis(room, max_duration_minutes=max_duration_minutes)
            await self._broadcast_room_event(
                room.id,
                event_type="ROOM_STATE_CHANGED",
                payload={"status": "ACTIVE", "action": "RESUME"},
            )

        elif action == "END_ROOM":
            if room.status == "ACTIVE":
                elapsed = await self._consume_active_segment_seconds(
                    room.id, now, fallback_start=room.started_at
                )
                room.total_duration_sec = int(room.total_duration_sec) + elapsed
            room.status = "ENDED"
            room.ended_at = now
            await self.room_repo.update(room)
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

        active_count = (
            0 if room.status == "ENDED" else await self._prune_and_count_listeners(room.id)
        )
        return self._to_room_response(
            room,
            active_listeners=active_count,
            allow_tts=resolved.entitlements.allow_tts,
            max_duration_minutes=max_duration_minutes,
        )

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------
    async def _require_room(self, room_id: str) -> Room:
        room = await self.room_repo.get_by_id(room_id)
        if room is None:
            raise NotFoundException(f"Room '{room_id}' not found")
        return room

    async def _require_owned_room(self, host_id: str, room_id: str) -> Room:
        room = await self._require_room(room_id)
        if room.host_id != host_id:
            raise ForbiddenException("Only the room host can perform this operation")
        return room

    async def _ensure_positive_balance(self, host_id: str) -> None:
        wallet = await self.wallet_repo.get_by_host_id(host_id)
        available = wallet.total_credits if wallet is not None else Decimal("0.00")
        if available <= Decimal("0.00"):
            raise PaymentRequiredException(
                "Wallet balance is exhausted. Please top up credits before starting or resuming."
            )

    async def _register_listener_presence(
        self,
        *,
        room_id: str,
        listener_id: str,
        display_name: str,
        preferred_lang: str,
        tts_enabled: bool,
    ) -> None:
        if self.redis is None:
            return
        now_ts = time.time()
        meta = json.dumps(
            {
                "displayName": display_name,
                "preferredLang": preferred_lang,
                "ttsEnabled": tts_enabled,
            }
        )
        try:
            async with self.redis.pipeline(transaction=True) as pipe:
                pipe.zadd(self._listeners_key(room_id), {listener_id: now_ts})
                pipe.hset(self._listener_meta_key(room_id), listener_id, meta)
                await pipe.execute()
        except RedisError as exc:
            logger.warning("Failed to update listener presence in Redis for %s: %s", room_id, exc)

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

    async def _adjust_tts_count(self, room_id: str, lang: str, delta: int) -> None:
        if self.redis is None or delta == 0:
            return
        key = self._tts_count_key(room_id)
        try:
            new_val = await self.redis.hincrby(key, lang, delta)
            if new_val < 0:
                await self.redis.hset(key, lang, "0")
        except RedisError as exc:
            logger.warning("Failed to adjust tts_count for %s/%s: %s", room_id, lang, exc)

    async def _prune_and_count_listeners(self, room_id: str) -> int:
        """Evict listeners whose last heartbeat exceeds 45s and decrement their TTS counts."""
        if self.redis is None:
            return 0
        cutoff = time.time() - LISTENER_PRESENCE_TTL_SECONDS
        listeners_key = self._listeners_key(room_id)
        meta_key = self._listener_meta_key(room_id)
        try:
            stale_ids = await self.redis.zrangebyscore(listeners_key, "-inf", cutoff)
            if stale_ids:
                raw_metas = await self.redis.hmget(meta_key, *stale_ids)
                for raw in raw_metas:
                    if not raw:
                        continue
                    try:
                        meta = json.loads(raw)
                        if meta.get("ttsEnabled") and meta.get("preferredLang"):
                            await self._adjust_tts_count(room_id, str(meta["preferredLang"]), -1)
                    except ValueError:
                        continue
                async with self.redis.pipeline(transaction=True) as pipe:
                    pipe.zrem(listeners_key, *stale_ids)
                    pipe.hdel(meta_key, *stale_ids)
                    await pipe.execute()
            return int(await self.redis.zcard(listeners_key))
        except RedisError as exc:
            logger.warning("Failed to prune/count listeners in Redis for %s: %s", room_id, exc)
            return 0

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

    async def _set_active_segment_start(self, room_id: str, when: datetime) -> None:
        if self.redis is None:
            return
        try:
            await self.redis.hset(
                self._room_state_key(room_id), "segmentStartedAt", str(when.timestamp())
            )
        except RedisError as exc:
            logger.warning("Failed to store segmentStartedAt for %s: %s", room_id, exc)

    async def _consume_active_segment_seconds(
        self,
        room_id: str,
        now: datetime,
        *,
        fallback_start: datetime | None,
    ) -> int:
        start_ts: float | None = None
        if self.redis is not None:
            try:
                raw = await self.redis.hget(self._room_state_key(room_id), "segmentStartedAt")
                if raw:
                    start_ts = float(raw)
                await self.redis.hdel(self._room_state_key(room_id), "segmentStartedAt")
            except (RedisError, ValueError):
                start_ts = None
        if start_ts is None and fallback_start is not None:
            start_ts = fallback_start.timestamp()
        if start_ts is None:
            return 0
        return max(0, int(now.timestamp() - start_ts))

    async def _cleanup_room_redis(self, room_id: str) -> None:
        if self.redis is None:
            return
        try:
            await self.redis.delete(
                self._listeners_key(room_id),
                self._listener_meta_key(room_id),
                self._tts_count_key(room_id),
                self._active_langs_key(room_id),
                self._room_state_key(room_id),
            )
        except RedisError as exc:
            logger.warning("Failed to clean up Redis keys for ended room %s: %s", room_id, exc)

    async def _broadcast_room_event(
        self,
        room_id: str,
        *,
        event_type: str,
        payload: dict[str, Any],
    ) -> None:
        try:
            await self.appsync.publish_subtitle_event(
                room_id=room_id,
                target_lang="*",
                event_type=event_type,
                payload=payload,
            )
        except Exception as exc:
            logger.warning("AppSync broadcast %s failed for room %s: %s", event_type, room_id, exc)

    def _to_room_response(
        self,
        room: Room,
        *,
        active_listeners: int,
        allow_tts: bool,
        max_duration_minutes: int | None,
    ) -> RoomResponse:
        target_langs = list(room.target_languages or [])
        burn_rate = estimate_burn_rate_per_min(
            mode=room.mode,
            target_lang_count=len(target_langs),
            allow_tts=allow_tts,
        )
        duplex_pair = (
            [room.source_language, target_langs[0]] if target_langs else [room.source_language]
        )
        duplex = (
            DuplexRoutingInfo(
                enabled=True,
                pair=duplex_pair,
                burn_rate_multiplier=2,
            )
            if room.mode == "1_ON_1"
            else DuplexRoutingInfo(enabled=False, pair=[], burn_rate_multiplier=1)
        )
        transcript_status = "NONE"
        summary_status = "NONE"
        if room.transcripts:
            latest = room.transcripts[-1]
            transcript_status = "READY" if latest.s3_key_master else "PENDING"
            summary_status = latest.summary_status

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
