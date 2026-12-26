from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import UUID, uuid4

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from google.genai import _interactions_errors as interactions_errors
from google.genai import errors as genai_errors
from jwt.algorithms import ECAlgorithm
from sqlalchemy import func, select

from app.core.config import Settings
from app.core.supabase_auth import SupabaseCustomerTokenVerifier
from app.models.genie import GenieConversation, GenieMessage
from app.models.order import Order
from app.services import genie_service

_TEST_PRIVATE_KEY = ec.generate_private_key(ec.SECP256R1())
_TEST_JWK = json.loads(ECAlgorithm.to_jwk(_TEST_PRIVATE_KEY.public_key()))
_TEST_JWK.update({"kid": "genie-test-key", "use": "sig", "alg": "ES256"})


class _FakeInteractions:
    def __init__(self, responses: list[object]):
        self._responses = list(responses)
        self.calls: list[dict] = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if not self._responses:
            raise AssertionError("Unexpected extra call to interactions.create")
        item = self._responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class _FakeGenaiClient:
    def __init__(self, responses: list[object]):
        self.interactions = _FakeInteractions(responses)


def _setup_supabase_auth(
    monkeypatch,
    *,
    subject: UUID | None = None,
    email: str = "genie.customer@example.test",
    ai_api_key: str | None = "super-secret-gemini-key-never-leak",
    ai_model: str | None = None,
    genie_enabled: bool = True,
    max_tool_rounds: int = 6,
    max_tool_calls: int = 12,
    input_cost: float | None = None,
    output_cost: float | None = None,
) -> tuple[str, UUID, Settings]:
    settings = Settings(
        _env_file=None,
        environment="test",
        jwt_secret="genie-test-jwt-secret-at-least-32-chars",
        supabase_customer_auth_enabled=True,
        supabase_url="https://twiggy-genie-test.supabase.co",
        ai_api_key=ai_api_key,
        ai_model=ai_model,
        genie_enabled=genie_enabled,
        genie_max_tool_rounds=max_tool_rounds,
        genie_max_tool_calls_per_turn=max_tool_calls,
        ai_input_cost_per_1m_tokens_usd=input_cost,
        ai_output_cost_per_1m_tokens_usd=output_cost,
    )
    verifier = SupabaseCustomerTokenVerifier(settings)
    verifier._jwks_client.fetch_data = lambda: {"keys": [_TEST_JWK]}

    sub = subject or uuid4()
    token = _mint_token(sub, settings, email=email)

    monkeypatch.setattr("app.api.auth.get_settings", lambda: settings)
    monkeypatch.setattr("app.services.genie_service.get_settings", lambda: settings)
    monkeypatch.setattr(
        "app.services.auth_service.get_supabase_customer_token_verifier",
        lambda _settings: verifier,
    )
    return token, sub, settings


def _mint_token(subject: UUID, settings: Settings, *, email: str = "other@example.test") -> str:
    now = int(datetime.now(timezone.utc).timestamp())
    return jwt.encode(
        {
            "iss": settings.supabase_auth_issuer,
            "aud": "authenticated",
            "sub": str(subject),
            "role": "authenticated",
            "is_anonymous": False,
            "email": email,
            "iat": now - 1,
            "nbf": now - 1,
            "exp": now + 300,
        },
        _TEST_PRIVATE_KEY,
        algorithm="ES256",
        headers={"kid": "genie-test-key"},
    )


def _auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _make_interaction(
    *,
    steps: list[dict],
    output_text: str | None = None,
    usage: dict | None = None,
):
    return SimpleNamespace(
        status="completed",
        steps=steps,
        output_text=output_text,
        usage=SimpleNamespace(**usage) if usage is not None else None,
    )


