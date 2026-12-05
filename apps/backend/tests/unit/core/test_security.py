"""Unit tests for Security Module: Password Hashing & JWT Token Operations (app.core.security)."""

from datetime import timedelta

import pytest

from app.core.security import (
    create_access_token,
    create_ephemeral_listener_token,
    decode_access_token,
    decode_ephemeral_listener_token,
    extract_bearer_token,
    hash_password,
    verify_password,
)


def test_password_hashing_and_verification() -> None:
    raw_password = "SuperSecretPassword123!@"
    hashed = hash_password(raw_password)

    # Hash should be a valid bcrypt string ($2b$...)
    assert hashed.startswith("$2b$")
    assert hashed != raw_password

    # Verification
    assert verify_password(raw_password, hashed) is True
    assert verify_password("WrongPassword!", hashed) is False
    assert verify_password("", hashed) is False


def test_jwt_access_token_creation_and_decoding() -> None:
    subject = "user-sub-uuid-42"
    claims = {"role": "HOST", "email": "test@example.com"}

    token = create_access_token(subject=subject, claims=claims, expires_delta=timedelta(minutes=15))
    assert isinstance(token, str)
    assert len(token) > 20

    decoded = decode_access_token(token)
    assert decoded["sub"] == subject
    assert decoded["role"] == "HOST"
    assert decoded["email"] == "test@example.com"
    assert "exp" in decoded
    assert "iat" in decoded


def test_expired_jwt_token_raises_error() -> None:
    subject = "expired-user"
    token = create_access_token(subject=subject, expires_delta=timedelta(seconds=-10))

    with pytest.raises(ValueError, match="Token has expired"):
        decode_access_token(token)


def test_invalid_jwt_token_signature_raises_error() -> None:
    with pytest.raises(ValueError, match="Invalid token"):
        decode_access_token("this.is.a.completely.invalid.token")


def test_ephemeral_listener_token_roundtrip_and_isolation() -> None:
    token = create_ephemeral_listener_token(
        listener_id="lst_abc123",
        room_id="rm_room01",
        display_name="Minh",
        preferred_lang="ja-JP",
    )
    decoded = decode_ephemeral_listener_token(token)
    assert decoded["sub"] == "lst_abc123"
    assert decoded["role"] == "LISTENER"
    assert decoded["room_id"] == "rm_room01"
    assert decoded["permissions"] == ["SUBSCRIBE"]
    assert decoded["allowed_channels"] == ["rooms/rm_room01/lang/*"]

    # Standard host access tokens must be rejected by decode_ephemeral_listener_token
    host_token = create_access_token(subject="host-1", claims={"role": "HOST"})
    with pytest.raises(ValueError, match="ephemeral listener token"):
        decode_ephemeral_listener_token(host_token)


def test_extract_bearer_token_is_case_insensitive_and_rejects_empty() -> None:
    assert extract_bearer_token("Bearer abc.def") == "abc.def"
    assert extract_bearer_token("bearer abc.def") == "abc.def"
    assert extract_bearer_token("BEARER   abc.def  ") == "abc.def"
    assert extract_bearer_token("BeArEr tok") == "tok"
    assert extract_bearer_token("Bearer a b") is None
    assert extract_bearer_token("Bearer   ") is None
    assert extract_bearer_token("Basic abc") is None
    assert extract_bearer_token(None) is None


def test_decode_access_token_requires_iat_and_applies_leeway() -> None:
    import time

    import jwt

    from app.core.config import get_settings

    settings = get_settings().security
    now = int(time.time())

    # 1. Missing iat must be rejected
    no_iat = jwt.encode(
        {"sub": "u-no-iat", "exp": now + 300},
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )
    with pytest.raises(ValueError, match="Invalid token signature or claims"):
        decode_access_token(no_iat)

    # 2. Future iat within 30s leeway is accepted
    near_future_iat = jwt.encode(
        {"sub": "u-leeway-ok", "iat": now + 20, "exp": now + 300},
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )
    decoded = decode_access_token(near_future_iat)
    assert decoded["sub"] == "u-leeway-ok"

    # 3. Future iat beyond 30s leeway is rejected
    far_future_iat = jwt.encode(
        {"sub": "u-leeway-bad", "iat": now + 60, "exp": now + 300},
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )
    with pytest.raises(ValueError, match="Invalid token signature or claims"):
        decode_access_token(far_future_iat)
