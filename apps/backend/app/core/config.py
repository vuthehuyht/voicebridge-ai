"""Application Configuration & Dynamic Environment Settings.

Provides structured, nested domain configuration sub-models loaded via
Pydantic Settings with cascading .env file resolution.
"""

import os
import sys
from decimal import Decimal
from functools import lru_cache
from typing import Literal

from pydantic import BaseModel, Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

EnvironmentType = Literal["local", "test", "dev", "staging", "production"]


def _resolve_env_files() -> tuple[str, ...]:
    """Resolve cascading environment files in priority order without failing if absent."""
    current_env = os.getenv("ENV", "local")
    candidates = [".env"]
    # Terraform `environments/local` renders `.env.dev`; load it automatically for local runs
    # while keeping pytest suites isolated from real AWS credentials on developer machines.
    if current_env == "local" and "pytest" not in sys.modules:
        candidates.append(".env.dev")
    candidates.extend([f".env.{current_env}", ".env.local"])
    if custom_env_file := os.getenv("ENV_FILE"):
        candidates.append(custom_env_file)
    return tuple(dict.fromkeys(candidates))


# -----------------------------------------------------------------------------
# Nested Domain Sub-models
# -----------------------------------------------------------------------------


class AppConfig(BaseModel):
    """Core FastAPI runtime metadata and security origins."""

    env: EnvironmentType = "local"
    name: str = "voicebridgeai-backend"
    project_name: str = "voicebridgeai"
    log_level: str = "INFO"
    cors_origins: list[str] = ["http://localhost:3000"]
    cookie_secure: bool | None = None

    @property
    def is_local(self) -> bool:
        """Check whether runtime is purely local or test."""
        return self.env in ("local", "test")

    @property
    def use_secure_cookies(self) -> bool:
        """Whether auth cookies must carry the Secure attribute."""
        if self.cookie_secure is not None:
            return self.cookie_secure
        return not self.is_local


class DatabaseConfig(BaseModel):
    """PostgreSQL 16 Async Connection Pool settings."""

    url: str = Field(
        default="postgresql+asyncpg://postgres:postgres@localhost:5432/voicebridgeai_db",
        description="Asyncpg database URL connection string",
    )
    pool_size: int = 10
    max_overflow: int = 20
    pool_timeout: int = 30
    echo: bool = False


class RedisConfig(BaseModel):
    """ElastiCache Redis / EC2 standalone connection parameters."""

    url: str = "redis://localhost:6379/0"


class CognitoConfig(BaseModel):
    """Amazon Cognito User Pool & App Client configuration."""

    user_pool_id: str = "ap-southeast-1_local"
    client_id: str = "local_client_id"


class S3Config(BaseModel):
    """Amazon S3 Media Bucket and CloudFront CDN distribution."""

    bucket_name: str = "voicebridgeai-local-media"
    cdn_base_url: str = "http://localhost:8000/media"


class AppSyncConfig(BaseModel):
    """AWS AppSync Realtime WebSocket and Events API settings."""

    endpoint_url: str | None = None
    realtime_url: str | None = None
    api_key: str | None = None


class AIServicesConfig(BaseModel):
    """AWS AI Pipeline configurations (Transcribe, Translate, Polly, Bedrock)."""

    transcribe_language_code: str = "en-US"
    translate_default_target: str = "vi"
    polly_voice_id: str = "Joanna"
    polly_neural_engine: str = "neural"
    bedrock_model_id: str = "global.anthropic.claude-haiku-4-5-20251001-v1:0"
    bedrock_region: str | None = None
    bedrock_max_output_tokens: int = 2048


class SecurityConfig(BaseModel):
    """Cryptographic secrets and authentication parameters."""

    jwt_secret_key: str = "default-insecure-dev-jwt-secret-key-32chars-min!"  # noqa: S105
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60
    refresh_token_expire_days: int = 30
    email_hash_pepper: str | None = None

    @property
    def effective_email_hash_pepper(self) -> str:
        """Return explicit email hash pepper if configured, otherwise fall back to JWT secret."""
        return (self.email_hash_pepper or "").strip() or self.jwt_secret_key


class SesConfig(BaseModel):
    """Amazon SES transactional email notification settings."""

    sender_email: str = "no-reply@voicebridgeai.local"


class AntiAbuseConfig(BaseModel):
    """Registration anti-abuse controls for FREE accounts (FR-101.4)."""

    register_ip_max_attempts: int = 5
    register_ip_window_seconds: int = 86400


