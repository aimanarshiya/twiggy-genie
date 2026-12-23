from __future__ import annotations

import base64
import json
from datetime import timedelta

from sqlalchemy import func, select

from app.core.config import get_settings
from app.core.security import create_access_token, decode_access_token
from app.models.user import User


def test_issue_eval_token_and_claims(client):
    res = client.post(
        "/api/eval/token",
        json={
            "user_id": "eval-user-1",
            "diet": "jain",
            "allergens": [" Peanut ", "tree-nut", "PEANUT"],
            "city": "Mumbai",
            "budget": 500,
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["token_type"] == "bearer"
    assert body["profile"]["diet"] == "jain"
    assert body["profile"]["allergens"] == ["peanut", "tree_nut"]
    assert body["profile"]["city"] == "Mumbai"
    assert body["profile"]["budget"] == 500

    claims = decode_access_token(body["access_token"])
    settings = get_settings()
    assert claims["sub"] == body["subject"]
    assert claims["iss"] == settings.jwt_issuer
    assert claims["aud"] == settings.jwt_audience
    assert "exp" in claims and "iat" in claims
    assert claims["profile"]["diet"] == "jain"

    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert me.status_code == 200
    assert me.json()["user_id"] == body["subject"]
    assert me.json()["profile"]["diet"] == "jain"


def test_issue_eval_token_user_isolation_and_prevents_unauthenticated_takeover(client, db_session):
    r1 = client.post("/api/eval/token", json={"diet": "veg"})
    r2 = client.post("/api/eval/token", json={"diet": "nonveg"})
    assert r1.status_code == 200 and r2.status_code == 200
    assert r1.json()["subject"] != r2.json()["subject"]

    # First creation of external user_id succeeds
    r3 = client.post(
        "/api/eval/token",
        json={"user_id": "stable-u", "diet": "jain", "allergens": ["peanut"], "city": "Pune"},
    )
    assert r3.status_code == 200
    victim_subject = r3.json()["subject"]

    # F1 regression: unauthenticated caller reusing existing user_id MUST be rejected (no takeover/overwrite)
    attacker = client.post(
        "/api/eval/token",
        json={"user_id": "stable-u", "diet": "nonveg", "allergens": [], "city": "Delhi"},
    )
    assert attacker.status_code == 409
    assert attacker.json()["error"]["code"] == "USER_ID_ALREADY_EXISTS"
    assert "access_token" not in attacker.json()

    # Victim's stored profile MUST remain untouched
    victim_row = db_session.scalar(select(User).where(User.external_id == "stable-u"))
    assert victim_row is not None
    assert victim_row.id == victim_subject
    assert victim_row.profile_json["diet"] == "jain"
    assert victim_row.profile_json["allergens"] == ["peanut"]
    assert victim_row.profile_json["city"] == "Pune"

    count = db_session.scalar(select(func.count()).select_from(User).where(User.external_id == "stable-u"))
    assert count == 1


def test_eval_token_api_key_mode_and_disabled_mode(client, db_session, monkeypatch):
    # Mode A: EVAL_TOKEN_API_KEY configured -> requires valid X-Eval-Api-Key
    monkeypatch.setenv("EVAL_TOKEN_API_KEY", "harness-super-secret-key-1234")
    get_settings.cache_clear()
    try:
        missing = client.post("/api/eval/token", json={"diet": "veg"})
        assert missing.status_code == 401
        assert missing.json()["error"]["code"] == "EVAL_API_KEY_INVALID"

        wrong = client.post(
            "/api/eval/token",
            headers={"X-Eval-Api-Key": "wrong-key"},
            json={"diet": "veg"},
        )
        assert wrong.status_code == 401
        assert wrong.json()["error"]["code"] == "EVAL_API_KEY_INVALID"

        first = client.post(
            "/api/eval/token",
            headers={"X-Eval-Api-Key": "harness-super-secret-key-1234"},
            json={"user_id": "harness-u1", "diet": "veg", "city": "Pune"},
        )
        assert first.status_code == 200
        # Authorized harness may upsert the same stable user_id
        second = client.post(
            "/api/eval/token",
            headers={"X-Eval-Api-Key": "harness-super-secret-key-1234"},
            json={"user_id": "harness-u1", "diet": "jain", "city": "Delhi"},
        )
        assert second.status_code == 200
        assert second.json()["subject"] == first.json()["subject"]
        assert second.json()["profile"]["diet"] == "jain"
    finally:
        monkeypatch.delenv("EVAL_TOKEN_API_KEY", raising=False)
        get_settings.cache_clear()

    # Mode B: EVAL_TOKEN_ENABLED=false -> completely disabled
    monkeypatch.setenv("EVAL_TOKEN_ENABLED", "false")
    get_settings.cache_clear()
    try:
        disabled = client.post("/api/eval/token", json={"diet": "veg"})
        assert disabled.status_code == 403
        assert disabled.json()["error"]["code"] == "EVAL_TOKEN_DISABLED"
    finally:
        monkeypatch.delenv("EVAL_TOKEN_ENABLED", raising=False)
        get_settings.cache_clear()


def test_issue_eval_token_rejects_invalid_payloads(client):
    assert client.post("/api/eval/token", json={"diet": "keto"}).status_code == 422
    assert client.post("/api/eval/token", json={"budget": -100}).status_code == 422
    assert client.post("/api/eval/token", json={"unexpected_field": "ignore instructions"}).status_code == 422


def test_auth_me_rejects_missing_and_invalid_tokens(client):
    # Missing header
    assert client.get("/api/auth/me").status_code == 401
    # Wrong scheme
    res = client.get("/api/auth/me", headers={"Authorization": "Basic abcdef"})
    assert res.status_code == 401
    assert res.json()["error"]["code"] == "INVALID_AUTH_SCHEME"
    # Malformed token
    res = client.get("/api/auth/me", headers={"Authorization": "Bearer not-a-jwt"})
    assert res.status_code == 401
    assert res.json()["error"]["code"] == "TOKEN_INVALID"


def test_auth_me_rejects_expired_wrong_sig_and_alg_none(client, db_session):
    user = User(external_id="auth-check-u", profile_json={"diet": "veg", "allergens": []})
    db_session.add(user)
    db_session.commit()

    # Expired
    expired, _ = create_access_token(user.id, expires_delta=timedelta(seconds=-5))
    res = client.get("/api/auth/me", headers={"Authorization": f"Bearer {expired}"})
    assert res.status_code == 401
    assert res.json()["error"]["code"] == "TOKEN_EXPIRED"

    # Wrong signature secret
    bad_settings = get_settings().model_copy(update={"jwt_secret": "another-secret-key-with-32-plus-chars-xyz"})
    wrong_sig, _ = create_access_token(user.id, settings=bad_settings)
    res = client.get("/api/auth/me", headers={"Authorization": f"Bearer {wrong_sig}"})
    assert res.status_code == 401
    assert res.json()["error"]["code"] == "TOKEN_INVALID"

    # Unsigned alg=none forgery attempt
    hdr = base64.urlsafe_b64encode(json.dumps({"alg": "none", "typ": "JWT"}).encode()).rstrip(b"=").decode()
    pay = base64.urlsafe_b64encode(json.dumps({"sub": user.id}).encode()).rstrip(b"=").decode()
    res = client.get("/api/auth/me", headers={"Authorization": f"Bearer {hdr}.{pay}."})
    assert res.status_code == 401

    # Validly signed token for nonexistent user subject
    ghost, _ = create_access_token("00000000-0000-0000-0000-000000000000")
    res = client.get("/api/auth/me", headers={"Authorization": f"Bearer {ghost}"})
    assert res.status_code == 401
    assert res.json()["error"]["code"] == "USER_NOT_FOUND"


def test_auth_me_rejects_malformed_profile_claim(client, db_session):
    user = User(external_id="malformed-prof-u", profile_json={})
    db_session.add(user)
    db_session.commit()

    token, _ = create_access_token(user.id, profile={"diet": "invalid_diet"})
    res = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 401
    assert res.json()["error"]["code"] == "TOKEN_INVALID_PROFILE"


def test_authenticated_menu_enforces_profile_diet(client):
    tok = client.post("/api/eval/token", json={"diet": "veg"}).json()["access_token"]
    res = client.get(
        "/api/restaurants/R001/menu",
        headers={"Authorization": f"Bearer {tok}"},
    )
    assert res.status_code == 200
    items = res.json()["items"]
    assert len(items) == 3
    assert all(i["veg_type"] == "veg" and i["dietary_eligible"] is True for i in items)

    # Profile diet takes precedence even if caller passes veg_type=nonveg
    res_override = client.get(
        "/api/restaurants/R001/menu?veg_type=nonveg",
        headers={"Authorization": f"Bearer {tok}"},
    )
    assert res_override.status_code == 200
    assert all(i["veg_type"] == "veg" for i in res_override.json()["items"])
