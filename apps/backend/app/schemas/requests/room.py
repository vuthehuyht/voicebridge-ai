"""Request Schemas for Room Lifecycle, Guest Join, Presence, and Hot-Config (EP04-S2..S4)."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

RoomModeLiteral = Literal["1_ON_1", "BROADCAST"]
RoomStateActionLiteral = Literal["START", "PAUSE", "RESUME", "END_ROOM"]


def _normalize_lang_code(raw: str) -> str:
    cleaned = raw.strip()
    if len(cleaned) < 2 or len(cleaned) > 16:
        raise ValueError(f"Invalid language code '{raw}'")
    return cleaned


class CreateRoomRequest(BaseModel):
    """Create a new realtime translation room in IDLE Mic Check Lobby mode (FR-201)."""

    title: str = Field(..., min_length=1, max_length=255)
    mode: RoomModeLiteral = Field(default="BROADCAST")
    source_lang: str = Field(default="vi-VN", alias="sourceLang", min_length=2, max_length=16)
    target_langs: list[str] = Field(..., alias="targetLangs", min_length=1, max_length=10)
    passcode: str | None = Field(default=None, min_length=4, max_length=32)
    allow_listener_download: bool = Field(default=False, alias="allowListenerDownload")
    auto_degrade_tts: bool = Field(default=True, alias="autoDegradeTts")

    model_config = ConfigDict(populate_by_name=True)

    @field_validator("title")
    @classmethod
    def _clean_title(cls, value: str) -> str:
        trimmed = value.strip()
        if not trimmed:
            raise ValueError("Room title must not be empty")
        return trimmed

    @field_validator("source_lang")
    @classmethod
    def _clean_source_lang(cls, value: str) -> str:
        return _normalize_lang_code(value)

    @field_validator("target_langs")
    @classmethod
    def _clean_target_langs(cls, values: list[str]) -> list[str]:
        deduped: list[str] = []
        seen: set[str] = set()
        for item in values:
            code = _normalize_lang_code(item)
            if code not in seen:
                seen.add(code)
                deduped.append(code)
        if not deduped:
            raise ValueError("At least one target language is required")
        return deduped

    @field_validator("passcode")
    @classmethod
    def _clean_passcode(cls, value: str | None) -> str | None:
        if value is None:
            return None
        trimmed = value.strip()
        return trimmed or None

    @model_validator(mode="after")
    def _validate_languages_distinct(self) -> "CreateRoomRequest":
        if self.source_lang in self.target_langs:
            raise ValueError("Target languages must not include the source language")
        if self.mode == "1_ON_1" and len(self.target_langs) > 1:
            raise ValueError("1_ON_1 mode supports exactly 1 target language")
        return self


class JoinRoomRequest(BaseModel):
    """Guest listener joins an active or lobby room using roomCode (FR-106, FR-202)."""

    room_code: str = Field(..., alias="roomCode", min_length=6, max_length=16)
    passcode: str | None = Field(default=None, max_length=32)
    display_name: str = Field(..., alias="displayName", min_length=1, max_length=64)
    preferred_lang: str | None = Field(default=None, alias="preferredLang", max_length=16)

    model_config = ConfigDict(populate_by_name=True)

    @field_validator("display_name")
    @classmethod
    def _clean_display_name(cls, value: str) -> str:
        trimmed = value.strip()
        if not trimmed:
            raise ValueError("Display name must not be empty")
        return trimmed


class HeartbeatRequest(BaseModel):
    """Listener presence heartbeat keeping active count and TTS counts accurate (TASK-ROOM-13)."""

    preferred_lang: str | None = Field(default=None, alias="preferredLang", max_length=16)
    tts_enabled: bool | None = Field(default=None, alias="ttsEnabled")

    model_config = ConfigDict(populate_by_name=True)


class UpdateRoomLanguagesRequest(BaseModel):
    """Update target languages while the room is IDLE (FR-203, TASK-ROOM-07)."""

    target_langs: list[str] = Field(..., alias="targetLangs", min_length=1, max_length=10)

    model_config = ConfigDict(populate_by_name=True)

    @field_validator("target_langs")
    @classmethod
    def _clean_target_langs(cls, values: list[str]) -> list[str]:
        deduped: list[str] = []
        seen: set[str] = set()
        for item in values:
            code = _normalize_lang_code(item)
            if code not in seen:
                seen.add(code)
                deduped.append(code)
        if not deduped:
            raise ValueError("At least one target language is required")
        return deduped


class UpdateRoomPermissionsRequest(BaseModel):
    """Update listener permissions such as transcript download while IDLE (TASK-ROOM-08)."""

    allow_listener_download: bool = Field(..., alias="allowListenerDownload")

    model_config = ConfigDict(populate_by_name=True)


class RoomStateActionRequest(BaseModel):
    """Transition a room across IDLE -> ACTIVE <-> PAUSED -> ENDED (FR-205, TASK-ROOM-09..11)."""

    action: RoomStateActionLiteral