class CreditSweepConfig(BaseModel):
    """Background hourly credit/subscription expiry & reminder sweep settings."""

    enabled: bool = True
    interval_seconds: int = 3600
    lock_ttl_seconds: int = 3300


class SpeakerOfflineConfig(BaseModel):
    """Auto-PAUSE of ACTIVE rooms whose Host ingest stayed offline too long (EP09-S7)."""

    enabled: bool = True
    interval_seconds: int = 30
    threshold_seconds: int = 900


class TranscriptExportConfig(BaseModel):
    """Outbox worker polling ended rooms and exporting transcripts to S3."""

    enabled: bool = True
    interval_seconds: int = 10
    batch_size: int = 5
    max_attempts: int = 5
    stale_after_seconds: int = 300
    retry_base_seconds: int = 30


class StripeConfig(BaseModel):
    """Stripe REST API and webhook verification settings."""

    secret_key: str | None = None
    webhook_secret: str | None = None
    api_base_url: str = "https://api.stripe.com"
    frontend_base_url: str = "http://localhost:3000"
    webhook_tolerance_seconds: int = 300
    request_timeout_seconds: float = 15.0

    @property
    def is_live_configured(self) -> bool:
        """True when a real Stripe secret key is present."""
        return bool((self.secret_key or "").strip())


class VietQRConfig(BaseModel):
    """VietQR EMVCo / NAPAS 247 generation and SePay webhook settings."""

    # No bank defaults: a QR with a real account number but a defaulted BIN would send customer
    # money to the wrong bank. Local/test fall back to a sandbox account in the service.
    bank_bin: str = ""
    bank_name: str = ""
    account_number: str = ""
    account_name: str = ""
    webhook_api_key: str | None = None
    webhook_secret: str | None = None
    expiry_minutes: int = 15
    # A transfer with the exact reference and enough money that lands this long after the QR
    # expired is still fulfilled automatically (a Host who scanned at minute 14).
    late_payment_grace_minutes: int = 30
    amount_tolerance_vnd: int = 1000
    default_usd_to_vnd_rate: int = 25500

    @property
    def is_configured(self) -> bool:
        """True when the receiving bank account and a webhook credential are all set.

        Without a webhook credential every IPN is rejected, so no QR payment could ever be
        credited automatically; issuing QRs then would take money we cannot match.
        """
        bank_fields = (self.bank_bin, self.bank_name, self.account_number, self.account_name)
        has_webhook_auth = bool(
            (self.webhook_api_key or "").strip() or (self.webhook_secret or "").strip()
        )
        return all(field.strip() for field in bank_fields) and has_webhook_auth


class BillingConfig(BaseModel):
    """Per-second Credit Billing conversion rates and AWS COGS reference rates."""

    base_credits_per_min: Decimal = Decimal("5.00")
    extra_lang_credits_per_min: Decimal = Decimal("2.00")
    stt_credits_per_min: Decimal = Decimal("5.50")
    mt_credits_per_1k_chars: Decimal = Decimal("3.50")
    tts_credits_per_1k_chars: Decimal = Decimal("4.00")
    listener_credits_per_100_min: Decimal = Decimal("0.50")
    stt_cogs_usd_per_min: Decimal = Decimal("0.024")
    mt_cogs_usd_per_1k_chars: Decimal = Decimal("0.015")
    tts_cogs_usd_per_1k_chars: Decimal = Decimal("0.016")
    fanout_cogs_usd_per_100_min: Decimal = Decimal("0.002")
    tick_interval_seconds: float = 1.0
    flush_interval_seconds: float = 15.0
    burn_rate_window_seconds: int = 30


class AudioIngestConfig(BaseModel):
    """WebSocket binary audio ingest, Redis ring buffer, ACK, and auto-pause settings (FR-302)."""

    stream_maxlen: int = 100
    ack_interval_ms: int = 500
    silence_auto_pause_seconds: int = 900
    max_frame_bytes: int = 16384
    state_ttl_seconds: int = 3600
    # Must outlive a long PAUSE and the post-END_ROOM export window, so it is far longer
    # than the ingest checkpoint TTL (spec 03 §2.4.4 / §3.2: 12h, same as room meta).
    transcript_ttl_seconds: int = 43200
    drain_utterance_timeout_seconds: float = Field(default=8.0, ge=0.05, le=60.0)
    handover_close_grace_seconds: float = Field(default=5.0, ge=0.05, le=30.0)


