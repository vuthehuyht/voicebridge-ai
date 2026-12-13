"""Unit tests for Application Configuration Module (app.core.config)."""

import os
from unittest import mock

import pytest
from pydantic import ValidationError

from app.core.config import Settings, _resolve_env_files, get_settings


def test_default_settings_instantiation() -> None:
    settings = get_settings()
    assert settings.app_name == "voicebridgeai-backend"
    assert settings.project_name == "voicebridgeai"
    assert settings.env == "local"
    assert settings.app.is_local is True
    assert "voicebridgeai_db" in settings.database_url
    assert settings.s3_bucket_name == "voicebridgeai-local-media"
    assert settings.ses_sender_email == "no-reply@voicebridgeai.local"
    assert "redis://" in settings.redis.url


def test_nested_domain_properties() -> None:
    settings = get_settings()

    # App
    assert settings.app.name == settings.app_name
    assert settings.app.env == settings.env
    assert "http://localhost:3000" in settings.app.cors_origins

    # Database
    assert settings.db.url == settings.database_url
    assert settings.db.pool_size == 10

    # Redis
    assert settings.redis.url == settings.redis_url

    # Cognito
    assert settings.cognito.user_pool_id == settings.cognito_user_pool_id
    assert settings.cognito.client_id == settings.cognito_client_id

    # S3
    assert settings.s3.bucket_name == settings.s3_bucket_name
    assert settings.s3.cdn_base_url == settings.cdn_base_url

    # Security
    assert settings.security.jwt_secret_key == settings.jwt_secret_key
    assert settings.security.jwt_algorithm == "HS256"

    # AI
    assert settings.ai.transcribe_language_code == "en-US"
    assert settings.ai.translate_default_target == "vi"
    assert settings.ai.polly_neural_engine == "neural"

    # Audio Ingest (FR-302)
    assert settings.audio_ingest.stream_maxlen == 100
    assert settings.audio_ingest.ack_interval_ms == 500
    assert settings.audio_ingest.silence_auto_pause_seconds == 900
    assert settings.audio_ingest.max_frame_bytes == 16384
    assert settings.audio_ingest.transcript_ttl_seconds == 43200

    # Billing (EPIC-07)
    assert str(settings.billing.base_credits_per_min) == "5.00"
    assert str(settings.billing.extra_lang_credits_per_min) == "2.00"
    assert str(settings.billing.stt_credits_per_min) == "5.50"
    assert str(settings.billing.mt_credits_per_1k_chars) == "3.50"
    assert str(settings.billing.tts_credits_per_1k_chars) == "4.00"
    assert str(settings.billing.listener_credits_per_100_min) == "0.50"
    assert settings.billing.tick_interval_seconds == 1.0
    assert settings.billing.flush_interval_seconds == 15.0

    # Transcript Export Worker (EP08-S2)
    assert settings.transcript_export.enabled is True
    assert settings.transcript_export.interval_seconds == 10
    assert settings.transcript_export.batch_size == 5
    assert settings.transcript_export.max_attempts == 5
    assert settings.transcript_export.stale_after_seconds == 300
    assert settings.transcript_export.retry_base_seconds == 30


def test_custom_environment_variable_override() -> None:
    with mock.patch.dict(
        os.environ,
        {
            "ENV": "staging",
            "APP_NAME": "custom-translation-api",
            "DATABASE_URL": "postgresql+asyncpg://user:pass@db:5432/testdb",
            "REDIS_URL": "redis://cache:6379/1",
            "COGNITO_USER_POOL_ID": "ap-southeast-1_LivePool123",
            "COGNITO_CLIENT_ID": "liveclientid123",
            "JWT_SECRET_KEY": "explicit-staging-jwt-secret-key-at-least-32-chars",
            "EMAIL_HASH_PEPPER": "explicit-staging-email-hash-pepper-32-chars-min!",
        },
    ):
        custom_settings = Settings()
        assert custom_settings.env == "staging"
        assert custom_settings.app.is_local is False
        assert custom_settings.app.use_secure_cookies is True
        assert custom_settings.app_name == "custom-translation-api"
        assert custom_settings.database_url == "postgresql+asyncpg://user:pass@db:5432/testdb"
        assert custom_settings.redis.url == "redis://cache:6379/1"


