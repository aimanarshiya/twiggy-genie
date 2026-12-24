from __future__ import annotations

import json
import time
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from jwt.algorithms import ECAlgorithm, RSAAlgorithm
from pydantic import ValidationError

from app.core.config import Settings
from app.core.errors import AuthenticationError
from app.core.security import create_access_token, decode_access_token
from app.core.supabase_auth import (
    JWKS_CACHE_TTL_SECONDS,
    SUPABASE_CUSTOMER_ALGORITHMS,
    SupabaseCustomerTokenVerifier,
    SupabaseTokenVerificationError,
    get_supabase_customer_token_verifier,
)

SUPABASE_URL = "https://twiggy-test.supabase.co"


@pytest.fixture
def settings() -> Settings:
    return Settings(
        _env_file=None,
        environment="test",
        jwt_secret="test-evaluation-jwt-secret-long-enough",
        supabase_customer_auth_enabled=True,
        supabase_url=SUPABASE_URL,
    )


def _key_pair(algorithm: str, kid: str = "customer-key-1"):
    if algorithm == "RS256":
        private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        jwk = json.loads(RSAAlgorithm.to_jwk(private_key.public_key()))
    elif algorithm == "ES256":
        private_key = ec.generate_private_key(ec.SECP256R1())
        jwk = json.loads(ECAlgorithm.to_jwk(private_key.public_key()))
    else:
        raise AssertionError(f"Unsupported test algorithm: {algorithm}")

    jwk.update({"kid": kid, "use": "sig", "alg": algorithm})
    return private_key, jwk


def _claims(settings: Settings, **overrides) -> dict:
    now = int(datetime.now(timezone.utc).timestamp())
    claims = {
        "iss": settings.supabase_auth_issuer,
        "aud": "authenticated",
        "sub": str(uuid4()),
        "role": "authenticated",
        "is_anonymous": False,
        "iat": now - 1,
        "nbf": now - 1,
        "exp": now + 600,
    }
    claims.update(overrides)
    return claims


def _token(private_key, claims: dict, algorithm: str = "RS256", kid: str | None = "customer-key-1") -> str:
    headers = {"kid": kid} if kid is not None else {}
    return jwt.encode(claims, private_key, algorithm=algorithm, headers=headers)


def _verifier_with_jwks(monkeypatch, settings: Settings, responses: list[dict]):
    verifier = SupabaseCustomerTokenVerifier(settings)
    fetch_count = 0

    def fetch_data():
        nonlocal fetch_count
        fetch_count += 1
        verifier._jwks_client._last_successful_fetch = time.monotonic()
        if not responses:
            raise jwt.PyJWKClientConnectionError("mock JWKS exhausted")
        return responses.pop(0)

    monkeypatch.setattr(verifier._jwks_client, "fetch_data", fetch_data)
    return verifier, lambda: fetch_count


@pytest.mark.parametrize("algorithm", SUPABASE_CUSTOMER_ALGORITHMS)
def test_verify_valid_asymmetric_customer_token(settings, monkeypatch, algorithm):
    private_key, jwk = _key_pair(algorithm)
    verifier, fetch_count = _verifier_with_jwks(monkeypatch, settings, [{"keys": [jwk]}])
    claims = _claims(settings, email="customer@example.test")

    token = _token(private_key, claims, algorithm)
    identity = verifier.verify(token)
    verifier.verify(token)

    assert identity.subject == UUID(claims["sub"])
    assert identity.email == "customer@example.test"
    assert identity.issuer == settings.supabase_auth_issuer
    assert identity.audience == "authenticated"
    assert identity.role == "authenticated"
    assert identity.expires_at == datetime.fromtimestamp(claims["exp"], timezone.utc)
    assert fetch_count() == 1
    assert verifier._jwks_client.uri == f"{SUPABASE_URL}/auth/v1/.well-known/jwks.json"
    assert verifier._jwks_client.jwk_set_cache.lifespan == JWKS_CACHE_TTL_SECONDS
    assert verifier._jwks_client.cooldown_duration > 0


def test_reject_invalid_signature(settings, monkeypatch):
    trusted_private, jwk = _key_pair("RS256")
    attacker_private, _ = _key_pair("RS256")
    verifier, _ = _verifier_with_jwks(monkeypatch, settings, [{"keys": [jwk]}])

    with pytest.raises(SupabaseTokenVerificationError):
        verifier.verify(_token(attacker_private, _claims(settings)))


