from __future__ import annotations

import json
from datetime import datetime, timezone
from uuid import UUID, uuid4

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from jwt.algorithms import ECAlgorithm, RSAAlgorithm
from sqlalchemy import select

from app.core.config import Settings
from app.core.supabase_auth import SUPABASE_CUSTOMER_ALGORITHMS, SupabaseCustomerTokenVerifier
from app.models.user import User

_TEST_PRIVATE_KEY = ec.generate_private_key(ec.SECP256R1())
_TEST_JWK = json.loads(ECAlgorithm.to_jwk(_TEST_PRIVATE_KEY.public_key()))
_TEST_JWK.update({"kid": "profile-update-key", "use": "sig", "alg": "ES256"})


def _make_customer_auth(
    monkeypatch,
    *,
    subject: UUID | None = None,
    email: str | None = "customer@example.test",
    exp_offset_seconds: int = 300,
    signing_key=None,
) -> tuple[str, UUID, Settings, SupabaseCustomerTokenVerifier]:
    settings = Settings(
        _env_file=None,
        environment="test",
        jwt_secret="profile-update-test-secret-at-least-32-bytes",
        supabase_customer_auth_enabled=True,
        supabase_url="https://twiggy-test.supabase.co",
    )
    verifier = SupabaseCustomerTokenVerifier(settings)
    verifier._jwks_client.fetch_data = lambda: {"keys": [_TEST_JWK]}

    sub = subject or uuid4()
    now = int(datetime.now(timezone.utc).timestamp())
    claims: dict = {
        "iss": settings.supabase_auth_issuer,
        "aud": "authenticated",
        "sub": str(sub),
        "role": "authenticated",
        "is_anonymous": False,
        "iat": now - 1,
        "nbf": now - 1,
        "exp": now + exp_offset_seconds,
    }
    if email is not None:
        claims["email"] = email

    token = jwt.encode(
        claims,
        signing_key or _TEST_PRIVATE_KEY,
        algorithm="ES256",
        headers={"kid": "profile-update-key"},
    )
    monkeypatch.setattr("app.api.auth.get_settings", lambda: settings)
    monkeypatch.setattr(
        "app.services.auth_service.get_supabase_customer_token_verifier",
        lambda _settings: verifier,
    )
    return token, sub, settings, verifier


def _mint_token_for_existing_setup(
    subject: UUID,
    settings: Settings,
    *,
    email: str = "other@example.test",
) -> str:
    now = int(datetime.now(timezone.utc).timestamp())
    claims = {
        "iss": settings.supabase_auth_issuer,
        "aud": "authenticated",
        "sub": str(subject),
        "role": "authenticated",
        "is_anonymous": False,
        "email": email,
        "iat": now - 1,
        "nbf": now - 1,
        "exp": now + 300,
    }
    return jwt.encode(
        claims,
        _TEST_PRIVATE_KEY,
        algorithm="ES256",
        headers={"kid": "profile-update-key"},
    )


def test_patch_me_rejects_unauthenticated_and_wrong_scheme(client):
    missing = client.patch("/api/auth/me", json={"diet": "veg"})
    assert missing.status_code == 401
    assert missing.json()["error"]["code"] == "TOKEN_MISSING"

    wrong_scheme = client.patch(
        "/api/auth/me",
        headers={"Authorization": "Basic dXNlcjpwYXNz"},
        json={"diet": "veg"},
    )
    assert wrong_scheme.status_code == 401
    assert wrong_scheme.json()["error"]["code"] == "INVALID_AUTH_SCHEME"


@pytest.mark.parametrize("failure", ["malformed", "expired", "invalid_signature"])
def test_patch_me_rejects_invalid_tokens(client, monkeypatch, failure: str):
    if failure == "malformed":
        _make_customer_auth(monkeypatch)
        token = "not-a-valid-jwt"
    elif failure == "expired":
        token, _, _, _ = _make_customer_auth(monkeypatch, exp_offset_seconds=-60)
    else:
        attacker_key = ec.generate_private_key(ec.SECP256R1())
        token, _, _, _ = _make_customer_auth(monkeypatch, signing_key=attacker_key)

    res = client.patch(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {token}"},
        json={"diet": "veg"},
    )
    assert res.status_code == 401
    assert res.json()["error"]["code"] == "TOKEN_INVALID"


