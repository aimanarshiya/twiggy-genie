from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from pwdlib import PasswordHash

from app.core.config import Settings, get_settings
from app.core.errors import AuthenticationError, ConfigurationError

_password_hasher = PasswordHash.recommended()


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password using Argon2 via pwdlib."""
    return _password_hasher.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plaintext password against an Argon2 hash."""
    return _password_hasher.verify(plain_password, password_hash)


def create_access_token(
    subject: str,
    *,
    profile: dict[str, Any] | None = None,
    expires_delta: timedelta | None = None,
    settings: Settings | None = None,
) -> tuple[str, datetime]:
    """Create a signed JWT containing standard claims and structured preference data."""
    cfg = settings or get_settings()
    try:
        secret = cfg.require_jwt_secret()
    except RuntimeError as exc:
        raise ConfigurationError(str(exc)) from exc

    now = datetime.now(timezone.utc)
    expires_at = now + (expires_delta or timedelta(minutes=cfg.jwt_expiry_minutes))

    payload: dict[str, Any] = {
        "sub": subject,
        "iss": cfg.jwt_issuer,
        "aud": cfg.jwt_audience,
        "iat": int(now.timestamp()),
        "nbf": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    if profile is not None:
        payload["profile"] = profile

    token = jwt.encode(payload, secret, algorithm=cfg.jwt_algorithm)
    return token, expires_at


def decode_access_token(
    token: str,
    *,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Validate and decode a bearer JWT with strict algorithm, issuer, audience, and expiry checks."""
    cfg = settings or get_settings()
    try:
        secret = cfg.require_jwt_secret()
    except RuntimeError as exc:
        raise ConfigurationError(str(exc)) from exc

    if not token or not isinstance(token, str):
        raise AuthenticationError("Missing bearer token.", code="TOKEN_MISSING")

    try:
        payload = jwt.decode(
            token,
            secret,
            algorithms=[cfg.jwt_algorithm],
            issuer=cfg.jwt_issuer,
            audience=cfg.jwt_audience,
            options={"require": ["exp", "iat", "sub", "iss", "aud"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise AuthenticationError("Bearer token has expired.", code="TOKEN_EXPIRED") from exc
    except jwt.InvalidIssuerError as exc:
        raise AuthenticationError("Invalid token issuer.", code="TOKEN_INVALID_ISSUER") from exc
    except jwt.InvalidAudienceError as exc:
        raise AuthenticationError("Invalid token audience.", code="TOKEN_INVALID_AUDIENCE") from exc
    except jwt.PyJWTError as exc:
        raise AuthenticationError("Invalid bearer token.", code="TOKEN_INVALID") from exc

    subject = payload.get("sub")
    if not isinstance(subject, str) or not subject.strip():
        raise AuthenticationError("Token subject claim is invalid.", code="TOKEN_INVALID_SUBJECT")

    return payload