def test_non_local_settings_reject_insecure_defaults() -> None:
    valid_base = {
        "ENV": "production",
        "COGNITO_USER_POOL_ID": "ap-southeast-1_LivePool123",
        "COGNITO_CLIENT_ID": "liveclientid123",
        "JWT_SECRET_KEY": "explicit-prod-jwt-secret-key-at-least-32-chars!!",
        "EMAIL_HASH_PEPPER": "explicit-prod-email-hash-pepper-at-least-32-chars!!",
        "CORS_ORIGINS": '["https://app.example.com"]',
    }

    with mock.patch.dict(os.environ, {**valid_base, "JWT_SECRET_KEY": "short"}, clear=False):
        with pytest.raises(ValidationError, match="jwt_secret_key"):
            Settings()

    with mock.patch.dict(
        os.environ,
        {**valid_base, "COGNITO_USER_POOL_ID": "ap-southeast-1_local"},
        clear=False,
    ):
        with pytest.raises(ValidationError, match="cognito_user_pool_id"):
            Settings()

    with mock.patch.dict(
        os.environ,
        {**valid_base, "COGNITO_CLIENT_ID": "local_client_id"},
        clear=False,
    ):
        with pytest.raises(ValidationError, match="cognito_client_id"):
            Settings()

    with mock.patch.dict(
        os.environ,
        {**valid_base, "CORS_ORIGINS": '["*"]'},
        clear=False,
    ):
        with pytest.raises(ValidationError, match="cors_origins"):
            Settings()

    with mock.patch.dict(
        os.environ,
        {**valid_base, "COOKIE_SECURE": "false"},
        clear=False,
    ):
        with pytest.raises(ValidationError, match="cookie_secure"):
            Settings()

    without_pepper = {k: v for k, v in valid_base.items() if k != "EMAIL_HASH_PEPPER"}
    with mock.patch.dict(os.environ, without_pepper, clear=False):
        os.environ.pop("EMAIL_HASH_PEPPER", None)
        with pytest.raises(ValidationError, match="email_hash_pepper"):
            Settings()

    with mock.patch.dict(
        os.environ,
        {**valid_base, "EMAIL_HASH_PEPPER": ""},
        clear=False,
    ):
        with pytest.raises(ValidationError, match="email_hash_pepper"):
            Settings()

    with mock.patch.dict(
        os.environ,
        {**valid_base, "EMAIL_HASH_PEPPER": valid_base["JWT_SECRET_KEY"]},
        clear=False,
    ):
        with pytest.raises(ValidationError, match="email_hash_pepper"):
            Settings()

    with mock.patch.dict(
        os.environ,
        {**valid_base, "EMAIL_HASH_PEPPER": "too-short"},
        clear=False,
    ):
        with pytest.raises(ValidationError, match="email_hash_pepper"):
            Settings()

    prod_settings = Settings(
        env="production",
        cognito_user_pool_id=valid_base["COGNITO_USER_POOL_ID"],
        cognito_client_id=valid_base["COGNITO_CLIENT_ID"],
        jwt_secret_key=valid_base["JWT_SECRET_KEY"],
        email_hash_pepper=valid_base["EMAIL_HASH_PEPPER"],
        cors_origins=["https://app.example.com"],
    )
    assert (
        prod_settings.security.effective_email_hash_pepper
        == "explicit-prod-email-hash-pepper-at-least-32-chars!!"
    )


def test_ses_anti_abuse_and_credit_sweep_config_properties() -> None:
    settings = Settings(
        env="test",
        ses_sender_email="alerts@example.com",
        register_ip_max_attempts=3,
        register_ip_window_seconds=7200,
        credit_sweep_enabled=False,
        credit_sweep_interval_seconds=1800,
        credit_sweep_lock_ttl_seconds=1200,
    )
    assert settings.ses.sender_email == "alerts@example.com"
    assert settings.anti_abuse.register_ip_max_attempts == 3
    assert settings.anti_abuse.register_ip_window_seconds == 7200
    assert settings.credit_sweep.enabled is False
    assert settings.credit_sweep.interval_seconds == 1800
    assert settings.credit_sweep.lock_ttl_seconds == 1200


def test_azure_speech_settings_default_to_none() -> None:
    with mock.patch.dict(os.environ, {}, clear=False):
        for key in ("AZURE_SPEECH_KEY", "AZURE_SPEECH_REGION", "AZURE_SPEECH_ENDPOINT"):
            os.environ.pop(key, None)
        settings = Settings()
    assert settings.azure_speech_key is None
    assert settings.azure_speech_region is None
    assert settings.azure_speech_endpoint is None


def test_azure_speech_settings_read_from_env() -> None:
    with mock.patch.dict(
        os.environ,
        {
            "AZURE_SPEECH_KEY": "test-key-123",
            "AZURE_SPEECH_REGION": "southeastasia",
            "AZURE_SPEECH_ENDPOINT": "https://southeastasia.tts.speech.microsoft.com",
        },
        clear=False,
    ):
        settings = Settings()
    assert settings.azure_speech_key == "test-key-123"
    assert settings.azure_speech_region == "southeastasia"
    assert settings.azure_speech_endpoint == "https://southeastasia.tts.speech.microsoft.com"