def test_patch_me_updates_and_persists_customer_profile(client, db_session, monkeypatch):
    token, supabase_sub, _, _ = _make_customer_auth(monkeypatch, email="alice@example.test")
    headers = {"Authorization": f"Bearer {token}"}

    res = client.patch(
        "/api/auth/me",
        headers=headers,
        json={
            "diet": "jain",
            "allergens": [" Peanut ", "tree-nut", "PEANUT", "   "],
            "city": "  Bengaluru  ",
            "budget": 600,
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["user_id"] != str(supabase_sub)
    assert body["subject"] == body["user_id"]
    assert body["profile"] == {
        "diet": "jain",
        "allergens": ["peanut", "tree_nut"],
        "city": "Bengaluru",
        "budget": 600,
    }

    # Verify DB persistence using internal user ID
    user = db_session.scalar(select(User).where(User.supabase_auth_id == supabase_sub))
    assert user is not None
    assert user.id == body["user_id"]
    assert user.profile_json == {
        "diet": "jain",
        "allergens": ["peanut", "tree_nut"],
        "city": "Bengaluru",
        "budget_inr": 600,
    }

    # Verify subsequent GET /api/auth/me reflects the updated profile immediately
    me = client.get("/api/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json() == body


def test_patch_me_partial_update_preserves_omitted_fields_and_allows_clearing_nullable(
    client, db_session, monkeypatch
):
    token, supabase_sub, _, _ = _make_customer_auth(monkeypatch)
    headers = {"Authorization": f"Bearer {token}"}

    # Initial full update
    init = client.patch(
        "/api/auth/me",
        headers=headers,
        json={"diet": "veg", "allergens": ["dairy"], "city": "Mumbai", "budget": 500},
    )
    assert init.status_code == 200

    # Partial update: only budget changes
    only_budget = client.patch(
        "/api/auth/me",
        headers=headers,
        json={"budget": 850},
    )
    assert only_budget.status_code == 200
    assert only_budget.json()["profile"] == {
        "diet": "veg",
        "allergens": ["dairy"],
        "city": "Mumbai",
        "budget": 850,
    }

    # Empty object is a safe no-op
    noop = client.patch("/api/auth/me", headers=headers, json={})
    assert noop.status_code == 200
    assert noop.json()["profile"] == only_budget.json()["profile"]

    # Explicit null clears optional nullable fields (diet, city, budget)
    clear_nullable = client.patch(
        "/api/auth/me",
        headers=headers,
        json={"diet": None, "city": None, "budget": None},
    )
    assert clear_nullable.status_code == 200
    assert clear_nullable.json()["profile"] == {
        "diet": None,
        "allergens": ["dairy"],
        "city": None,
        "budget": None,
    }

    # Explicit empty list clears allergens
    clear_allergens = client.patch(
        "/api/auth/me",
        headers=headers,
        json={"allergens": []},
    )
    assert clear_allergens.status_code == 200
    assert clear_allergens.json()["profile"] == {
        "diet": None,
        "allergens": [],
        "city": None,
        "budget": None,
    }

    user = db_session.scalar(select(User).where(User.supabase_auth_id == supabase_sub))
    assert user is not None
    assert user.profile_json == {
        "diet": None,
        "allergens": [],
        "city": None,
        "budget_inr": None,
    }


def test_patch_me_accepts_budget_inr_field_name(client, monkeypatch):
    token, _, _, _ = _make_customer_auth(monkeypatch)
    res = client.patch(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {token}"},
        json={"budget_inr": 1200},
    )
    assert res.status_code == 200
    assert res.json()["profile"]["budget"] == 1200


@pytest.mark.parametrize(
    "payload",
    [
        {"diet": "keto"},
        {"diet": ""},
        {"budget": 0},
        {"budget": -100},
        {"budget": 100_001},
        {"budget": "five-hundred"},
        {"city": ""},
        {"city": "c" * 101},
        {"allergens": None},
        {"allergens": "peanut"},
        {"allergens": [123]},
        {"allergens": ["a" * 51]},
        {"allergens": [f"a{i}" for i in range(21)]},
        {"user_id": "00000000-0000-0000-0000-000000000001"},
        {"subject": "00000000-0000-0000-0000-000000000001"},
        {"supabase_auth_id": "00000000-0000-0000-0000-000000000001"},
        {"email": "attacker@example.test"},
        {"is_active": False},
        {"external_id": "hijack"},
    ],
)
def test_patch_me_rejects_invalid_and_forbidden_fields(client, monkeypatch, payload):
    token, _, _, _ = _make_customer_auth(monkeypatch)
    headers = {"Authorization": f"Bearer {token}"}

    # Seed initial valid profile so we can verify invalid requests leave it untouched
    seed = client.patch(
        "/api/auth/me",
        headers=headers,
        json={"diet": "jain", "allergens": ["peanut"], "city": "Pune", "budget": 400},
    )
    assert seed.status_code == 200

    bad = client.patch("/api/auth/me", headers=headers, json=payload)
    assert bad.status_code == 422
    assert bad.json()["error"]["code"] == "REQUEST_VALIDATION_ERROR"

    me = client.get("/api/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["profile"] == seed.json()["profile"]


def test_patch_me_enforces_customer_isolation(client, db_session, monkeypatch):
    alice_token, alice_sub, settings, _ = _make_customer_auth(
        monkeypatch, email="alice@example.test"
    )
    bob_sub = uuid4()
    bob_token = _mint_token_for_existing_setup(bob_sub, settings, email="bob@example.test")

    alice_headers = {"Authorization": f"Bearer {alice_token}"}
    bob_headers = {"Authorization": f"Bearer {bob_token}"}

    bob_init = client.patch(
        "/api/auth/me",
        headers=bob_headers,
        json={"diet": "jain", "allergens": ["peanut"], "city": "Delhi", "budget": 700},
    )
    assert bob_init.status_code == 200
    bob_internal_id = bob_init.json()["user_id"]

    # Alice updates her own profile
    alice_update = client.patch(
        "/api/auth/me",
        headers=alice_headers,
        json={"diet": "nonveg", "allergens": [], "city": "Mumbai", "budget": 1500},
    )
    assert alice_update.status_code == 200
    assert alice_update.json()["user_id"] != bob_internal_id

    # Alice tries to target Bob via user_id in request body -> rejected
    hijack = client.patch(
        "/api/auth/me",
        headers=alice_headers,
        json={"user_id": bob_internal_id, "diet": "nonveg"},
    )
    assert hijack.status_code == 422
    assert hijack.json()["error"]["code"] == "REQUEST_VALIDATION_ERROR"

    # Alice tries to target Bob via supabase_auth_id in request body -> rejected
    hijack_sub = client.patch(
        "/api/auth/me",
        headers=alice_headers,
        json={"supabase_auth_id": str(bob_sub), "diet": "nonveg"},
    )
    assert hijack_sub.status_code == 422

    # Bob's profile remains completely untouched
    bob_me = client.get("/api/auth/me", headers=bob_headers)
    assert bob_me.status_code == 200
    assert bob_me.json()["profile"] == bob_init.json()["profile"]

    alice_row = db_session.scalar(select(User).where(User.supabase_auth_id == alice_sub))
    bob_row = db_session.scalar(select(User).where(User.supabase_auth_id == bob_sub))
    assert alice_row is not None and bob_row is not None
    assert alice_row.profile_json["diet"] == "nonveg"
    assert bob_row.profile_json["diet"] == "jain"


def test_patch_me_rejects_inactive_account(client, db_session, monkeypatch):
    token, supabase_sub, _, _ = _make_customer_auth(monkeypatch)
    headers = {"Authorization": f"Bearer {token}"}

    first = client.get("/api/auth/me", headers=headers)
    assert first.status_code == 200

    user = db_session.scalar(select(User).where(User.supabase_auth_id == supabase_sub))
    assert user is not None
    user.is_active = False
    db_session.commit()

    res = client.patch("/api/auth/me", headers=headers, json={"diet": "veg"})
    assert res.status_code == 403
    assert res.json()["error"]["code"] == "ACCOUNT_UNAVAILABLE"


def test_patch_me_updated_profile_enforced_by_menu_guardrails(client, monkeypatch):
    token, _, _, _ = _make_customer_auth(monkeypatch)
    headers = {"Authorization": f"Bearer {token}"}

    update = client.patch(
        "/api/auth/me",
        headers=headers,
        json={"diet": "veg", "allergens": ["peanut"]},
    )
    assert update.status_code == 200

    menu = client.get("/api/restaurants/R001/menu", headers=headers)
    assert menu.status_code == 200
    items = menu.json()["items"]
    assert len(items) > 0
    assert all(i["veg_type"] == "veg" for i in items)
    assert all("peanut" not in [a.lower() for a in (i.get("allergens") or [])] for i in items)


@pytest.mark.parametrize("algorithm", SUPABASE_CUSTOMER_ALGORITHMS)
def test_patch_me_accepts_configured_supabase_algorithms(client, monkeypatch, algorithm: str):
    if algorithm == "RS256":
        private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        jwk = json.loads(RSAAlgorithm.to_jwk(private_key.public_key()))
    else:
        private_key = ec.generate_private_key(ec.SECP256R1())
        jwk = json.loads(ECAlgorithm.to_jwk(private_key.public_key()))
    jwk.update({"kid": f"kid-{algorithm}", "use": "sig", "alg": algorithm})

    settings = Settings(
        _env_file=None,
        environment="test",
        jwt_secret="profile-update-test-secret-at-least-32-bytes",
        supabase_customer_auth_enabled=True,
        supabase_url="https://twiggy-test.supabase.co",
    )
    verifier = SupabaseCustomerTokenVerifier(settings)
    verifier._jwks_client.fetch_data = lambda: {"keys": [jwk]}
    monkeypatch.setattr("app.api.auth.get_settings", lambda: settings)
    monkeypatch.setattr(
        "app.services.auth_service.get_supabase_customer_token_verifier",
        lambda _settings: verifier,
    )

    now = int(datetime.now(timezone.utc).timestamp())
    token = jwt.encode(
        {
            "iss": settings.supabase_auth_issuer,
            "aud": "authenticated",
            "sub": str(uuid4()),
            "role": "authenticated",
            "is_anonymous": False,
            "email": f"{algorithm.lower()}@example.test",
            "iat": now - 1,
            "nbf": now - 1,
            "exp": now + 300,
        },
        private_key,
        algorithm=algorithm,
        headers={"kid": f"kid-{algorithm}"},
    )

    res = client.patch(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {token}"},
        json={"diet": "veg"},
    )
    assert res.status_code == 200
    assert res.json()["profile"]["diet"] == "veg"


def test_patch_me_rejects_hs256_eval_token_when_customer_auth_enabled(
    client, db_session, monkeypatch
):
    from app.core.config import get_settings

    try:
        with monkeypatch.context() as mp:
            mp.setenv("SUPABASE_CUSTOMER_AUTH_ENABLED", "true")
            mp.setenv("SUPABASE_URL", "https://twiggy-test.supabase.co")
            get_settings.cache_clear()

            verifier = SupabaseCustomerTokenVerifier(get_settings())
            jwks_fetches = 0

            def fail_if_jwks_called():
                nonlocal jwks_fetches
                jwks_fetches += 1
                raise AssertionError("JWKS must not be queried for HS256 evaluation tokens")

            verifier._jwks_client.fetch_data = fail_if_jwks_called
            mp.setattr(
                "app.services.auth_service.get_supabase_customer_token_verifier",
                lambda _settings: verifier,
            )

            # Issue a valid HS256 evaluation token and verify existing eval workflows still work
            eval_res = client.post(
                "/api/eval/token",
                json={
                    "user_id": "eval-patch-reject",
                    "diet": "jain",
                    "allergens": ["peanut"],
                    "budget": 500,
                },
            )
            assert eval_res.status_code == 200
            eval_token = eval_res.json()["access_token"]
            eval_subject = eval_res.json()["subject"]
            eval_headers = {"Authorization": f"Bearer {eval_token}"}

            # PATCH /api/auth/me MUST reject the HS256 evaluation token with 401
            patch_res = client.patch("/api/auth/me", headers=eval_headers, json={"diet": "nonveg"})
            assert patch_res.status_code == 401
            assert patch_res.json()["error"]["code"] == "TOKEN_INVALID"
            assert jwks_fetches == 0

            # Persisted profile for the eval user MUST remain untouched
            user = db_session.get(User, eval_subject)
            assert user is not None
            assert user.profile_json["diet"] == "jain"
            assert user.profile_json["allergens"] == ["peanut"]
            assert user.profile_json["budget_inr"] == 500

            # Existing evaluation-token workflows remain functional
            me_res = client.get("/api/auth/me", headers=eval_headers)
            assert me_res.status_code == 200
            assert me_res.json()["user_id"] == eval_subject
            assert me_res.json()["profile"]["diet"] == "jain"

            menu_res = client.get("/api/restaurants/R001/menu", headers=eval_headers)
            assert menu_res.status_code == 200
            assert all(item["jain_friendly"] is True for item in menu_res.json()["items"])
    finally:
        get_settings.cache_clear()


def test_patch_me_rejects_hs256_eval_token_when_customer_auth_disabled(client, db_session):
    eval_res = client.post(
        "/api/eval/token",
        json={"user_id": "eval-patch-disabled-auth", "diet": "veg"},
    )
    assert eval_res.status_code == 200
    eval_token = eval_res.json()["access_token"]
    eval_subject = eval_res.json()["subject"]
    eval_headers = {"Authorization": f"Bearer {eval_token}"}

    patch_res = client.patch("/api/auth/me", headers=eval_headers, json={"diet": "nonveg"})
    assert patch_res.status_code == 401
    assert patch_res.json()["error"]["code"] == "CUSTOMER_AUTH_REQUIRED"

    user = db_session.get(User, eval_subject)
    assert user is not None
    assert user.profile_json["diet"] == "veg"

    # GET /api/auth/me with the eval token continues working
    me_res = client.get("/api/auth/me", headers=eval_headers)
    assert me_res.status_code == 200
    assert me_res.json()["user_id"] == eval_subject
