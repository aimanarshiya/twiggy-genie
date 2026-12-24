from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from functools import lru_cache
from math import isfinite
from typing import Literal
from uuid import UUID

import jwt

from app.core.config import Settings, get_settings

SUPABASE_CUSTOMER_ALGORITHMS = ("ES256", "RS256")
JWKS_CACHE_TTL_SECONDS = 300
JWKS_FETCH_TIMEOUT_SECONDS = 5
UNKNOWN_KID_REFRESH_COOLDOWN_SECONDS = 30
MAX_ACCESS_TOKEN_LENGTH = 16_384
JWT_LEEWAY_SECONDS = 30
_VERIFIED_IDENTITY_MARKER = object()


class SupabaseTokenVerificationError(ValueError):
    """A Supabase customer token could not be safely verified."""


@dataclass(frozen=True, init=False)
class SupabaseCustomerIdentity:
    """Minimal identity claims accepted from a verified Supabase access token."""

    subject: UUID
    email: str | None
    issuer: str
    audience: str
    role: Literal["authenticated"]
    expires_at: datetime
    _verification_marker: object = field(repr=False, compare=False)

    def _was_verified(self) -> bool:
        return getattr(self, "_verification_marker", None) is _VERIFIED_IDENTITY_MARKER


class SupabaseCustomerTokenVerifier:
    """Verify Supabase customer JWTs using only the configured project's JWKS."""

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()
        if not self._settings.supabase_customer_auth_enabled:
            raise RuntimeError("Supabase customer authentication is disabled.")

        try:
            jwks_url = self._settings.supabase_jwks_url
            self._issuer = self._settings.supabase_auth_issuer
        except ValueError as exc:
            raise RuntimeError("Supabase customer authentication configuration is invalid.") from exc

        self._audience = self._settings.supabase_auth_audience
        self._jwks_client = jwt.PyJWKClient(
            jwks_url,
            cache_jwk_set=True,
            lifespan=JWKS_CACHE_TTL_SECONDS,
            timeout=JWKS_FETCH_TIMEOUT_SECONDS,
            cooldown_duration=UNKNOWN_KID_REFRESH_COOLDOWN_SECONDS,
        )

    def verify(self, token: str) -> SupabaseCustomerIdentity:
        """Verify signature and customer claims, raising a safe error on rejection."""
        if not isinstance(token, str) or not token or len(token) > MAX_ACCESS_TOKEN_LENGTH:
            raise SupabaseTokenVerificationError("Invalid bearer token.")

        try:
            header = jwt.get_unverified_header(token)
        except jwt.PyJWTError:
            raise SupabaseTokenVerificationError("Malformed bearer token.") from None

        algorithm = header.get("alg")
        if algorithm not in SUPABASE_CUSTOMER_ALGORITHMS:
            raise SupabaseTokenVerificationError("Unsupported bearer token algorithm.")

        key_id = header.get("kid")
        if not isinstance(key_id, str) or not key_id.strip():
            raise SupabaseTokenVerificationError("Bearer token is missing a valid key ID.")

        try:
            signing_key = self._jwks_client.get_signing_key(key_id)
        except (jwt.PyJWKClientError, jwt.PyJWKSetError, OSError, TypeError, ValueError):
            raise SupabaseTokenVerificationError("No trusted signing key is available for this token.") from None

        if signing_key.algorithm_name != algorithm:
            raise SupabaseTokenVerificationError("Bearer token algorithm does not match its signing key.")

        try:
            claims = jwt.decode(
                token,
                signing_key.key,
                algorithms=list(SUPABASE_CUSTOMER_ALGORITHMS),
                issuer=self._issuer,
                audience=self._audience,
                leeway=JWT_LEEWAY_SECONDS,
                options={
                    "require": [
                        "exp",
                        "iat",
                        "sub",
                        "iss",
                        "aud",
                        "role",
                        "is_anonymous",
                    ],
                    "verify_iat": True,
                },
            )
        except (jwt.PyJWTError, OverflowError, TypeError, ValueError):
            raise SupabaseTokenVerificationError("Bearer token claims or signature are invalid.") from None

        for claim_name in ("iat", "exp", "nbf"):
            claim_value = claims.get(claim_name)
            if claim_name in claims and (
                isinstance(claim_value, bool)
                or not isinstance(claim_value, (int, float))
                or (isinstance(claim_value, float) and not isfinite(claim_value))
            ):
                raise SupabaseTokenVerificationError("Bearer token time claims are invalid.")

        if claims.get("aud") != self._audience:
            raise SupabaseTokenVerificationError("Bearer token audience is invalid.")
        if claims.get("role") != "authenticated":
            raise SupabaseTokenVerificationError("Bearer token role is invalid.")
        if claims.get("is_anonymous") is not False:
            raise SupabaseTokenVerificationError("Anonymous identities are not supported.")

        raw_subject = claims.get("sub")
        if not isinstance(raw_subject, str):
            raise SupabaseTokenVerificationError("Bearer token subject is invalid.")
        try:
            subject = UUID(raw_subject)
        except ValueError:
            raise SupabaseTokenVerificationError("Bearer token subject is invalid.") from None

        email = claims.get("email")
        if email is not None and not isinstance(email, str):
            raise SupabaseTokenVerificationError("Bearer token email claim is invalid.")

        expiration = claims.get("exp")
        if isinstance(expiration, bool) or not isinstance(expiration, (int, float)):
            raise SupabaseTokenVerificationError("Bearer token expiry is invalid.")
        try:
            expires_at = datetime.fromtimestamp(expiration, tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            raise SupabaseTokenVerificationError("Bearer token expiry is invalid.") from None

        identity = object.__new__(SupabaseCustomerIdentity)
        object.__setattr__(identity, "subject", subject)
        object.__setattr__(identity, "email", email or None)
        object.__setattr__(identity, "issuer", self._issuer)
        object.__setattr__(identity, "audience", self._audience)
        object.__setattr__(identity, "role", "authenticated")
        object.__setattr__(identity, "expires_at", expires_at)
        object.__setattr__(identity, "_verification_marker", _VERIFIED_IDENTITY_MARKER)
        return identity


@lru_cache(maxsize=8)
def _cached_supabase_customer_verifier(
    project_url: str,
    audience: Literal["authenticated"],
) -> SupabaseCustomerTokenVerifier:
    settings = Settings(
        _env_file=None,
        environment="development",
        supabase_customer_auth_enabled=True,
        supabase_url=project_url,
        supabase_auth_audience=audience,
    )
    return SupabaseCustomerTokenVerifier(settings)


def get_supabase_customer_token_verifier(
    settings: Settings | None = None,
) -> SupabaseCustomerTokenVerifier:
    """Return a cached verifier for the configured project's bounded JWKS cache."""
    config = settings or get_settings()
    if not config.supabase_customer_auth_enabled or not config.supabase_url:
        raise RuntimeError("Supabase customer authentication is disabled or misconfigured.")
    return _cached_supabase_customer_verifier(config.supabase_url, config.supabase_auth_audience)