def test_resolve_env_files_includes_env_dev_for_local_outside_pytest() -> None:
    with (
        mock.patch.dict(os.environ, {"ENV": "local"}, clear=False),
        mock.patch("app.core.config.sys.modules", {}),
    ):
        resolved = _resolve_env_files()
        assert resolved == (".env", ".env.dev", ".env.local")

    # Under pytest, .env.dev must not be auto-loaded to keep tests 100% offline.
    with mock.patch.dict(os.environ, {"ENV": "local"}, clear=False):
        resolved_pytest = _resolve_env_files()
        assert ".env.dev" not in resolved_pytest
        assert resolved_pytest == (".env", ".env.local")

    with (
        mock.patch.dict(os.environ, {"ENV": "production", "ENV_FILE": ".env.custom"}, clear=False),
        mock.patch("app.core.config.sys.modules", {}),
    ):
        resolved_prod = _resolve_env_files()
        assert ".env.dev" not in resolved_prod
        assert resolved_prod == (".env", ".env.production", ".env.local", ".env.custom")


def test_bedrock_settings_map_to_ai_config() -> None:
    with mock.patch.dict(
        os.environ,
        {
            "BEDROCK_MODEL_ID": "apac.amazon.nova-lite-v1:0",
            "BEDROCK_REGION": "us-east-1",
            "BEDROCK_MAX_OUTPUT_TOKENS": "4096",
        },
        clear=False,
    ):
        settings = Settings()

    assert settings.ai.bedrock_model_id == "apac.amazon.nova-lite-v1:0"
    assert settings.ai.bedrock_region == "us-east-1"
    assert settings.ai.bedrock_max_output_tokens == 4096


def test_audio_ingest_drain_timeout_settings_and_validation() -> None:
    from app.core.config import AudioIngestConfig

    default_settings = Settings()
    assert default_settings.audio_ingest.drain_utterance_timeout_seconds == 8.0
    assert default_settings.audio_ingest.handover_close_grace_seconds == 5.0

    with mock.patch.dict(
        os.environ,
        {
            "AUDIO_INGEST_DRAIN_UTTERANCE_TIMEOUT_SECONDS": "12.5",
            "AUDIO_INGEST_HANDOVER_CLOSE_GRACE_SECONDS": "7.5",
        },
        clear=False,
    ):
        custom = Settings()
    assert custom.audio_ingest.drain_utterance_timeout_seconds == 12.5
    assert custom.audio_ingest.handover_close_grace_seconds == 7.5

    with pytest.raises(ValidationError):
        AudioIngestConfig(drain_utterance_timeout_seconds=0.01)
    with pytest.raises(ValidationError):
        AudioIngestConfig(handover_close_grace_seconds=0.01)


def test_metrics_settings_defaults_and_overrides() -> None:
    local_settings = Settings()
    assert local_settings.metrics.enabled is False
    assert local_settings.metrics.namespace == "VoiceBridgeAI"
    assert local_settings.metrics.gauge_interval_seconds == 60

    with mock.patch.dict(
        os.environ,
        {
            "ENV": "dev",
            "COGNITO_USER_POOL_ID": "ap-southeast-1_LivePool123",
            "COGNITO_CLIENT_ID": "liveclientid123",
            "JWT_SECRET_KEY": "explicit-dev-jwt-secret-key-at-least-32-chars!!",
            "EMAIL_HASH_PEPPER": "explicit-dev-email-hash-pepper-32-chars-minimum!",
            "CORS_ORIGINS": '["https://dev.example.com"]',
        },
        clear=False,
    ):
        dev_settings = Settings()
    assert dev_settings.metrics.enabled is True

    with mock.patch.dict(
        os.environ,
        {
            "METRICS_ENABLED": "true",
            "METRICS_NAMESPACE": "CustomNS",
            "METRICS_GAUGE_INTERVAL_SECONDS": "30",
        },
        clear=False,
    ):
        custom = Settings()
    assert custom.metrics.enabled is True
    assert custom.metrics.namespace == "CustomNS"
    assert custom.metrics.gauge_interval_seconds == 30


def test_vietqr_config_is_configured_property() -> None:
    from app.core.config import VietQRConfig

    complete = {
        "bank_bin": "970423",
        "bank_name": "TPBank",
        "account_number": "0000000001",
        "account_name": "VOICEBRIDGE AI",
        "webhook_api_key": "sepay-key",
    }
    assert VietQRConfig(**complete).is_configured is True
    hmac_only = {**complete, "webhook_api_key": None, "webhook_secret": "s"}
    assert VietQRConfig(**hmac_only).is_configured is True
    # Every bank field is required: no default BIN may pair with a real account number.
    for field in ("bank_bin", "bank_name", "account_number", "account_name"):
        assert VietQRConfig(**{**complete, field: " "}).is_configured is False
    # Without any webhook credential no payment could ever be credited automatically.
    assert VietQRConfig(**{**complete, "webhook_api_key": None}).is_configured is False
    assert VietQRConfig().bank_bin == ""
