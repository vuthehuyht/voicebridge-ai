"""Business logic for System Admin Live Operations, Kill-switch, Banner & Audit Logs (ADM-06)."""

from __future__ import annotations

import csv
import inspect
import io
import json
import logging
import math
import time
from datetime import UTC, datetime
from typing import Any

import redis.asyncio as aioredis
from redis.exceptions import RedisError

from app.core.exceptions import InvalidAdminDateRangeException, RoomNotFoundException
from app.models.admin import AdminAuditLog
from app.models.user import User
from app.repositories.admin_operations_repository import AdminOperationsRepository
from app.schemas.requests.admin_operations import (
    AdminForceEndRoomRequest,
    AdminUpdateKillswitchRequest,
    AdminUpdateSystemBannerRequest,
)
from app.schemas.requests.room import RoomStateActionRequest
from app.schemas.responses.admin_operations import (
    AdminAuditLogItem,
    AdminAuditLogListResponse,
    AdminForceEndRoomResponse,
    AdminKillswitchStateResponse,
    AdminLiveRoomItem,
    AdminLiveRoomListResponse,
    AdminWorkerHealthResponse,
    SystemBannerResponse,
)
from app.services.admin_audit_service import AdminAuditService
from app.services.listener_presence import (
    LISTENER_PRESENCE_TTL_SECONDS,
    listeners_key,
    tts_count_key,
)
from app.services.room_service import RoomService
from app.services.tts_pipeline import AI_KILLSWITCH_REDIS_KEY
from app.utils.time import ensure_utc

logger = logging.getLogger(__name__)

SYSTEM_BANNER_REDIS_KEY = "system:banner"
AI_ERROR_5XX_REDIS_KEY = "ai:provider:errors:5xx"
_ALLOWED_KILLSWITCH_PROVIDERS = frozenset(
    {"aws_polly", "azure_speech", "aws_transcribe", "aws_translate"}
)


def _csv_safe_cell(value: str | None) -> str:
    """Neutralize spreadsheet formula injection on CSV cells."""
    if not value:
        return ""
    text = str(value)
    if text.startswith(("\t", "\r")) or text.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + text
    return text


def _normalize_date_bounds(
    date_from: datetime | None,
    date_to: datetime | None,
) -> tuple[datetime | None, datetime | None]:
    """Normalize optional date filters to UTC and reject inverted ranges."""
    norm_from = ensure_utc(date_from) if date_from is not None else None
    norm_to = ensure_utc(date_to) if date_to is not None else None
    if norm_from is not None and norm_to is not None and norm_from > norm_to:
        raise InvalidAdminDateRangeException("dateFrom must not be later than dateTo.")
    return norm_from, norm_to


def _decode_json_dict(raw: Any) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        text_raw = raw.decode("utf-8") if isinstance(raw, bytes) else str(raw)
        parsed = json.loads(text_raw)
        return parsed if isinstance(parsed, dict) else {}
    except (ValueError, TypeError):
        return {}