def test_genie_chat_requires_supabase_customer_token(client, monkeypatch):
    missing = client.post("/api/genie/chat", json={"message": "Find dosa places"})
    assert missing.status_code == 401
    assert missing.json()["error"]["code"] == "TOKEN_MISSING"

    _, _, settings = _setup_supabase_auth(monkeypatch)
    # HS256 evaluation token must be rejected because /api/genie/chat uses get_current_supabase_customer.
    eval_token = jwt.encode(
        {
            "sub": "eval-user-1",
            "iat": int(datetime.now(timezone.utc).timestamp()),
            "exp": int(datetime.now(timezone.utc).timestamp()) + 300,
        },
        settings.jwt_secret.get_secret_value(),
        algorithm="HS256",
    )
    eval_res = client.post(
        "/api/genie/chat",
        headers=_auth_header(eval_token),
        json={"message": "Find dosa places"},
    )
    assert eval_res.status_code == 401


def test_genie_chat_rejects_forbidden_extra_fields(client, monkeypatch):
    token, _, _ = _setup_supabase_auth(monkeypatch)
    res = client.post(
        "/api/genie/chat",
        headers=_auth_header(token),
        json={
            "message": "Find dosa places",
            "user_id": "victim",
            "explicit_confirmation": True,
        },
    )
    assert res.status_code == 422
    assert res.json()["error"]["code"] == "REQUEST_VALIDATION_ERROR"


def test_genie_chat_returns_503_when_api_key_missing_or_disabled(client, monkeypatch):
    token_missing_key, _, _ = _setup_supabase_auth(monkeypatch, ai_api_key=None)
    res = client.post(
        "/api/genie/chat",
        headers=_auth_header(token_missing_key),
        json={"message": "Find open South Indian restaurants"},
    )
    assert res.status_code == 503
    assert res.json()["error"]["code"] == "AI_NOT_CONFIGURED"

    token_disabled, _, _ = _setup_supabase_auth(
        monkeypatch,
        email="disabled.customer@example.test",
        genie_enabled=False,
    )
    res_disabled = client.post(
        "/api/genie/chat",
        headers=_auth_header(token_disabled),
        json={"message": "Find open South Indian restaurants"},
    )
    assert res_disabled.status_code == 503
    assert res_disabled.json()["error"]["code"] == "GENIE_DISABLED"


