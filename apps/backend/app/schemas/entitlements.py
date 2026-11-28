"""Typed Plan Entitlements Schema and Canonical Seed Catalog.

Defines the 22 DB-driven feature entitlement keys stored in `plans.entitlements`
and the canonical seed data for the 4 fixed subscription plans and 3 credit packs.
"""

from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

RoomMode = Literal["1_ON_1", "BROADCAST"]
BrandingLevel = Literal["NONE", "CUSTOM_LOGO", "WHITE_LABEL"]
AiSummaryLevel = Literal["NONE", "SOURCE_ONLY", "MULTILINGUAL"]
AnalyticsLevel = Literal["BASIC", "DETAILED_CSV", "DETAILED_PDF"]

PLAN_TIER_ORDER: dict[str, int] = {
    "FREE": 1,
    "PRO": 2,
    "BUSINESS": 3,
    "ENTERPRISE": 4,
}

BRANDING_LEVEL_ORDER: dict[str, int] = {
    "NONE": 0,
    "CUSTOM_LOGO": 1,
    "WHITE_LABEL": 2,
}

AI_SUMMARY_LEVEL_ORDER: dict[str, int] = {
    "NONE": 0,
    "SOURCE_ONLY": 1,
    "MULTILINGUAL": 2,
}

ANALYTICS_LEVEL_ORDER: dict[str, int] = {
    "BASIC": 0,
    "DETAILED_CSV": 1,
    "DETAILED_PDF": 2,
}


def _default_room_modes() -> list[RoomMode]:
    return ["1_ON_1"]


class PlanEntitlements(BaseModel):
    """Feature flags and numeric limits enforced by EntitlementGuard."""

    # Room & Control
    allowed_room_modes: list[RoomMode] = Field(
        default_factory=_default_room_modes, alias="allowedRoomModes"
    )
    max_target_langs: int = Field(default=1, ge=1, alias="maxTargetLangs")
    max_listeners: int = Field(default=2, ge=1, alias="maxListeners")
    max_concurrent_rooms: int = Field(default=1, ge=1, alias="maxConcurrentRooms")
    max_room_duration_minutes: int | None = Field(default=15, alias="maxRoomDurationMinutes")
    allow_room_passcode: bool = Field(default=False, alias="allowRoomPasscode")
    allow_scheduled_rooms: bool = Field(default=False, alias="allowScheduledRooms")
    max_speakers_per_room: int = Field(default=1, ge=1, alias="maxSpeakersPerRoom")
    branding_level: BrandingLevel = Field(default="NONE", alias="brandingLevel")

    # AI & Voice
    allow_tts: bool = Field(default=False, alias="allowTts")
    allow_tts_voice_selection: bool = Field(default=False, alias="allowTtsVoiceSelection")
    allow_profanity_filter: bool = Field(default=False, alias="allowProfanityFilter")
    max_custom_vocabs: int = Field(default=0, ge=0, alias="maxCustomVocabs")
    max_terms_per_vocab: int = Field(default=0, ge=0, alias="maxTermsPerVocab")

    # Transcripts & Post-session
    transcript_retention_days: int = Field(default=7, ge=1, alias="transcriptRetentionDays")
    export_formats: list[str] = Field(default_factory=list, alias="exportFormats")
    allow_listener_download: bool = Field(default=False, alias="allowListenerDownload")
    ai_summary_level: AiSummaryLevel = Field(default="NONE", alias="aiSummaryLevel")
    analytics_level: AnalyticsLevel = Field(default="BASIC", alias="analyticsLevel")

    # Billing & Payments
    allow_auto_degrade_tts: bool = Field(default=False, alias="allowAutoDegradeTts")
    allow_auto_topup: bool = Field(default=False, alias="allowAutoTopup")
    allow_vat_invoice: bool = Field(default=False, alias="allowVatInvoice")

    model_config = ConfigDict(populate_by_name=True)


