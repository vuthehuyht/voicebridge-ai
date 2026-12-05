"""Security Module: Cryptographic Password Hashing & JWT Token Management.

Provides secure password hashing via bcrypt and RFC 7519 JWT generation
and verification for Host authentication and ephemeral room access.
"""

import time
from datetime import UTC, datetime, timedelta
from typing import Any

import bcrypt
import jwt

from app.core.config import get_settings


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password using bcrypt with salt generation."""
    password_bytes = plain_password.encode("utf-8")
    salt = bcrypt.gensalt(rounds=12)
    return bcrypt.hashpw(password_bytes, salt).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plaintext password against a stored bcrypt hash."""
    try:
        return bcrypt.checkpw(
            plain_password.encode("utf-8"),
            hashed_password.encode("utf-8"),
        )
    except (ValueError, TypeError):
        return False


def create_access_token(
    subject: str,
    claims: dict[str, Any] | None = None,
    expires_delta: timedelta | None = None,
) -> str:
    """Generate a signed JWT access token with expiry and custom payload claims."""
    settings = get_settings()
    now = datetime.now(UTC)
    if expires_delta:
        expire = now + expires_delta
    else:
        expire = now + timedelta(minutes=settings.security.access_token_expire_minutes)

    payload: dict[str, Any] = {
        "sub": subject,
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
    }
    if claims:
        payload.update(claims)

    return jwt.encode(
        payload,
        settings.security.jwt_secret_key,
        algorithm=settings.security.jwt_algorithm,
    )


# Tolerate minor clock skew between Cognito/local issuers and the backend on `exp`/`iat`.
JWT_CLOCK_SKEW_LEEWAY_SECONDS = 30


def decode_access_token(token: str, *, verify_exp: bool = True) -> dict[str, Any]:
    """Decode and validate a JWT access token signature and, by default, its expiration.

    `verify_exp=False` is only for logout, which must still be able to revoke the refresh token
    of a user whose access token has already expired. The signature is always verified.
    """
    settings = get_settings()
    try:
        payload = jwt.decode(
            token,
            settings.security.jwt_secret_key,
            algorithms=[settings.security.jwt_algorithm],
            leeway=JWT_CLOCK_SKEW_LEEWAY_SECONDS,
            options={"verify_exp": verify_exp, "require": ["exp", "sub", "iat"]},
        )
        # Keep strict exp enforcement on locally minted tokens while tolerating iat clock skew.
        if verify_exp and float(payload["exp"]) < time.time():
            raise ValueError("Token has expired")
        return dict(payload)
    except jwt.ExpiredSignatureError as e:
        raise ValueError("Token has expired") from e
    except jwt.InvalidTokenError as e:
        raise ValueError("Invalid token signature or claims") from e


EPHEMERAL_LISTENER_TOKEN_TYPE = "EPHEMERAL_LISTENER"  # noqa: S105
EPHEMERAL_LISTENER_EXPIRE_HOURS = 4


def create_ephemeral_listener_token(
    *,
    listener_id: str,
    room_id: str,
    display_name: str,
    preferred_lang: str,
    expires_delta: timedelta | None = None,
) -> str:
    """Mint a 4-hour subscribe-only ephemeral JWT for a guest listener (FR-106)."""
    return create_access_token(
        subject=listener_id,
        claims={
            "token_type": EPHEMERAL_LISTENER_TOKEN_TYPE,
            "role": "LISTENER",
            "room_id": room_id,
            "display_name": display_name,
            "preferred_lang": preferred_lang,
            "permissions": ["SUBSCRIBE"],
            "allowed_channels": [f"rooms/{room_id}/lang/*"],
        },
        expires_delta=expires_delta or timedelta(hours=EPHEMERAL_LISTENER_EXPIRE_HOURS),
    )


def decode_ephemeral_listener_token(token: str) -> dict[str, Any]:
    """Decode and strictly validate an ephemeral guest listener JWT."""
    payload = decode_access_token(token, verify_exp=True)
    if payload.get("token_type") != EPHEMERAL_LISTENER_TOKEN_TYPE:
        raise ValueError("Token is not an ephemeral listener token")
    if payload.get("role") != "LISTENER":
        raise ValueError("Token role must be LISTENER")
    if not payload.get("room_id") or not payload.get("sub"):
        raise ValueError("Ephemeral token missing required room or subject claims")
    return payload


def extract_bearer_token(authorization: str | None) -> str | None:
    """Extract Bearer token from an Authorization header (case-insensitive scheme per RFC 9110)."""
    if not authorization:
        return None
    parts = authorization.strip().split(None, 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    token = parts[1].strip()
    if not token or any(ch.isspace() for ch in token):
        return None
    return token