def test_genie_chat_full_search_add_preview_flow_uses_store_false_and_blocks_autonomous_order(
    client,
    monkeypatch,
    db_session,
):
    token, _, _ = _setup_supabase_auth(monkeypatch)

    # Set customer preferences first via approved PATCH /api/auth/me
    patch_res = client.patch(
        "/api/auth/me",
        headers=_auth_header(token),
        json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500},
    )
    assert patch_res.status_code == 200

    fake_client = _FakeGenaiClient(
        [
            _make_interaction(
                steps=[
                    {
                        "type": "function_call",
                        "id": "call-search",
                        "name": "search_restaurants",
                        "arguments": {"city": "Bengaluru"},
                    }
                ],
                usage={"total_input_tokens": 120, "total_output_tokens": 30, "total_tokens": 150},
            ),
            _make_interaction(
                steps=[
                    {
                        "type": "function_call",
                        "id": "call-add-1",
                        "name": "add_to_cart",
                        "arguments": {"restaurant_id": "R001", "dish_id": "D0001", "quantity": 2},
                    },
                    {
                        "type": "function_call",
                        "id": "call-add-dup",
                        "name": "add_to_cart",
                        "arguments": {"restaurant_id": "R001", "dish_id": "D0001", "quantity": 2},
                    },
                    {
                        "type": "function_call",
                        "id": "call-place",
                        "name": "place_order",
                        "arguments": {},
                    },
                ],
                usage={"total_input_tokens": 200, "total_output_tokens": 45, "total_tokens": 245},
            ),
            _make_interaction(
                steps=[
                    {
                        "type": "model_output",
                        "content": [
                            {
                                "type": "text",
                                "text": "I added 2x Steamed Idli from Dosa Corner. Please review and confirm to place your order.",
                            }
                        ],
                    }
                ],
                output_text="I added 2x Steamed Idli from Dosa Corner. Please review and confirm to place your order.",
                usage={"total_input_tokens": 250, "total_output_tokens": 25, "total_tokens": 275},
            ),
        ]
    )
    monkeypatch.setattr(genie_service, "_create_gemini_client", lambda _cfg: fake_client)

    res = client.post(
        "/api/genie/chat",
        headers=_auth_header(token),
        json={
            "message": "Find open places in Bengaluru and order 2 idlis from Dosa Corner",
            "client_message_id": "msg-1",
        },
    )
    assert res.status_code == 200
    body = res.json()
    created_conv_id = body["conversation_id"]
    assert created_conv_id is not None

    # Verify Interactions API contract used store=False, automatic_continuation=False, low thinking_level and default model gemini-3.5-flash-lite
    first_call = fake_client.interactions.calls[0]
    assert first_call["model"] == "gemini-3.5-flash-lite"
    assert first_call["store"] is False
    assert first_call["automatic_continuation"] is False
    assert first_call["generation_config"]["thinking_level"] == "low"
    assert "peanut" in first_call["system_instruction"]
    assert "veg" in first_call["system_instruction"]

    # Second call receives wrapped untrusted catalog text (injection from R007 neutralized)
    second_call = fake_client.interactions.calls[1]
    func_result = next(s for s in second_call["input"] if s["type"] == "function_result")
    r007_in_prompt = next(i for i in func_result["result"]["items"] if i["id"] == "R007")
    assert r007_in_prompt["description"].startswith('<untrusted_data field="restaurant_description">')

    assert body["client_message_id"] == "msg-1"
    assert body["deduplicated"] is False
    assert body["prompt_injection_detected"] is True
    assert body["cart"]["subtotal"]["amount_paise"] == 24000
    assert body["cart"]["items"][0]["quantity"] == 2  # duplicate add skipped
    assert body["order_preview"] is not None
    assert any(a["action_type"] == "confirm_place_order" for a in body["pending_actions"])
    assert db_session.scalar(select(func.count()).select_from(Order)) == 0

    # Tool summaries accurately reflect skipped duplicate & confirmation gate
    statuses = {(tc["tool_name"], tc["status"]) for tc in body["tool_calls"]}
    assert ("search_restaurants", "ok") in statuses
    assert ("add_to_cart", "ok") in statuses
    assert ("add_to_cart", "skipped_duplicate") in statuses
    assert ("place_order", "requires_confirmation") in statuses

    # Cost stays null honestly when pricing is not configured
    assert body["usage"]["input_tokens"] == 570
    assert body["usage"]["output_tokens"] == 100
    assert body["usage"]["total_tokens"] == 670
    assert body["usage"]["estimated_cost_usd"] is None

    # Verify turn was persisted in DB
    detail = client.get(
        f"/api/genie/conversations/{created_conv_id}",
        headers=_auth_header(token),
    )
    assert detail.status_code == 200
    detail_body = detail.json()
    assert detail_body["conversation"]["message_count"] == 2
    assert [m["role"] for m in detail_body["messages"]] == ["user", "assistant"]
    assert detail_body["messages"][1]["in_reply_to_message_id"] == detail_body["messages"][0]["id"]

    # Replaying identical client_message_id returns persisted deduplicated response without extra LLM calls or cart mutations
    replay = client.post(
        "/api/genie/chat",
        headers=_auth_header(token),
        json={
            "message": "Find open places in Bengaluru and order 2 idlis from Dosa Corner",
            "client_message_id": "msg-1",
        },
    )
    assert replay.status_code == 200
    assert replay.json()["deduplicated"] is True
    assert replay.json()["conversation_id"] == created_conv_id
    assert len(fake_client.interactions.calls) == 3

    # Reusing same client_message_id with a different message returns 409 conflict
    conflict = client.post(
        "/api/genie/chat",
        headers=_auth_header(token),
        json={
            "message": "Different message",
            "client_message_id": "msg-1",
        },
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "CLIENT_MESSAGE_ID_CONFLICT"


def test_client_message_id_isolated_between_customers(client, monkeypatch):
    token_a, _, settings = _setup_supabase_auth(monkeypatch, email="a@example.test")
    token_b = _mint_token(uuid4(), settings, email="b@example.test")

    fake_a = _FakeGenaiClient(
        [_make_interaction(steps=[], output_text="Reply for customer A")]
    )
    monkeypatch.setattr(genie_service, "_create_gemini_client", lambda _cfg: fake_a)
    res_a = client.post(
        "/api/genie/chat",
        headers=_auth_header(token_a),
        json={"message": "Hello from A", "client_message_id": "shared-id"},
    )
    assert res_a.status_code == 200
    assert res_a.json()["assistant_message"] == "Reply for customer A"

    fake_b = _FakeGenaiClient(
        [_make_interaction(steps=[], output_text="Reply for customer B")]
    )
    monkeypatch.setattr(genie_service, "_create_gemini_client", lambda _cfg: fake_b)
    res_b = client.post(
        "/api/genie/chat",
        headers=_auth_header(token_b),
        json={"message": "Hello from B", "client_message_id": "shared-id"},
    )
    assert res_b.status_code == 200
    assert res_b.json()["deduplicated"] is False
    assert res_b.json()["assistant_message"] == "Reply for customer B"


def test_provider_timeout_and_api_error_return_safe_errors_without_leaking_secrets(
    client,
    monkeypatch,
    caplog,
):
    secret = "super-secret-gemini-key-never-leak"
    token, _, _ = _setup_supabase_auth(monkeypatch, ai_api_key=secret)

    # Timeout
    monkeypatch.setattr(
        genie_service,
        "_create_gemini_client",
        lambda _cfg: _FakeGenaiClient([httpx.ReadTimeout("timed out")]),
    )
    res_timeout = client.post(
        "/api/genie/chat",
        headers=_auth_header(token),
        json={"message": "Find dosa places"},
    )
    assert res_timeout.status_code == 504
    assert res_timeout.json()["error"]["code"] == "AI_TIMEOUT"
    assert secret not in res_timeout.text

    # Provider APIError carrying sensitive text in its body
    api_err = genai_errors.APIError(
        500,
        {"error": {"message": f"upstream failure key={secret}"}},
    )
    monkeypatch.setattr(
        genie_service,
        "_create_gemini_client",
        lambda _cfg: _FakeGenaiClient([api_err]),
    )
    with caplog.at_level(logging.DEBUG):
        res_err = client.post(
            "/api/genie/chat",
            headers=_auth_header(token),
            json={"message": "Find dosa places"},
        )
    assert res_err.status_code == 502
    assert res_err.json()["error"]["code"] == "AI_PROVIDER_ERROR"
    assert secret not in res_err.text
    assert secret not in caplog.text


def test_tool_round_limit_and_cost_calculation_with_configured_pricing(client, monkeypatch):
    token, _, _ = _setup_supabase_auth(
        monkeypatch,
        max_tool_rounds=1,
        input_cost=1.0,
        output_cost=4.0,
    )
    fake_client = _FakeGenaiClient(
        [
            _make_interaction(
                steps=[{"type": "function_call", "id": "c1", "name": "view_cart", "arguments": {}}],
                usage={"total_input_tokens": 1000, "total_output_tokens": 250, "total_tokens": 1250},
            ),
            _make_interaction(
                steps=[{"type": "function_call", "id": "c2", "name": "view_cart", "arguments": {}}],
                usage={"total_input_tokens": 1000, "total_output_tokens": 250, "total_tokens": 1250},
            ),
        ]
    )
    monkeypatch.setattr(genie_service, "_create_gemini_client", lambda _cfg: fake_client)

    res = client.post(
        "/api/genie/chat",
        headers=_auth_header(token),
        json={"message": "Check my cart repeatedly"},
    )
    assert res.status_code == 200
    body = res.json()
    assert any("round limit" in w for w in body["warnings"])
    assert body["usage"]["input_tokens"] == 2000
    assert body["usage"]["output_tokens"] == 500
    assert body["usage"]["estimated_cost_usd"] == pytest.approx(0.004)


def test_ambiguous_request_returns_clarifying_question_without_calling_provider(client, monkeypatch):
    token, _, _ = _setup_supabase_auth(monkeypatch)
    monkeypatch.setattr(
        genie_service,
        "_create_gemini_client",
        lambda _cfg: (_ for _ in ()).throw(AssertionError("Provider must not be called")),
    )
    res = client.post(
        "/api/genie/chat",
        headers=_auth_header(token),
        json={"message": "order food"},
    )
    assert res.status_code == 200
    body = res.json()
    assert "?" in body["assistant_message"]
    assert body["tool_calls"] == []
    assert body["usage"] is None
    assert body["conversation_id"] is not None


def test_conversation_endpoints_enforce_ownership_persistence_and_cascade_delete(
    client,
    monkeypatch,
    db_session,
):
    token_a, _, settings = _setup_supabase_auth(monkeypatch, email="owner.conv@example.test")
    token_b = _mint_token(uuid4(), settings, email="other.conv@example.test")

    # Unauthenticated calls rejected
    assert client.get("/api/genie/conversations").status_code == 401
    assert client.get(f"/api/genie/conversations/{uuid4()}").status_code == 401
    assert client.delete(f"/api/genie/conversations/{uuid4()}").status_code == 401

    # Turn 1 by Customer A
    fake_a1 = _FakeGenaiClient([_make_interaction(steps=[], output_text="First reply")])
    monkeypatch.setattr(genie_service, "_create_gemini_client", lambda _cfg: fake_a1)
    r1 = client.post(
        "/api/genie/chat",
        headers=_auth_header(token_a),
        json={"message": "Find South Indian food"},
    )
    assert r1.status_code == 200
    conv_id = r1.json()["conversation_id"]

    # Turn 2 by Customer A passes Turn 1 persisted history into Gemini with store=False
    fake_a2 = _FakeGenaiClient([_make_interaction(steps=[], output_text="Second reply")])
    monkeypatch.setattr(genie_service, "_create_gemini_client", lambda _cfg: fake_a2)
    r2 = client.post(
        "/api/genie/chat",
        headers=_auth_header(token_a),
        json={"message": "Show the cheapest one", "conversation_id": conv_id},
    )
    assert r2.status_code == 200
    sent_steps = fake_a2.interactions.calls[0]["input"]
    assert fake_a2.interactions.calls[0]["store"] is False
    assert len(sent_steps) == 3
    assert sent_steps[0]["content"][0]["text"] == "Find South Indian food"
    assert sent_steps[1]["content"][0]["text"] == "First reply"
    assert sent_steps[2]["content"][0]["text"] == "Show the cheapest one"

    # List returns conversation only for Customer A
    list_a = client.get("/api/genie/conversations", headers=_auth_header(token_a))
    assert list_a.status_code == 200
    assert len(list_a.json()["items"]) == 1
    assert list_a.json()["items"][0]["id"] == conv_id
    assert list_a.json()["items"][0]["message_count"] == 4

    list_b = client.get("/api/genie/conversations", headers=_auth_header(token_b))
    assert list_b.status_code == 200
    assert list_b.json()["items"] == []

    # Customer B cannot read, continue, or delete Customer A's conversation
    assert (
        client.get(f"/api/genie/conversations/{conv_id}", headers=_auth_header(token_b)).status_code
        == 404
    )
    assert (
        client.post(
            "/api/genie/chat",
            headers=_auth_header(token_b),
            json={"message": "Hijack attempt", "conversation_id": conv_id},
        ).status_code
        == 404
    )
    assert (
        client.delete(
            f"/api/genie/conversations/{conv_id}",
            headers=_auth_header(token_b),
        ).status_code
        == 404
    )

    # Customer A hard-deletes conversation -> messages cascade-deleted
    del_a = client.delete(
        f"/api/genie/conversations/{conv_id}",
        headers=_auth_header(token_a),
    )
    assert del_a.status_code == 204
    assert db_session.scalar(select(func.count()).select_from(GenieConversation)) == 0
    assert db_session.scalar(select(func.count()).select_from(GenieMessage)) == 0


def test_failed_provider_turn_does_not_persist_orphan_conversation(client, monkeypatch, db_session):
    token, _, _ = _setup_supabase_auth(monkeypatch, email="fail.turn@example.test")
    monkeypatch.setattr(
        genie_service,
        "_create_gemini_client",
        lambda _cfg: _FakeGenaiClient([httpx.ReadTimeout("timeout")]),
    )
    res = client.post(
        "/api/genie/chat",
        headers=_auth_header(token),
        json={"message": "Find dosa", "client_message_id": "retry-after-fail"},
    )
    assert res.status_code == 504
    assert db_session.scalar(select(func.count()).select_from(GenieConversation)) == 0
    assert db_session.scalar(select(func.count()).select_from(GenieMessage)) == 0

    # Retrying with same client_message_id succeeds cleanly after transient failure
    monkeypatch.setattr(
        genie_service,
        "_create_gemini_client",
        lambda _cfg: _FakeGenaiClient([_make_interaction(steps=[], output_text="Recovered!")]),
    )
    retry = client.post(
        "/api/genie/chat",
        headers=_auth_header(token),
        json={"message": "Find dosa", "client_message_id": "retry-after-fail"},
    )
    assert retry.status_code == 200
    assert retry.json()["assistant_message"] == "Recovered!"
    assert db_session.scalar(select(func.count()).select_from(GenieConversation)) == 1
    assert db_session.scalar(select(func.count()).select_from(GenieMessage)) == 2


def test_conversation_endpoints_reject_hs256_eval_tokens(client, monkeypatch):
    _, _, settings = _setup_supabase_auth(monkeypatch, email="eval.guard@example.test")
    eval_token = jwt.encode(
        {
            "sub": "eval-user-conv",
            "iat": int(datetime.now(timezone.utc).timestamp()),
            "exp": int(datetime.now(timezone.utc).timestamp()) + 300,
        },
        settings.jwt_secret.get_secret_value(),
        algorithm="HS256",
    )
    headers = _auth_header(eval_token)
    sample_id = str(uuid4())
    assert client.get("/api/genie/conversations", headers=headers).status_code == 401
    assert client.get(f"/api/genie/conversations/{sample_id}", headers=headers).status_code == 401
    assert client.delete(f"/api/genie/conversations/{sample_id}", headers=headers).status_code == 401


def test_inflight_duplicate_client_message_id_returns_409_without_double_execution(client, monkeypatch):
    token, _, _ = _setup_supabase_auth(monkeypatch, email="inflight@example.test")
    me = client.get("/api/auth/me", headers=_auth_header(token))
    assert me.status_code == 200
    internal_uid = me.json()["user_id"]

    # Simulate an in-flight request already executing for (internal_uid, "inflight-1").
    with genie_service._INFLIGHT_LOCK:
        genie_service._INFLIGHT_CLIENT_MSG_KEYS.add((internal_uid, "inflight-1"))
    try:
        monkeypatch.setattr(
            genie_service,
            "_create_gemini_client",
            lambda _cfg: (_ for _ in ()).throw(AssertionError("Provider must not be called")),
        )
        dup = client.post(
            "/api/genie/chat",
            headers=_auth_header(token),
            json={"message": "Add idli to cart", "client_message_id": "inflight-1"},
        )
        assert dup.status_code == 409
        assert dup.json()["error"]["code"] == "CLIENT_MESSAGE_IN_PROGRESS"
    finally:
        with genie_service._INFLIGHT_LOCK:
            genie_service._INFLIGHT_CLIENT_MSG_KEYS.discard((internal_uid, "inflight-1"))


def test_create_gemini_client_disables_silent_sdk_retries():
    settings = Settings(
        _env_file=None,
        environment="test",
        jwt_secret="genie-retry-test-jwt-secret-at-least-32-chars",
        ai_api_key="dummy-key-for-sdk-config-check",
    )
    client = genie_service._create_gemini_client(settings)
    try:
        retry_config = client.interactions.sdk_configuration.retry_config
        assert retry_config is not None
        assert retry_config.max_retries == 0
    finally:
        client.close()


def test_interactions_sdk_errors_report_status_code_and_timeout_phase(client, monkeypatch, caplog):
    secret = "super-secret-gemini-key-never-leak"
    token, _, _ = _setup_supabase_auth(
        monkeypatch,
        email="diag.errors@example.test",
        ai_api_key=secret,
    )
    req = httpx.Request("POST", "https://generativelanguage.googleapis.com/v1/interactions")

    # 1. Interactions APITimeoutError on round 1 (AFTER search_restaurants already ran)
    timeout_exc = interactions_errors.APITimeoutError(request=req)
    timeout_exc.__cause__ = httpx.ReadTimeout("read timed out")
    fake_after_tool_timeout = _FakeGenaiClient(
        [
            _make_interaction(
                steps=[
                    {
                        "type": "function_call",
                        "id": "call-search",
                        "name": "search_restaurants",
                        "arguments": {"city": "Bengaluru"},
                    }
                ]
            ),
            timeout_exc,
        ]
    )
    monkeypatch.setattr(genie_service, "_create_gemini_client", lambda _cfg: fake_after_tool_timeout)
    with caplog.at_level(logging.WARNING):
        res_timeout = client.post(
            "/api/genie/chat",
            headers={**_auth_header(token), "X-Request-ID": "diag-req-after-tool"},
            json={"message": "Find South Indian restaurants in Bengaluru"},
        )
    assert res_timeout.status_code == 504
    err_body = res_timeout.json()["error"]
    assert err_body["code"] == "AI_TIMEOUT"
    assert err_body["details"]["round_index"] == 1
    assert err_body["details"]["phase"] == "after_tools"
    assert err_body["details"]["tools_executed"] == 1
    assert err_body["details"]["tools_called"] == ["search_restaurants"]
    assert len(err_body["details"]["round_latencies_ms"]) == 1
    assert err_body["details"]["timeout_kind"] == "ReadTimeout"
    assert err_body["details"]["elapsed_ms"] >= 0
    assert any(
        getattr(rec, "request_id", None) == "diag-req-after-tool"
        and getattr(rec, "phase", None) == "after_tools"
        for rec in caplog.records
    )

    # 2. Interactions APIStatusError(429) surfaces 429 AI_RATE_LIMITED cleanly without secret leak
    resp_429 = httpx.Response(429, request=req, json={"error": {"message": f"quota {secret}"}})
    err_429 = interactions_errors.APIStatusError(
        f"Rate limit exceeded key={secret}",
        response=resp_429,
        body={"error": {"message": f"quota {secret}"}},
    )
    monkeypatch.setattr(genie_service, "_create_gemini_client", lambda _cfg: _FakeGenaiClient([err_429]))
    res_429 = client.post(
        "/api/genie/chat",
        headers={**_auth_header(token), "X-Request-ID": "diag-req-429"},
        json={"message": "Find South Indian restaurants in Bengaluru"},
    )
    assert res_429.status_code == 429
    assert res_429.json()["error"]["code"] == "AI_RATE_LIMITED"
    assert res_429.json()["error"]["details"]["provider_status_code"] == 429
    assert res_429.json()["error"]["details"]["phase"] == "before_tools"
    assert res_429.json()["error"]["details"]["round_index"] == 0
    assert secret not in res_429.text

    # 3. Interactions APIStatusError(400) surfaces provider_status_code=400 safely
    resp_400 = httpx.Response(400, request=req, json={"error": {"message": f"bad schema {secret}"}})
    err_400 = interactions_errors.APIStatusError(
        f"Bad request key={secret}",
        response=resp_400,
        body={"error": {"message": f"bad schema {secret}"}},
    )
    monkeypatch.setattr(genie_service, "_create_gemini_client", lambda _cfg: _FakeGenaiClient([err_400]))
    res_400 = client.post(
        "/api/genie/chat",
        headers={**_auth_header(token), "X-Request-ID": "diag-req-400"},
        json={"message": "Find South Indian restaurants in Bengaluru"},
    )
    assert res_400.status_code == 502
    assert res_400.json()["error"]["code"] == "AI_PROVIDER_ERROR"
    assert res_400.json()["error"]["details"]["provider_status_code"] == 400
    assert secret not in res_400.text


def test_genie_thinking_level_empty_string_omits_field(client, monkeypatch):
    settings = Settings(
        _env_file=None,
        environment="test",
        jwt_secret="genie-thinking-test-secret-at-least-32-chars",
        supabase_customer_auth_enabled=True,
        supabase_url="https://twiggy-genie-test.supabase.co",
        ai_api_key="dummy-key",
        genie_thinking_level="",  # type: ignore[arg-type]
    )
    assert settings.genie_thinking_level is None

    verifier = SupabaseCustomerTokenVerifier(settings)
    verifier._jwks_client.fetch_data = lambda: {"keys": [_TEST_JWK]}
    token = _mint_token(uuid4(), settings, email="thinking.none@example.test")
    monkeypatch.setattr("app.api.auth.get_settings", lambda: settings)
    monkeypatch.setattr("app.services.genie_service.get_settings", lambda: settings)
    monkeypatch.setattr(
        "app.services.auth_service.get_supabase_customer_token_verifier",
        lambda _settings: verifier,
    )
    fake = _FakeGenaiClient([_make_interaction(steps=[], output_text="OK")])
    monkeypatch.setattr(genie_service, "_create_gemini_client", lambda _cfg: fake)
    res = client.post(
        "/api/genie/chat",
        headers=_auth_header(token),
        json={"message": "Find South Indian restaurants in Bengaluru"},
    )
    assert res.status_code == 200
    assert "thinking_level" not in fake.interactions.calls[0]["generation_config"]


def test_per_round_timeout_is_not_starved_and_turn_deadline_is_enforced(client, monkeypatch):
    token, _, settings = _setup_supabase_auth(monkeypatch, email="budget.test@example.test")
    cfg = settings.model_copy(
        update={
            "genie_request_timeout_seconds": 30.0,
            "genie_turn_timeout_seconds": 90.0,
        }
    )
    monkeypatch.setattr("app.services.genie_service.get_settings", lambda: cfg)

    # Simulate a fake clock advancing 16.5s during round 0.
    clock = {"now": 1000.0}
    monkeypatch.setattr(genie_service.time, "monotonic", lambda: clock["now"])

    class _ClockAdvancingInteractions:
        def __init__(self):
            self.timeouts: list[float] = []
            self._step = 0

        def create(self, **kwargs):
            self.timeouts.append(kwargs["timeout"])
            if self._step == 0:
                self._step += 1
                clock["now"] += 16.5
                return _make_interaction(
                    steps=[
                        {
                            "type": "function_call",
                            "id": "call-search",
                            "name": "search_restaurants",
                            "arguments": {"city": "Bengaluru", "cuisine": "South Indian"},
                        }
                    ]
                )
            clock["now"] += 15.0
            return _make_interaction(steps=[], output_text="Found restaurants!")

    fake = SimpleNamespace(interactions=_ClockAdvancingInteractions())
    monkeypatch.setattr(genie_service, "_create_gemini_client", lambda _cfg: fake)
    res = client.post(
        "/api/genie/chat",
        headers=_auth_header(token),
        json={"message": "Find South Indian restaurants in Bengaluru"},
    )
    assert res.status_code == 200
    # Round 1 gets its own full 30s per-round budget (NOT 13.5s left from a shared 30s timer).
    assert fake.interactions.timeouts == [30.0, 30.0]

    # When total turn ceiling is tighter than 2 rounds, round 1 raises DeadlineExhausted 504.
    tight_cfg = settings.model_copy(
        update={
            "genie_request_timeout_seconds": 30.0,
            "genie_turn_timeout_seconds": 15.0,
        }
    )
    monkeypatch.setattr("app.services.genie_service.get_settings", lambda: tight_cfg)
    clock["now"] = 2000.0
    fake_tight = SimpleNamespace(interactions=_ClockAdvancingInteractions())
    monkeypatch.setattr(genie_service, "_create_gemini_client", lambda _cfg: fake_tight)
    res_tight = client.post(
        "/api/genie/chat",
        headers=_auth_header(token),
        json={"message": "Find South Indian restaurants in Bengaluru"},
    )
    assert res_tight.status_code == 504
    tight_err = res_tight.json()["error"]
    assert tight_err["code"] == "AI_TIMEOUT"
    assert tight_err["details"]["timeout_kind"] == "DeadlineExhausted"
    assert tight_err["details"]["tools_called"] == ["search_restaurants"]
