"""Centralized Plan EntitlementGuard with Redis Cache (TTL 15m) & PostgreSQL Fallback.

Evaluates DB-driven plan entitlements without hard-coding plan checks across routers/services.
"""

import json
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import redis.asyncio as aioredis
from redis.exceptions import RedisError

from app.core.exceptions import UpgradeRequiredException
from app.repositories.plan_repository import PlanRepository
from app.schemas.entitlements import (
    AI_SUMMARY_LEVEL_ORDER,
    ANALYTICS_LEVEL_ORDER,
    BRANDING_LEVEL_ORDER,
    DEFAULT_PLANS_SEED,
    PlanEntitlements,
)

logger = logging.getLogger(__name__)

ENTITLEMENTS_CACHE_TTL_SECONDS = 900  # 15 minutes

# Pre-parsed canonical plan entitlements ordered from lowest tier (FREE) to highest (ENTERPRISE)
# so UpgradeRequiredException can always report the lowest plan that unlocks a feature.
_CANONICAL_TIERS: list[tuple[str, PlanEntitlements]] = [
    (str(p["code"]), PlanEntitlements.model_validate(p["entitlements"]))
    for p in sorted(DEFAULT_PLANS_SEED, key=lambda item: int(item["sort_order"]))
]

_BOOLEAN_FEATURE_MAP: dict[str, str] = {
    "allowTts": "allow_tts",
    "allowRoomPasscode": "allow_room_passcode",
    "allowScheduledRooms": "allow_scheduled_rooms",
    "allowTtsVoiceSelection": "allow_tts_voice_selection",
    "allowProfanityFilter": "allow_profanity_filter",
    "allowListenerDownload": "allow_listener_download",
    "allowAutoDegradeTts": "allow_auto_degrade_tts",
    "allowAutoTopup": "allow_auto_topup",
    "allowVatInvoice": "allow_vat_invoice",
}

_NUMERIC_LIMIT_MAP: dict[str, str] = {
    "maxTargetLangs": "max_target_langs",
    "maxListeners": "max_listeners",
    "maxConcurrentRooms": "max_concurrent_rooms",
    "maxSpeakersPerRoom": "max_speakers_per_room",
    "maxCustomVocabs": "max_custom_vocabs",
    "maxTermsPerVocab": "max_terms_per_vocab",
}


_VALID_EXPORT_FORMATS: frozenset[str] = frozenset({"txt", "md", "srt", "vtt", "csv"})

@dataclass(frozen=True, slots=True)
class ResolvedEntitlements:
    """Effective plan code and parsed PlanEntitlements for a Host."""

    plan_code: str
    entitlements: PlanEntitlements


def _cache_key(host_id: str) -> str:
    return f"host:{host_id}:entitlements"