@pytest.mark.parametrize(
    "claims,expected_error",
    [
        ({"iss": "https://attacker.example/auth/v1"}, "claims or signature"),
        ({"aud": "other-api"}, "claims or signature"),
        ({"role": "anon"}, "role"),
        ({"sub": "not-a-uuid"}, "subject"),
        ({"exp": int((datetime.now(timezone.utc) - timedelta(minutes=2)).timestamp())}, "claims or signature"),
        ({"iat": int((datetime.now(timezone.utc) + timedelta(minutes=2)).timestamp())}, "claims or signature"),
        ({"nbf": int((datetime.now(timezone.utc) + timedelta(minutes=2)).timestamp())}, "claims or signature"),
        ({"iat": True}, "time claims|claims or signature"),
        ({"nbf": "not-a-timestamp"}, "time claims|claims or signature"),
        ({"is_anonymous": True}, "Anonymous"),
    ],
)
def test_reject_invalid_customer_claims(settings, monkeypatch, claims, expected_error):
    private_key, jwk = _key_pair("RS256")
    verifier, _ = _verifier_with_jwks(monkeypatch, settings, [{"keys": [jwk]}])

    with pytest.raises(SupabaseTokenVerificationError, match=expected_error):
        verifier.verify(_token(private_key, _claims(settings, **claims)))


def test_reject_missing_subject(settings, monkeypatch):
    private_key, jwk = _key_pair("RS256")
    verifier, _ = _verifier_with_jwks(monkeypatch, settings, [{"keys": [jwk]}])
    claims = _claims(settings)
    del claims["sub"]

    with pytest.raises(SupabaseTokenVerificationError, match="claims or signature"):
        verifier.verify(_token(private_key, claims))


@pytest.mark.parametrize(
    "token",
    [
        "not-a-jwt",
        jwt.encode(
            {
                "iss": "https://twiggy-test.supabase.co/auth/v1",
                "aud": "authenticated",
                "sub": str(uuid4()),
            },
            "test-secret-that-is-at-least-32-bytes",
            algorithm="HS256",
        ),
        jwt.encode(
            {
                "iss": "https://twiggy-test.supabase.co/auth/v1",
                "aud": "authenticated",
                "sub": str(uuid4()),
            },
            "",
            algorithm="none",
        ),
    ],
)
def test_reject_malformed_or_unsupported_algorithm_without_jwks_fetch(settings, monkeypatch, token):
    verifier, fetch_count = _verifier_with_jwks(monkeypatch, settings, [])

    with pytest.raises(SupabaseTokenVerificationError):
        verifier.verify(token)

    assert fetch_count() == 0


def test_reject_missing_kid_without_jwks_fetch(settings, monkeypatch):
    private_key, jwk = _key_pair("RS256")
    verifier, fetch_count = _verifier_with_jwks(monkeypatch, settings, [{"keys": [jwk]}])

    with pytest.raises(SupabaseTokenVerificationError, match="key ID"):
        verifier.verify(_token(private_key, _claims(settings), kid=None))

    assert fetch_count() == 0


def test_reject_unknown_kid(settings, monkeypatch):
    private_key, _ = _key_pair("RS256", kid="unknown-key")
    _, trusted_jwk = _key_pair("RS256", kid="trusted-key")
    verifier, fetch_count = _verifier_with_jwks(monkeypatch, settings, [{"keys": [trusted_jwk]}])
    token = _token(private_key, _claims(settings), kid="unknown-key")

    with pytest.raises(SupabaseTokenVerificationError, match="trusted signing key"):
        verifier.verify(token)
    with pytest.raises(SupabaseTokenVerificationError, match="trusted signing key"):
        verifier.verify(token)

    assert verifier._jwks_client.cooldown_duration > 0
    assert fetch_count() == 1


def test_refreshes_jwks_for_signing_key_rotation(settings, monkeypatch):
    old_private, old_jwk = _key_pair("RS256", kid="old-key")
    new_private, new_jwk = _key_pair("RS256", kid="new-key")
    verifier, fetch_count = _verifier_with_jwks(
        monkeypatch,
        settings,
        [{"keys": [old_jwk]}, {"keys": [old_jwk, new_jwk]}],
    )
    verifier._jwks_client.cooldown_duration = 0

    identity = verifier.verify(_token(new_private, _claims(settings), kid="new-key"))

    assert identity.role == "authenticated"
    assert fetch_count() == 2


