"""Response Schemas for Room Lifecycle, Guest Join, Presence, and Hot-Config (EP04-S2..S4)."""

from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

TranscriptExportFormat = Literal["txt", "md", "srt", "vtt", "csv"]


class DuplexRoutingInfo(BaseModel):
    """Bidirectional full-duplex routing metadata for 1_ON_1 rooms (FR-204)."""

    enabled: bool = False
    pair: list[str] = Field(default_factory=list)
    burn_rate_multiplier: int = Field(default=1, alias="burnRateMultiplier")

    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)


class RoomLanguageOption(BaseModel):
    """Target language availability with TTS support flag."""

    code: str
    tts_supported: bool = Field(alias="ttsSupported")

    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)


class RoomResponse(BaseModel):
    """Full room representation returned to Host and authorized Listeners."""

    room_id: str = Field(alias="roomId")
    room_code: str = Field(alias="roomCode")
    host_id: str = Field(alias="hostId")
    title: str
    mode: str
    status: str
    source_lang: str = Field(alias="sourceLang")
    target_langs: list[str] = Field(alias="targetLangs")
    max_listeners: int = Field(alias="maxListeners")
    active_listeners: int = Field(default=0, alias="activeListeners")
    has_passcode: bool = Field(default=False, alias="hasPasscode")
    allow_listener_download: bool = Field(default=False, alias="allowListenerDownload")
    max_duration_minutes: int | None = Field(default=None, alias="maxDurationMinutes")
    join_url: str = Field(alias="joinUrl")
    estimated_burn_rate_per_min_credits: Decimal = Field(alias="estimatedBurnRatePerMinCredits")
    duplex_routing: DuplexRoutingInfo = Field(alias="duplexRouting")
    total_credits_used: Decimal = Field(alias="totalCreditsUsed")
    total_duration_sec: int = Field(alias="totalDurationSec")
    transcript_status: str = Field(default="NONE", alias="transcriptStatus")
    summary_status: str = Field(default="NONE", alias="summaryStatus")
    started_at: datetime | None = Field(default=None, alias="startedAt")
    ended_at: datetime | None = Field(default=None, alias="endedAt")
    created_at: datetime = Field(alias="createdAt")

    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)


class RoomListResponse(BaseModel):
    """Paginated list of rooms owned by the authenticated Host."""

    items: list[RoomResponse]
    total: int
    limit: int
    offset: int

    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)


class RoomCheckResponse(BaseModel):
    """Public pre-join room inspection payload (GET /api/v1/rooms/check/{roomCode})."""

    room_id: str = Field(alias="roomId")
    room_code: str = Field(alias="roomCode")
    title: str
    mode: str
    status: str
    source_lang: str = Field(alias="sourceLang")
    target_langs: list[RoomLanguageOption] = Field(alias="targetLangs")
    requires_passcode: bool = Field(alias="requiresPasscode")
    active_listeners: int = Field(alias="activeListeners")
    max_listeners: int = Field(alias="maxListeners")
    is_full: bool = Field(alias="isFull")

    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)


class RealtimeTransportConfig(BaseModel):
    """AppSync Events WebSocket connection details for 1,000-listener fan-out."""

    transport: Literal["appsync"] = "appsync"
    realtime_url: str = Field(alias="realtimeUrl")
    api_key: str = Field(alias="apiKey")
    channel_prefix: str = Field(alias="channelPrefix")

    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)


class JoinRoomResponse(BaseModel):
    """Ephemeral subscribe-only credentials returned to a guest listener (FR-106)."""

    room_id: str = Field(alias="roomId")
    room_code: str = Field(alias="roomCode")
    listener_id: str = Field(alias="listenerId")
    display_name: str = Field(alias="displayName")
    preferred_lang: str = Field(alias="preferredLang")
    ephemeral_token: str = Field(alias="ephemeralToken")
    expires_in: int = Field(alias="expiresIn")
    app_sync_endpoint: str = Field(alias="appSyncEndpoint")
    channel_prefix: str = Field(alias="channelPrefix")
    realtime: RealtimeTransportConfig | None = None
    room: RoomCheckResponse

    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)


class HeartbeatResponse(BaseModel):
    """Presence heartbeat acknowledgement with current active listener count."""

    room_id: str = Field(alias="roomId")
    listener_id: str = Field(alias="listenerId")
    active_listeners: int = Field(alias="activeListeners")
    ttl_seconds: int = Field(alias="ttlSeconds")

    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)


class TranscriptSegmentResponse(BaseModel):
    """One Final subtitle segment returned from live Redis buffer or S3 archive."""

    segment_id: str = Field(alias="segmentId")
    seq_start: int = Field(alias="seqStart")
    seq_end: int = Field(alias="seqEnd")
    is_final: bool = Field(alias="isFinal")
    source_lang: str = Field(alias="sourceLang")
    source_text: str = Field(alias="sourceText")
    target_lang: str = Field(alias="targetLang")
    translated_text: str | None = Field(alias="translatedText")
    tts_audio_url: str | None = Field(default=None, alias="ttsAudioUrl")
    start_time_ms: int | None = Field(default=None, alias="startTimeMs")
    end_time_ms: int | None = Field(default=None, alias="endTimeMs")
    ts: int
    # True for sentences recovered from audio spoken while the speaker was offline.
    backfill: bool = False

    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)


class RoomTranscriptListResponse(BaseModel):
    """Paginated live transcript history for late-joining listeners and F5 reloads."""

    room_id: str = Field(alias="roomId")
    lang: str
    segments: list[TranscriptSegmentResponse]

    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)


class TranscriptDownloadResponse(BaseModel):
    """Presigned S3 download URL for an exported room transcript."""

    download_url: str = Field(alias="downloadUrl")
    expires_in_sec: int = Field(alias="expiresInSec")

    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)