class EntitlementGuard:
    """Enforces DB-driven subscription plan feature gates with Redis caching."""

    def __init__(
        self,
        plan_repo: PlanRepository,
        redis_client: aioredis.Redis | None = None,
    ) -> None:
        self.plan_repo = plan_repo
        self.redis = redis_client

    async def get_entitlements(self, host_id: str) -> ResolvedEntitlements:
        """Resolve a host's effective plan entitlements (Redis cache -> PostgreSQL fallback)."""
        if self.redis is not None:
            try:
                cached = await self.redis.get(_cache_key(host_id))
                if cached:
                    payload = json.loads(cached)
                    if isinstance(payload, dict):
                        return ResolvedEntitlements(
                            plan_code=str(payload["planCode"]),
                            entitlements=PlanEntitlements.model_validate(payload["entitlements"]),
                        )
            except (RedisError, ValueError, KeyError, TypeError) as exc:
                logger.warning("Entitlements Redis read failed for host %s: %s", host_id, exc)

        resolved = await self._load_from_db(host_id)

        if self.redis is not None:
            try:
                serialized = json.dumps(
                    {
                        "planCode": resolved.plan_code,
                        "entitlements": resolved.entitlements.model_dump(by_alias=True),
                    }
                )
                await self.redis.set(
                    _cache_key(host_id),
                    serialized,
                    ex=ENTITLEMENTS_CACHE_TTL_SECONDS,
                )
            except RedisError as exc:
                logger.warning("Entitlements Redis write failed for host %s: %s", host_id, exc)

        return resolved

    async def invalidate(self, host_id: str) -> None:
        """Invalidate cached entitlements immediately after a plan change or downgrade."""
        if self.redis is None:
            return
        try:
            await self.redis.delete(_cache_key(host_id))
        except RedisError as exc:
            logger.warning("Entitlements Redis delete failed for host %s: %s", host_id, exc)

    async def _load_from_db(self, host_id: str) -> ResolvedEntitlements:
        subscription = await self.plan_repo.get_subscription_by_host_id(
            host_id, include_plan=True
        )
        # Only ACTIVE and PAST_DUE (3-day Grace Period) subscriptions grant paid plan entitlements.
        if (
            subscription is not None
            and subscription.plan is not None
            and subscription.status in ("ACTIVE", "PAST_DUE")
        ):
            return ResolvedEntitlements(
                plan_code=subscription.plan.code,
                entitlements=PlanEntitlements.model_validate(subscription.plan.entitlements),
            )

        # Fallback to FREE plan if a host has no active/grace subscription.
        free_plan = await self.plan_repo.get_plan_by_code("FREE")
        if free_plan is not None:
            return ResolvedEntitlements(
                plan_code=free_plan.code,
                entitlements=PlanEntitlements.model_validate(free_plan.entitlements),
            )

        return ResolvedEntitlements(plan_code="FREE", entitlements=PlanEntitlements())

    @staticmethod
    def _find_required_plan(predicate: Any) -> str:
        for code, tier_ent in _CANONICAL_TIERS:
            if predicate(tier_ent):
                return code
        return "ENTERPRISE"

    async def require_feature(self, host_id: str, feature: str) -> ResolvedEntitlements:
        """Ensure the host's plan enables a boolean entitlement flag (e.g., 'allowTts')."""
        valid_attrs = set(_BOOLEAN_FEATURE_MAP.values())
        attr = _BOOLEAN_FEATURE_MAP.get(feature, feature)
        if attr not in valid_attrs:
            raise ValueError(f"Unknown boolean entitlement feature: {feature}")
        resolved = await self.get_entitlements(host_id)
        if not bool(getattr(resolved.entitlements, attr, False)):
            required = self._find_required_plan(lambda ent: bool(getattr(ent, attr, False)))
            raise UpgradeRequiredException(
                message=f"Feature '{feature}' requires the {required} plan or higher.",
                feature=feature,
                required_plan=required,
                current_plan=resolved.plan_code,
            )
        return resolved

    async def require_room_mode(self, host_id: str, mode: str) -> ResolvedEntitlements:
        """Ensure the host's plan allows the requested room mode ('1_ON_1' or 'BROADCAST')."""
        if mode not in ("1_ON_1", "BROADCAST"):
            raise ValueError(f"Unknown room mode: {mode}")
        resolved = await self.get_entitlements(host_id)
        if mode not in resolved.entitlements.allowed_room_modes:
            required = self._find_required_plan(lambda ent: mode in ent.allowed_room_modes)
            raise UpgradeRequiredException(
                message=f"Room mode '{mode}' requires the {required} plan or higher.",
                feature="allowedRoomModes",
                required_plan=required,
                current_plan=resolved.plan_code,
                details={"requestedMode": mode},
            )
        return resolved

    async def require_limit(
        self,
        host_id: str,
        limit_key: str,
        requested_value: int,
    ) -> ResolvedEntitlements:
        """Ensure requested_value does not exceed the plan's numeric cap."""
        valid_attrs = set(_NUMERIC_LIMIT_MAP.values())
        attr = _NUMERIC_LIMIT_MAP.get(limit_key, limit_key)
        if attr not in valid_attrs:
            raise ValueError(f"Unknown numeric entitlement limit: {limit_key}")
        resolved = await self.get_entitlements(host_id)
        allowed_max = int(getattr(resolved.entitlements, attr))
        if requested_value > allowed_max:
            required = self._find_required_plan(
                lambda ent: int(getattr(ent, attr)) >= requested_value
            )
            raise UpgradeRequiredException(
                message=(
                    f"Requested {limit_key}={requested_value} exceeds your plan limit "
                    f"({allowed_max}). Upgrade to {required} or higher."
                ),
                feature=limit_key,
                required_plan=required,
                current_plan=resolved.plan_code,
                details={"limit": allowed_max, "requested": requested_value},
            )
        return resolved

    async def require_export_format(
        self,
        host_id: str,
        fmt: str,
        *,
        granted_at_end: Sequence[str] | None = None,
    ) -> ResolvedEntitlements:
        """Ensure the host's current plan or END_ROOM snapshot allows the requested format."""
        normalized_fmt = fmt.strip().lower()
        if normalized_fmt not in _VALID_EXPORT_FORMATS:
            raise ValueError(f"Unknown transcript export format: {fmt}")
        resolved = await self.get_entitlements(host_id)
        normalized_granted = {f.strip().lower() for f in (granted_at_end or ())}
        if (
            normalized_fmt not in resolved.entitlements.export_formats
            and normalized_fmt not in normalized_granted
        ):
            required = self._find_required_plan(
                lambda ent: normalized_fmt in ent.export_formats
            )
            raise UpgradeRequiredException(
                message=(
                    f"Export format '.{normalized_fmt}' requires the {required} plan or higher."
                ),
                feature="exportFormats",
                required_plan=required,
                current_plan=resolved.plan_code,
                details={"format": normalized_fmt},
            )
        return resolved

    async def require_ai_summary(
        self,
        host_id: str,
        *,
        multilingual: bool = False,
    ) -> ResolvedEntitlements:
        """Ensure the host's plan allows AI Meeting Summary (source-only or multilingual)."""
        needed_level = "MULTILINGUAL" if multilingual else "SOURCE_ONLY"
        needed_rank = AI_SUMMARY_LEVEL_ORDER[needed_level]
        resolved = await self.get_entitlements(host_id)
        current_rank = AI_SUMMARY_LEVEL_ORDER[resolved.entitlements.ai_summary_level]
        if current_rank < needed_rank:
            required = self._find_required_plan(
                lambda ent: AI_SUMMARY_LEVEL_ORDER[ent.ai_summary_level] >= needed_rank
            )
            raise UpgradeRequiredException(
                message=f"AI Summary ({needed_level}) requires the {required} plan or higher.",
                feature="aiSummaryLevel",
                required_plan=required,
                current_plan=resolved.plan_code,
            )
        return resolved

    async def require_branding_level(self, host_id: str, level: str) -> ResolvedEntitlements:
        """Ensure the host's plan supports the requested room branding level."""
        if level not in BRANDING_LEVEL_ORDER:
            raise ValueError(f"Unknown branding level: {level}")
        needed_rank = BRANDING_LEVEL_ORDER[level]
        resolved = await self.get_entitlements(host_id)
        current_rank = BRANDING_LEVEL_ORDER[resolved.entitlements.branding_level]
        if current_rank < needed_rank:
            required = self._find_required_plan(
                lambda ent: BRANDING_LEVEL_ORDER[ent.branding_level] >= needed_rank
            )
            raise UpgradeRequiredException(
                message=f"Branding level '{level}' requires the {required} plan or higher.",
                feature="brandingLevel",
                required_plan=required,
                current_plan=resolved.plan_code,
            )
        return resolved

    async def require_analytics_level(self, host_id: str, level: str) -> ResolvedEntitlements:
        """Ensure the host's plan supports the requested session analytics level."""
        if level not in ANALYTICS_LEVEL_ORDER:
            raise ValueError(f"Unknown analytics level: {level}")
        needed_rank = ANALYTICS_LEVEL_ORDER[level]
        resolved = await self.get_entitlements(host_id)
        current_rank = ANALYTICS_LEVEL_ORDER[resolved.entitlements.analytics_level]
        if current_rank < needed_rank:
            required = self._find_required_plan(
                lambda ent: ANALYTICS_LEVEL_ORDER[ent.analytics_level] >= needed_rank
            )
            raise UpgradeRequiredException(
                message=f"Analytics level '{level}' requires the {required} plan or higher.",
                feature="analyticsLevel",
                required_plan=required,
                current_plan=resolved.plan_code,
            )
        return resolved