def test_removed_signing_key_is_rejected_after_jwks_refresh(settings, monkeypatch):
    old_private, old_jwk = _key_pair("RS256", kid="revoked-key")
    _, current_jwk = _key_pair("RS256", kid="current-key")
    verifier, fetch_count = _verifier_with_jwks(
        monkeypatch,
        settings,
        [{"keys": [old_jwk]}, {"keys": [current_jwk]}, {"keys": [current_jwk]}],
    )
    verifier._jwks_client.cooldown_duration = 0
    verifier.verify(_token(old_private, _claims(settings), kid="revoked-key"))
    verifier._jwks_client.jwk_set_cache.lifespan = 0

    with pytest.raises(SupabaseTokenVerificationError, match="trusted signing key"):
        verifier.verify(_token(old_private, _claims(settings), kid="revoked-key"))

    assert fetch_count() >= 2


def test_jwks_network_failure_fails_closed(settings, monkeypatch):
    private_key, _ = _key_pair("RS256")
    verifier, _ = _verifier_with_jwks(monkeypatch, settings, [])

    with pytest.raises(SupabaseTokenVerificationError, match="trusted signing key"):
        verifier.verify(_token(private_key, _claims(settings)))


@pytest.mark.parametrize("jwks", [[], {}, {"keys": []}, {"keys": ["malformed"]}])
def test_malformed_jwks_fails_closed(settings, monkeypatch, jwks):
    private_key, _ = _key_pair("RS256")
    verifier, _ = _verifier_with_jwks(monkeypatch, settings, [jwks])

    with pytest.raises(SupabaseTokenVerificationError, match="trusted signing key"):
        verifier.verify(_token(private_key, _claims(settings)))


def test_eval_token_is_rejected_by_customer_verifier(settings, monkeypatch):
    evaluation_token, _ = create_access_token(str(uuid4()), settings=settings)
    verifier, fetch_count = _verifier_with_jwks(monkeypatch, settings, [])

    with pytest.raises(SupabaseTokenVerificationError, match="Unsupported"):
        verifier.verify(evaluation_token)

    assert fetch_count() == 0


def test_customer_token_is_rejected_by_evaluation_verifier(settings, monkeypatch):
    private_key, jwk = _key_pair("RS256")
    verifier, _ = _verifier_with_jwks(monkeypatch, settings, [{"keys": [jwk]}])
    customer_token = _token(private_key, _claims(settings))
    verifier.verify(customer_token)

    with pytest.raises(AuthenticationError):
        decode_access_token(customer_token, settings=settings)


def test_customer_auth_configuration_is_disabled_by_default():
    settings = Settings(_env_file=None, environment="development")

    assert settings.supabase_customer_auth_enabled is False


def test_customer_auth_configuration_requires_project_url():
    with pytest.raises(ValidationError, match="SUPABASE_URL"):
        Settings(
            _env_file=None,
            environment="development",
            supabase_customer_auth_enabled=True,
        )


def test_customer_auth_configuration_rejects_malformed_project_url():
    with pytest.raises(ValidationError, match="SUPABASE_URL"):
        Settings(
            _env_file=None,
            environment="development",
            supabase_customer_auth_enabled=True,
            supabase_url="https://example.test/attacker-path",
        )


def test_deployed_customer_auth_requires_https_project_url():
    with pytest.raises(ValidationError, match="HTTPS"):
        Settings(
            _env_file=None,
            environment="production",
            database_url="postgresql+psycopg://app:password@db.example.com:5432/twiggy",
            jwt_secret="p" * 48,
            eval_token_enabled=False,
            mcp_enabled=False,
            supabase_customer_auth_enabled=True,
            supabase_url="http://project.example.com",
        )


def test_supabase_urls_are_derived_from_configured_project(settings):
    assert settings.supabase_auth_issuer == f"{SUPABASE_URL}/auth/v1"
    assert settings.supabase_jwks_url == f"{SUPABASE_URL}/auth/v1/.well-known/jwks.json"


def test_application_reuses_configured_jwks_verifier(settings):
    first = get_supabase_customer_token_verifier(settings)
    second = get_supabase_customer_token_verifier(settings)

    assert first is second
