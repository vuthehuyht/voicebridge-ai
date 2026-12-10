"""Immutable administrative audit log recording service (FR-604..FR-609)."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from app.core.exceptions import AuditReasonRequiredException
from app.models.admin import AdminAuditLog
from app.repositories.admin_repository import AdminRepository

MIN_AUDIT_REASON_LENGTH = 3
MAX_AUDIT_REASON_LENGTH = 1000


def _sanitize_value(value: Any) -> Any:
    """Convert non-JSON-native types (Decimal, UUID, datetime) into JSON-safe primitives."""
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(k): _sanitize_value(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_sanitize_value(item) for item in value]
    return value


def _sanitize_json_payload(payload: dict[str, Any] | None) -> dict[str, Any] | None:
    if payload is None:
        return None
    sanitized = _sanitize_value(payload)
    return sanitized if isinstance(sanitized, dict) else {"value": sanitized}


class AdminAuditService:
    """Validates audit reasons and appends immutable records to `admin_audit_logs`."""

    def __init__(self, admin_repo: AdminRepository) -> None:
        self._repo = admin_repo

    async def record(
        self,
        *,
        admin_id: str,
        action: str,
        target_type: str,
        target_id: str,
        reason: str,
        before_state: dict[str, Any] | None = None,
        after_state: dict[str, Any] | None = None,
        ip_address: str | None = None,
    ) -> AdminAuditLog:
        """Validate `reason` and flush an append-only audit entry in the active transaction."""
        cleaned_reason = (reason or "").strip()
        if not (MIN_AUDIT_REASON_LENGTH <= len(cleaned_reason) <= MAX_AUDIT_REASON_LENGTH):
            raise AuditReasonRequiredException()

        cleaned_admin_id = (admin_id or "").strip()
        cleaned_action = (action or "").strip()
        cleaned_target_type = (target_type or "").strip()
        cleaned_target_id = (target_id or "").strip()
        if not all((cleaned_admin_id, cleaned_action, cleaned_target_type, cleaned_target_id)):
            raise ValueError(
                "admin_id, action, target_type, and target_id must be non-empty strings"
            )

        cleaned_ip = ip_address.strip()[:64] if ip_address and ip_address.strip() else None

        entry = AdminAuditLog(
            admin_id=cleaned_admin_id,
            action=cleaned_action,
            target_type=cleaned_target_type,
            target_id=cleaned_target_id,
            before_json=_sanitize_json_payload(before_state),
            after_json=_sanitize_json_payload(after_state),
            reason=cleaned_reason,
            ip_address=cleaned_ip,
        )
        return await self._repo.append_audit_log(entry)
