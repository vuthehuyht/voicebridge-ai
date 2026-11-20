"""Unit tests for Application Configuration Module (app.core.config)."""

import os
from unittest import mock

import pytest
from pydantic import ValidationError

from app.core.config import Settings, get_settings


def test_default_settings_instantiation() -> None:
    settings = get_settings()
    assert settings.app_name == "ws-translation-backend"
    assert settings.env == "local"
    assert settings.app.is_local is True
    assert "localhost" in settings.database_url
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

    with mock.patch.dict(
        os.environ,
        {**valid_base, "EMAIL_HASH_PEPPER": "too-short"},
        clear=False,
    ):
        with pytest.raises(ValidationError, match="email_hash_pepper"):
            Settings()

    with mock.patch.dict(
        os.environ,
        {
            **valid_base,
            "EMAIL_HASH_PEPPER": "explicit-prod-email-hash-pepper-at-least-32-chars!!",
        },
        clear=False,
    ):
        prod_settings = Settings()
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