class MetricsConfig(BaseModel):
    """CloudWatch Embedded Metric Format (EMF) observability settings (FR-603)."""

    enabled: bool = False
    namespace: str = "VoiceBridgeAI"
    gauge_interval_seconds: int = Field(default=60, ge=10, le=3600)


# -----------------------------------------------------------------------------
# Root Settings Class with Dynamic Fallback & Backward Compatibility
# -----------------------------------------------------------------------------


class Settings(BaseSettings):
    """Root application configuration loaded from environment variables & env files."""

    model_config = SettingsConfigDict(
        env_file=_resolve_env_files(),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Core Application
    env: EnvironmentType = "local"
    app_name: str = "voicebridgeai-backend"
    project_name: str = "voicebridgeai"
    log_level: str = "INFO"
    cors_origins: list[str] = ["http://localhost:3000"]

    # AWS General
    aws_region: str = "ap-southeast-1"
    aws_endpoint_url: str | None = None
    aws_access_key_id: str | None = None
    aws_secret_access_key: str | None = None

    # Amazon Bedrock (On-Demand AI Meeting Summary)
    bedrock_model_id: str = "global.anthropic.claude-haiku-4-5-20251001-v1:0"
    bedrock_region: str | None = None
    bedrock_max_output_tokens: int = 2048

    # Azure AI Speech (Neural TTS for vi-VN, th-TH, id-ID)
    azure_speech_key: str | None = None
    azure_speech_region: str | None = None
    azure_speech_endpoint: str | None = None

    # Database & Cache
    database_url: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/voicebridgeai_db"
    redis_url: str = "redis://localhost:6379/0"

    # Cognito
    cognito_user_pool_id: str = "ap-southeast-1_local"
    cognito_client_id: str = "local_client_id"

    # S3 & CDN
    s3_bucket_name: str = "voicebridgeai-local-media"
    cdn_base_url: str = "http://localhost:8000/media"

    # AppSync
    appsync_endpoint_url: str | None = None
    appsync_realtime_url: str | None = None
    appsync_api_key: str | None = None

    # Security
    jwt_secret_key: str = "default-insecure-dev-jwt-secret-key-32chars-min!"  # noqa: S105
    jwt_algorithm: str = "HS256"
    email_hash_pepper: str | None = None
    cookie_secure: bool | None = None

    # SES Notifications
    ses_sender_email: str = "no-reply@voicebridgeai.local"

    # Anti-Abuse (FR-101.4)
    register_ip_max_attempts: int = 5
    register_ip_window_seconds: int = 86400

    # Credit & Subscription Sweep Worker
    credit_sweep_enabled: bool = True
    credit_sweep_interval_seconds: int = 3600
    credit_sweep_lock_ttl_seconds: int = 3300

    # Speaker Offline Auto-PAUSE Worker (EP09-S7)
    speaker_offline_enabled: bool = True
    speaker_offline_interval_seconds: int = 30
    speaker_offline_threshold_seconds: int = 900

    # Transcript Export Worker (EP08-S2)
    transcript_export_enabled: bool = True
    transcript_export_interval_seconds: int = 10
    transcript_export_batch_size: int = 5
    transcript_export_max_attempts: int = 5
    transcript_export_stale_after_seconds: int = 300
    transcript_export_retry_base_seconds: int = 30

    # Stripe Payment Gateway
    stripe_secret_key: str | None = None
    stripe_webhook_secret: str | None = None
    stripe_api_base_url: str = "https://api.stripe.com"
    frontend_base_url: str = "http://localhost:3000"
    stripe_webhook_tolerance_seconds: int = 300

    # VietQR & SePay IPN Gateway (EP03-S3)
    vietqr_bank_bin: str = ""
    vietqr_bank_name: str = ""
    vietqr_account_number: str = ""
    vietqr_account_name: str = ""
    vietqr_webhook_api_key: str | None = None
    vietqr_webhook_secret: str | None = None
    vietqr_expiry_minutes: int = 15
    vietqr_late_payment_grace_minutes: int = 30
    vietqr_amount_tolerance_vnd: int = 1000
    vietqr_default_usd_to_vnd_rate: int = 25500

    # WebSocket Binary Audio Ingest (FR-302)
    audio_ingest_stream_maxlen: int = 100
    audio_ingest_ack_interval_ms: int = 500
    audio_ingest_silence_auto_pause_seconds: int = 900
    audio_ingest_max_frame_bytes: int = 16384
    audio_ingest_transcript_ttl_seconds: int = 43200
    audio_ingest_drain_utterance_timeout_seconds: float = 8.0
    audio_ingest_handover_close_grace_seconds: float = 5.0

    # CloudWatch EMF Observability (FR-603)
    metrics_enabled: bool | None = None
    metrics_namespace: str = "VoiceBridgeAI"
    metrics_gauge_interval_seconds: int = 60

    # Per-Second Credit Billing (EPIC-07)
    billing_base_credits_per_min: Decimal = Decimal("5.00")
    billing_extra_lang_credits_per_min: Decimal = Decimal("2.00")
    billing_stt_credits_per_min: Decimal = Decimal("5.50")
    billing_mt_credits_per_1k_chars: Decimal = Decimal("3.50")
    billing_tts_credits_per_1k_chars: Decimal = Decimal("4.00")
    billing_listener_credits_per_100_min: Decimal = Decimal("0.50")
    billing_tick_interval_seconds: float = 1.0
    billing_flush_interval_seconds: float = 15.0
    billing_burn_rate_window_seconds: int = 30

    @model_validator(mode="after")
    def _validate_non_local_security_settings(self) -> "Settings":
        """Fail fast outside local/test if insecure defaults or wildcard CORS are configured."""
        if self.env in ("local", "test"):
            return self

        if "*" in self.cors_origins:
            raise ValueError("cors_origins must list explicit origins outside local/test")

        insecure_jwt_secrets = {
            "",
            "default-insecure-dev-jwt-secret-key-32chars-min!",
            "change-me-in-production",
        }
        secret = self.jwt_secret_key.strip()
        if secret in insecure_jwt_secrets or len(secret) < 32:
            raise ValueError(
                "jwt_secret_key must be an explicit >=32-char secret outside local/test"
            )

        pool_id = self.cognito_user_pool_id.strip()
        if not pool_id or pool_id.endswith("_local") or pool_id.startswith("dummy"):
            raise ValueError("cognito_user_pool_id must be a live pool ID outside local/test")

        client_id = self.cognito_client_id.strip()
        if not client_id or client_id.startswith("local_") or client_id.startswith("dummy"):
            raise ValueError("cognito_client_id must be a live client ID outside local/test")

        if self.env == "production" and self.cookie_secure is False:
            raise ValueError("cookie_secure cannot be False in production")

        pepper = (self.email_hash_pepper or "").strip()
        if len(pepper) < 32:
            raise ValueError(
                "email_hash_pepper must be an explicit >=32-char secret outside local/test"
            )
        if pepper == secret:
            raise ValueError(
                "email_hash_pepper must be distinct from jwt_secret_key outside local/test"
            )

        return self

    # Domain models
    @property
    def app(self) -> AppConfig:
        return AppConfig(
            env=self.env,
            name=self.app_name,
            project_name=self.project_name,
            log_level=self.log_level,
            cors_origins=self.cors_origins,
            cookie_secure=self.cookie_secure,
        )

    @property
    def db(self) -> DatabaseConfig:
        return DatabaseConfig(
            url=self.database_url,
            echo=self.env in ("local", "test"),
        )

    @property
    def redis(self) -> RedisConfig:
        return RedisConfig(url=self.redis_url)

    @property
    def cognito(self) -> CognitoConfig:
        return CognitoConfig(
            user_pool_id=self.cognito_user_pool_id,
            client_id=self.cognito_client_id,
        )

    @property
    def s3(self) -> S3Config:
        return S3Config(
            bucket_name=self.s3_bucket_name,
            cdn_base_url=self.cdn_base_url,
        )

    @property
    def appsync(self) -> AppSyncConfig:
        return AppSyncConfig(
            endpoint_url=self.appsync_endpoint_url,
            realtime_url=self.appsync_realtime_url,
            api_key=self.appsync_api_key,
        )

    @property
    def security(self) -> SecurityConfig:
        return SecurityConfig(
            jwt_secret_key=self.jwt_secret_key,
            jwt_algorithm=self.jwt_algorithm,
            email_hash_pepper=self.email_hash_pepper,
        )

    @property
    def ai(self) -> AIServicesConfig:
        return AIServicesConfig(
            bedrock_model_id=self.bedrock_model_id,
            bedrock_region=self.bedrock_region,
            bedrock_max_output_tokens=self.bedrock_max_output_tokens,
        )

    @property
    def ses(self) -> SesConfig:
        return SesConfig(sender_email=self.ses_sender_email)

    @property
    def anti_abuse(self) -> AntiAbuseConfig:
        return AntiAbuseConfig(
            register_ip_max_attempts=self.register_ip_max_attempts,
            register_ip_window_seconds=self.register_ip_window_seconds,
        )

    @property
    def credit_sweep(self) -> CreditSweepConfig:
        return CreditSweepConfig(
            enabled=self.credit_sweep_enabled,
            interval_seconds=self.credit_sweep_interval_seconds,
            lock_ttl_seconds=self.credit_sweep_lock_ttl_seconds,
        )

    @property
    def speaker_offline(self) -> SpeakerOfflineConfig:
        return SpeakerOfflineConfig(
            enabled=self.speaker_offline_enabled,
            interval_seconds=self.speaker_offline_interval_seconds,
            threshold_seconds=self.speaker_offline_threshold_seconds,
        )

    @property
    def transcript_export(self) -> TranscriptExportConfig:
        return TranscriptExportConfig(
            enabled=self.transcript_export_enabled,
            interval_seconds=self.transcript_export_interval_seconds,
            batch_size=self.transcript_export_batch_size,
            max_attempts=self.transcript_export_max_attempts,
            stale_after_seconds=self.transcript_export_stale_after_seconds,
            retry_base_seconds=self.transcript_export_retry_base_seconds,
        )

    @property
    def stripe(self) -> StripeConfig:
        return StripeConfig(
            secret_key=self.stripe_secret_key,
            webhook_secret=self.stripe_webhook_secret,
            api_base_url=self.stripe_api_base_url,
            frontend_base_url=self.frontend_base_url,
            webhook_tolerance_seconds=self.stripe_webhook_tolerance_seconds,
        )

    @property
    def vietqr(self) -> VietQRConfig:
        return VietQRConfig(
            bank_bin=self.vietqr_bank_bin,
            bank_name=self.vietqr_bank_name,
            account_number=self.vietqr_account_number,
            account_name=self.vietqr_account_name,
            webhook_api_key=self.vietqr_webhook_api_key,
            webhook_secret=self.vietqr_webhook_secret,
            expiry_minutes=self.vietqr_expiry_minutes,
            late_payment_grace_minutes=self.vietqr_late_payment_grace_minutes,
            amount_tolerance_vnd=self.vietqr_amount_tolerance_vnd,
            default_usd_to_vnd_rate=self.vietqr_default_usd_to_vnd_rate,
        )

    @property
    def audio_ingest(self) -> AudioIngestConfig:
        return AudioIngestConfig(
            stream_maxlen=self.audio_ingest_stream_maxlen,
            ack_interval_ms=self.audio_ingest_ack_interval_ms,
            silence_auto_pause_seconds=self.audio_ingest_silence_auto_pause_seconds,
            max_frame_bytes=self.audio_ingest_max_frame_bytes,
            transcript_ttl_seconds=self.audio_ingest_transcript_ttl_seconds,
            drain_utterance_timeout_seconds=self.audio_ingest_drain_utterance_timeout_seconds,
            handover_close_grace_seconds=self.audio_ingest_handover_close_grace_seconds,
        )

    @property
    def billing(self) -> BillingConfig:
        return BillingConfig(
            base_credits_per_min=self.billing_base_credits_per_min,
            extra_lang_credits_per_min=self.billing_extra_lang_credits_per_min,
            stt_credits_per_min=self.billing_stt_credits_per_min,
            mt_credits_per_1k_chars=self.billing_mt_credits_per_1k_chars,
            tts_credits_per_1k_chars=self.billing_tts_credits_per_1k_chars,
            listener_credits_per_100_min=self.billing_listener_credits_per_100_min,
            tick_interval_seconds=self.billing_tick_interval_seconds,
            flush_interval_seconds=self.billing_flush_interval_seconds,
            burn_rate_window_seconds=self.billing_burn_rate_window_seconds,
        )

    @property
    def metrics(self) -> MetricsConfig:
        enabled = (
            self.metrics_enabled
            if self.metrics_enabled is not None
            else self.env not in ("local", "test")
        )
        return MetricsConfig(
            enabled=enabled,
            namespace=self.metrics_namespace,
            gauge_interval_seconds=self.metrics_gauge_interval_seconds,
        )


@lru_cache
def get_settings() -> Settings:
    """Singleton getter for application configuration."""
    return Settings()