def _parse_iso_dt(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        return ensure_utc(datetime.fromisoformat(str(value)))
    except ValueError:
        return None


def _map_audit_log(log: AdminAuditLog, admin_user: User | None) -> AdminAuditLogItem:
    return AdminAuditLogItem(
        id=str(log.id),
        admin_id=log.admin_id,
        admin_email=admin_user.email if admin_user is not None else None,
        action=log.action,
        target_type=log.target_type,
        target_id=log.target_id,
        reason=log.reason,
        before_json=log.before_json,
        after_json=log.after_json,
        ip_address=log.ip_address,
        created_at=log.created_at,
    )


async def read_public_system_banner(redis_client: aioredis.Redis) -> SystemBannerResponse:
    """Read active maintenance/incident banner from Redis, failing closed on errors."""
    try:
        raw = await redis_client.get(SYSTEM_BANNER_REDIS_KEY)
    except RedisError:
        return SystemBannerResponse(
            enabled=False,
            severity="info",
            message_vi="",
            message_en="",
            expires_at=None,
            updated_at=None,
        )
    data = _decode_json_dict(raw)
    enabled = bool(data.get("enabled", False))
    expires_at = _parse_iso_dt(data.get("expiresAt"))
    if enabled and expires_at is not None and expires_at <= datetime.now(UTC):
        enabled = False
    return SystemBannerResponse(
        enabled=enabled,
        severity=str(data.get("severity") or "info"),
        message_vi=str(data.get("messageVi") or "") if enabled else "",
        message_en=str(data.get("messageEn") or "") if enabled else "",
        expires_at=expires_at if enabled else None,
        updated_at=_parse_iso_dt(data.get("updatedAt")),
    )


class AdminOperationsService:
    """Orchestrates live room rescue, AI kill-switch, system banner, workers, and audit logs."""

    def __init__(
        self,
        *,
        ops_repo: AdminOperationsRepository,
        room_service: RoomService,
        audit_service: AdminAuditService,
        redis_client: aioredis.Redis,
    ) -> None:
        self._ops_repo = ops_repo
        self._room_service = room_service
        self._audit = audit_service
        self._redis = redis_client

    async def _read_room_live_telemetry(self, room_id: str) -> tuple[int, list[str]]:
        """Read ZSET listener count and active TTS languages from Redis safely."""
        listeners = 0
        tts_langs: list[str] = []
        try:
            cutoff = time.time() - LISTENER_PRESENCE_TTL_SECONDS
            raw_listeners = await self._redis.zcount(
                listeners_key(room_id), f"({cutoff}", "+inf"
            )
            listeners = int(raw_listeners or 0)
        except (RedisError, ValueError, TypeError):
            logger.debug("Unable to read listener count for room %s", room_id, exc_info=True)

        try:
            tts_raw = await self._redis.hgetall(tts_count_key(room_id))
            if inspect.isawaitable(tts_raw):
                tts_raw = await tts_raw
            for lang, cnt in (tts_raw or {}).items():
                lang_str = lang.decode("utf-8") if isinstance(lang, bytes) else str(lang)
                cnt_val = int(cnt.decode("utf-8") if isinstance(cnt, bytes) else cnt)
                if cnt_val > 0:
                    tts_langs.append(lang_str)
        except (RedisError, ValueError, TypeError):
            logger.debug("Unable to read tts_count for room %s", room_id, exc_info=True)
        return listeners, sorted(tts_langs)

    async def list_live_rooms(
        self,
        *,
        q: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> AdminLiveRoomListResponse:
        """List currently ACTIVE rooms enriched with Redis listener & TTS counts."""
        rows, total = await self._ops_repo.list_active_rooms(q=q, page=page, page_size=page_size)
        now = datetime.now(UTC)
        items: list[AdminLiveRoomItem] = []
        for room, host in rows:
            listeners, tts_langs = await self._read_room_live_telemetry(room.id)
            started = ensure_utc(room.started_at) if room.started_at else None
            duration_s = max(0, int((now - started).total_seconds())) if started else 0
            items.append(
                AdminLiveRoomItem(
                    id=room.id,
                    room_code=room.room_code,
                    title=room.title,
                    host_id=room.host_id,
                    host_email=host.email,
                    status=room.status,
                    source_lang=room.source_language,
                    target_langs=list(room.target_languages or []),
                    listener_count=listeners,
                    tts_languages=tts_langs,
                    started_at=room.started_at,
                    duration_seconds=duration_s,
                )
            )
        total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 1
        return AdminLiveRoomListResponse(
            items=items,
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        )

    async def force_end_room(
        self,
        *,
        admin: User,
        room_id: str,
        payload: AdminForceEndRoomRequest,
        ip_address: str | None,
    ) -> AdminForceEndRoomResponse:
        """Emergency-end an ACTIVE room via RoomService and record immutable audit log."""
        found = await self._ops_repo.get_room_with_host(room_id)
        if found is None:
            raise RoomNotFoundException("Room not found.")
        room, host = found
        before_state = {"status": room.status, "roomCode": room.room_code}

        ended_room = await self._room_service.transition_state(
            host,
            room.id,
            RoomStateActionRequest(action="END_ROOM"),
            reason="ADMIN_FORCE_END",
        )

        await self._audit.record(
            admin_id=admin.id,
            action="ROOM_FORCE_END",
            target_type="ROOM",
            target_id=room.id,
            reason=payload.reason,
            before_state=before_state,
            after_state={"status": ended_room.status, "roomCode": ended_room.room_code},
            ip_address=ip_address,
        )
        await self._ops_repo.session.commit()
        return AdminForceEndRoomResponse(
            room_id=ended_room.room_id,
            room_code=ended_room.room_code,
            status=ended_room.status,
            ended_at=ended_room.ended_at,
        )

    async def get_killswitch(self) -> AdminKillswitchStateResponse:
        """Read Redis AI provider kill-switch state and 5xx error counts safely."""
        raw: Any = None
        err_raw: Any = {}
        try:
            raw = await self._redis.get(AI_KILLSWITCH_REDIS_KEY)
            err_raw = await self._redis.hgetall(AI_ERROR_5XX_REDIS_KEY)
            if inspect.isawaitable(err_raw):
                err_raw = await err_raw
        except RedisError:
            logger.warning("Failed to read AI kill-switch state from Redis", exc_info=True)
            err_raw = {}
        data = _decode_json_dict(raw)
        error_counts: dict[str, int] = {}
        for k, v in (err_raw or {}).items():
            key_str = k.decode("utf-8") if isinstance(k, bytes) else str(k)
            try:
                error_counts[key_str] = int(v.decode("utf-8") if isinstance(v, bytes) else v)
            except (ValueError, TypeError):
                error_counts[key_str] = 0
        return AdminKillswitchStateResponse(
            text_only_global=bool(data.get("textOnlyGlobal", False)),
            disabled_providers=[str(x) for x in (data.get("disabledProviders") or [])],
            disabled_languages=[str(x) for x in (data.get("disabledLanguages") or [])],
            provider_error_counts_5xx=error_counts,
            updated_at=_parse_iso_dt(data.get("updatedAt")),
            updated_by=str(data["updatedBy"]) if data.get("updatedBy") else None,
            reason=str(data["reason"]) if data.get("reason") else None,
        )

    async def update_killswitch(
        self,
        *,
        admin: User,
        payload: AdminUpdateKillswitchRequest,
        ip_address: str | None,
    ) -> AdminKillswitchStateResponse:
        """Update AI provider kill-switch in Redis with immutable audit log."""
        before = await self.get_killswitch()
        providers = sorted(
            {
                p.strip().lower()
                for p in payload.disabled_providers
                if p.strip().lower() in _ALLOWED_KILLSWITCH_PROVIDERS
            }
        )
        languages = sorted({lang.strip() for lang in payload.disabled_languages if lang.strip()})
        now = datetime.now(UTC)

        state_doc: dict[str, Any] = {
            "textOnlyGlobal": payload.text_only_global,
            "disabledProviders": providers,
            "disabledLanguages": languages,
            "updatedAt": now.isoformat(),
            "updatedBy": admin.id,
            "reason": payload.reason,
        }
        await self._audit.record(
            admin_id=admin.id,
            action="AI_KILLSWITCH_UPDATE",
            target_type="SYSTEM",
            target_id=AI_KILLSWITCH_REDIS_KEY,
            reason=payload.reason,
            before_state={
                "textOnlyGlobal": before.text_only_global,
                "disabledProviders": before.disabled_providers,
                "disabledLanguages": before.disabled_languages,
            },
            after_state={
                "textOnlyGlobal": payload.text_only_global,
                "disabledProviders": providers,
                "disabledLanguages": languages,
            },
            ip_address=ip_address,
        )
        await self._redis.set(AI_KILLSWITCH_REDIS_KEY, json.dumps(state_doc))
        await self._ops_repo.session.commit()
        return await self.get_killswitch()

    async def get_system_banner(self) -> SystemBannerResponse:
        """Read current raw System Banner configuration for Admin editing."""
        raw: Any = None
        try:
            raw = await self._redis.get(SYSTEM_BANNER_REDIS_KEY)
        except RedisError:
            logger.warning("Failed to read system banner from Redis", exc_info=True)
        data = _decode_json_dict(raw)
        return SystemBannerResponse(
            enabled=bool(data.get("enabled", False)),
            severity=str(data.get("severity") or "info"),
            message_vi=str(data.get("messageVi") or ""),
            message_en=str(data.get("messageEn") or ""),
            expires_at=_parse_iso_dt(data.get("expiresAt")),
            updated_at=_parse_iso_dt(data.get("updatedAt")),
        )

    async def update_system_banner(
        self,
        *,
        admin: User,
        payload: AdminUpdateSystemBannerRequest,
        ip_address: str | None,
    ) -> SystemBannerResponse:
        """Update platform maintenance/incident banner in Redis with audit log."""
        before = await self.get_system_banner()
        now = datetime.now(UTC)
        next_expires = (
            None
            if payload.clear_expires_at
            else (
                ensure_utc(payload.expires_at)
                if payload.expires_at is not None
                else before.expires_at
            )
        )
        banner_doc: dict[str, Any] = {
            "enabled": payload.enabled,
            "severity": payload.severity,
            "messageVi": payload.message_vi.strip(),
            "messageEn": payload.message_en.strip(),
            "expiresAt": next_expires.isoformat() if next_expires else None,
            "updatedAt": now.isoformat(),
            "updatedBy": admin.id,
        }
        await self._audit.record(
            admin_id=admin.id,
            action="SYSTEM_BANNER_UPDATE",
            target_type="SYSTEM",
            target_id=SYSTEM_BANNER_REDIS_KEY,
            reason=payload.reason,
            before_state={
                "enabled": before.enabled,
                "severity": before.severity,
                "messageVi": before.message_vi,
                "messageEn": before.message_en,
                "expiresAt": before.expires_at.isoformat() if before.expires_at else None,
            },
            after_state={
                "enabled": payload.enabled,
                "severity": payload.severity,
                "messageVi": banner_doc["messageVi"],
                "messageEn": banner_doc["messageEn"],
                "expiresAt": banner_doc["expiresAt"],
            },
            ip_address=ip_address,
        )
        await self._redis.set(SYSTEM_BANNER_REDIS_KEY, json.dumps(banner_doc))
        await self._ops_repo.session.commit()
        return await self.get_system_banner()

    async def get_worker_health(self) -> AdminWorkerHealthResponse:
        """Aggregate failed transcript exports, pending billing journals, and Redis health."""
        failed_exports = await self._ops_repo.count_failed_transcript_exports()
        active_rooms = await self._ops_repo.count_active_rooms()
        pending_journals = 0
        inflight_journals = 0
        redis_ok = True
        try:
            async for _ in self._redis.scan_iter(match="wallet:*:journal:*", count=200):
                pending_journals += 1
            async for _ in self._redis.scan_iter(match="wallet:*:journal_inflight:*", count=200):
                inflight_journals += 1
        except RedisError:
            redis_ok = False
        return AdminWorkerHealthResponse(
            failed_transcript_exports=failed_exports,
            pending_billing_journals=pending_journals,
            inflight_billing_journals=inflight_journals,
            active_rooms_count=active_rooms,
            redis_ok=redis_ok,
            checked_at=datetime.now(UTC),
        )

    async def list_audit_logs(
        self,
        *,
        admin_id: str | None = None,
        action: str | None = None,
        target_type: str | None = None,
        q: str | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> AdminAuditLogListResponse:
        """Return paginated immutable audit logs with UTC date validation."""
        norm_from, norm_to = _normalize_date_bounds(date_from, date_to)
        rows, total = await self._ops_repo.list_audit_logs(
            admin_id=admin_id,
            action=action,
            target_type=target_type,
            q=q,
            date_from=norm_from,
            date_to=norm_to,
            page=page,
            page_size=page_size,
        )
        total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 1
        return AdminAuditLogListResponse(
            items=[_map_audit_log(log, adm) for log, adm in rows],
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        )

    async def export_audit_logs_csv(
        self,
        *,
        admin_id: str | None = None,
        action: str | None = None,
        target_type: str | None = None,
        q: str | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
    ) -> str:
        """Export filtered immutable audit logs as UTF-8 BOM CSV."""
        norm_from, norm_to = _normalize_date_bounds(date_from, date_to)
        rows = await self._ops_repo.list_audit_logs_for_export(
            admin_id=admin_id,
            action=action,
            target_type=target_type,
            q=q,
            date_from=norm_from,
            date_to=norm_to,
        )
        buf = io.StringIO()
        buf.write("\ufeff")
        writer = csv.writer(buf)
        writer.writerow(
            [
                "ID",
                "CreatedAt",
                "AdminID",
                "AdminEmail",
                "Action",
                "TargetType",
                "TargetID",
                "Reason",
                "IPAddress",
            ]
        )
        for log, adm in rows:
            writer.writerow(
                [
                    str(log.id),
                    log.created_at.isoformat(),
                    _csv_safe_cell(log.admin_id),
                    _csv_safe_cell(adm.email if adm else None),
                    _csv_safe_cell(log.action),
                    _csv_safe_cell(log.target_type),
                    _csv_safe_cell(log.target_id),
                    _csv_safe_cell(log.reason),
                    _csv_safe_cell(log.ip_address),
                ]
            )
        return buf.getvalue()