DEFAULT_PLANS_SEED: list[dict[str, Any]] = [
    {
        "code": "FREE",
        "name": "Free",
        "price_usd": Decimal("0.00"),
        "monthly_credits": Decimal("0.00"),
        "topup_bonus_pct": 0,
        "sort_order": 1,
        "entitlements": {
            "allowedRoomModes": ["1_ON_1"],
            "maxTargetLangs": 1,
            "maxListeners": 2,
            "maxConcurrentRooms": 1,
            "maxRoomDurationMinutes": 15,
            "allowRoomPasscode": False,
            "allowScheduledRooms": False,
            "maxSpeakersPerRoom": 1,
            "brandingLevel": "NONE",
            "allowTts": False,
            "allowTtsVoiceSelection": False,
            "allowProfanityFilter": False,
            "maxCustomVocabs": 0,
            "maxTermsPerVocab": 0,
            "transcriptRetentionDays": 7,
            "exportFormats": [],
            "allowListenerDownload": False,
            "aiSummaryLevel": "NONE",
            "analyticsLevel": "BASIC",
            "allowAutoDegradeTts": False,
            "allowAutoTopup": False,
            "allowVatInvoice": False,
        },
    },
    {
        "code": "PRO",
        "name": "Pro",
        "price_usd": Decimal("19.00"),
        "monthly_credits": Decimal("1800.00"),
        "topup_bonus_pct": 5,
        "sort_order": 2,
        "entitlements": {
            "allowedRoomModes": ["1_ON_1", "BROADCAST"],
            "maxTargetLangs": 3,
            "maxListeners": 100,
            "maxConcurrentRooms": 1,
            "maxRoomDurationMinutes": None,
            "allowRoomPasscode": True,
            "allowScheduledRooms": True,
            "maxSpeakersPerRoom": 1,
            "brandingLevel": "NONE",
            "allowTts": True,
            "allowTtsVoiceSelection": False,
            "allowProfanityFilter": True,
            "maxCustomVocabs": 2,
            "maxTermsPerVocab": 50,
            "transcriptRetentionDays": 30,
            "exportFormats": ["txt", "md"],
            "allowListenerDownload": False,
            "aiSummaryLevel": "SOURCE_ONLY",
            "analyticsLevel": "BASIC",
            "allowAutoDegradeTts": True,
            "allowAutoTopup": False,
            "allowVatInvoice": False,
        },
    },
    {
        "code": "BUSINESS",
        "name": "Business",
        "price_usd": Decimal("59.00"),
        "monthly_credits": Decimal("6000.00"),
        "topup_bonus_pct": 10,
        "sort_order": 3,
        "entitlements": {
            "allowedRoomModes": ["1_ON_1", "BROADCAST"],
            "maxTargetLangs": 6,
            "maxListeners": 300,
            "maxConcurrentRooms": 3,
            "maxRoomDurationMinutes": None,
            "allowRoomPasscode": True,
            "allowScheduledRooms": True,
            "maxSpeakersPerRoom": 3,
            "brandingLevel": "CUSTOM_LOGO",
            "allowTts": True,
            "allowTtsVoiceSelection": True,
            "allowProfanityFilter": True,
            "maxCustomVocabs": 10,
            "maxTermsPerVocab": 256,
            "transcriptRetentionDays": 90,
            "exportFormats": ["txt", "md", "srt", "vtt", "csv"],
            "allowListenerDownload": True,
            "aiSummaryLevel": "MULTILINGUAL",
            "analyticsLevel": "DETAILED_CSV",
            "allowAutoDegradeTts": True,
            "allowAutoTopup": True,
            "allowVatInvoice": True,
        },
    },
    {
        "code": "ENTERPRISE",
        "name": "Enterprise",
        "price_usd": Decimal("199.00"),
        "monthly_credits": Decimal("21000.00"),
        "topup_bonus_pct": 15,
        "sort_order": 4,
        "entitlements": {
            "allowedRoomModes": ["1_ON_1", "BROADCAST"],
            "maxTargetLangs": 10,
            "maxListeners": 1000,
            "maxConcurrentRooms": 10,
            "maxRoomDurationMinutes": None,
            "allowRoomPasscode": True,
            "allowScheduledRooms": True,
            "maxSpeakersPerRoom": 10,
            "brandingLevel": "WHITE_LABEL",
            "allowTts": True,
            "allowTtsVoiceSelection": True,
            "allowProfanityFilter": True,
            "maxCustomVocabs": 999,
            "maxTermsPerVocab": 256,
            "transcriptRetentionDays": 365,
            "exportFormats": ["txt", "md", "srt", "vtt", "csv"],
            "allowListenerDownload": True,
            "aiSummaryLevel": "MULTILINGUAL",
            "analyticsLevel": "DETAILED_PDF",
            "allowAutoDegradeTts": True,
            "allowAutoTopup": True,
            "allowVatInvoice": True,
        },
    },
]

DEFAULT_CREDIT_PACKS_SEED: list[dict[str, Any]] = [
    {
        "code": "PACK_S",
        "name": "Starter Pack",
        "price_usd": Decimal("10.00"),
        "base_credits": Decimal("1000.00"),
        "sort_order": 1,
    },
    {
        "code": "PACK_M",
        "name": "Growth Pack",
        "price_usd": Decimal("30.00"),
        "base_credits": Decimal("3000.00"),
        "sort_order": 2,
    },
    {
        "code": "PACK_L",
        "name": "Scale Pack",
        "price_usd": Decimal("100.00"),
        "base_credits": Decimal("10000.00"),
        "sort_order": 3,
    },
]
