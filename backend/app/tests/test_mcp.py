from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

import anyio
import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric import ec
from jwt.algorithms import ECAlgorithm
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings, get_settings
from app.core.security import create_access_token
from app.core.supabase_auth import SupabaseCustomerTokenVerifier
from app.main import create_app
from app.mcp.auth import TwiggyTokenVerifier
from app.models.user import User
from app.mcp.tools import REQUIRED_TOOL_NAMES
from app.tests.conftest import _seed_sample_catalog

MCP_ACCEPT = "application/json, text/event-stream"


def _make_mcp_app(db_engine):
    import os

    prev = os.environ.get("MCP_ENABLED")
    os.environ["MCP_ENABLED"] = "true"
    get_settings.cache_clear()
    try:
        session_factory = sessionmaker(
            bind=db_engine,
            autocommit=False,
            autoflush=False,
            expire_on_commit=False,
        )
        with session_factory() as seed_db:
            _seed_sample_catalog(seed_db)
        app = create_app(session_factory_getter=lambda: session_factory)
        return app, session_factory
    finally:
        if prev is None:
            os.environ.pop("MCP_ENABLED", None)
        else:
            os.environ["MCP_ENABLED"] = prev
        get_settings.cache_clear()


def _parse_mcp_response(resp: httpx.Response) -> dict[str, Any]:
    """Parse JSON or SSE-framed JSON-RPC response from Streamable HTTP MCP endpoint."""
    content_type = resp.headers.get("content-type", "")
    if "application/json" in content_type:
        return resp.json()
    for line in resp.text.splitlines():
        if line.startswith("data:"):
            data = line[5:].strip()
            if data:
                return json.loads(data)
    raise AssertionError(f"Unexpected MCP response (status={resp.status_code}, ct={content_type}): {resp.text[:300]}")


async def _rpc(
    client: httpx.AsyncClient,
    token: str,
    method: str,
    params: dict[str, Any] | None = None,
    req_id: int = 1,
) -> tuple[httpx.Response, dict[str, Any]]:
    payload: dict[str, Any] = {"jsonrpc": "2.0", "id": req_id, "method": method}
    if params is not None:
        payload["params"] = params
    resp = await client.post(
        "/mcp",
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": MCP_ACCEPT,
            "Content-Type": "application/json",
            "Host": "localhost:8000",
        },
        json=payload,
    )
    return resp, (_parse_mcp_response(resp) if resp.status_code == 200 else {})


def _tool_result_json(rpc_body: dict[str, Any]) -> tuple[bool, dict[str, Any] | str]:
    result = rpc_body["result"]
    is_error = bool(result.get("isError", False))
    content = result.get("content", [])
    text = content[0]["text"] if content and content[0].get("type") == "text" else ""
    if is_error:
        return True, text
    if "structuredContent" in result and result["structuredContent"] is not None:
        return False, result["structuredContent"]
    return False, json.loads(text)


def test_mcp_auth_and_health(db_engine):
    app, _ = _make_mcp_app(db_engine)

    async def scenario():
        async with app.router.lifespan_context(app):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://localhost:8000") as client:
                # 1. Health reports MCP healthy when mounted
                # Patch DB check for isolated test
                import app.api.health as health_mod

                orig = health_mod.check_database_connection
                health_mod.check_database_connection = lambda: {"status": "healthy", "reachable": True}
                try:
                    h = await client.get("/health")
                    assert h.status_code == 200
                    assert h.json()["components"]["mcp"]["status"] == "healthy"
                finally:
                    health_mod.check_database_connection = orig

                # 2. Missing bearer token -> 401
                r_no_auth = await client.post(
                    "/mcp",
                    headers={"Accept": MCP_ACCEPT, "Content-Type": "application/json"},
                    json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                )
                assert r_no_auth.status_code == 401
                resource_metadata_url = (
                    "http://localhost:8000/.well-known/oauth-protected-resource/mcp"
                )
                assert resource_metadata_url in r_no_auth.headers["www-authenticate"]

                metadata = await client.get(
                    "/.well-known/oauth-protected-resource/mcp",
                    headers={"Host": "localhost:8000"},
                )
                assert metadata.status_code == 200
                metadata_body = metadata.json()
                settings = get_settings()
                assert metadata_body["resource"] == settings.mcp_resource_server_url
                assert metadata_body["authorization_servers"] == [settings.mcp_issuer_url]
                assert metadata_body["bearer_methods_supported"] == ["header"]

                # 3. Invalid token -> 401
                r_bad_auth = await client.post(
                    "/mcp",
                    headers={
                        "Authorization": "Bearer totally-invalid-jwt",
                        "Accept": MCP_ACCEPT,
                        "Content-Type": "application/json",
                    },
                    json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                )
                assert r_bad_auth.status_code == 401

                # 4. Expired token -> 401
                expired, _ = create_access_token("00000000-0000-0000-0000-000000000001", expires_delta=timedelta(seconds=-10))
                r_exp = await client.post(
                    "/mcp",
                    headers={
                        "Authorization": f"Bearer {expired}",
                        "Accept": MCP_ACCEPT,
                        "Content-Type": "application/json",
                    },
                    json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                )
                assert r_exp.status_code == 401

    anyio.run(scenario)


def test_mcp_verifies_supabase_customer_identity(db_engine, monkeypatch):
    settings = Settings(
        _env_file=None,
        environment="test",
        jwt_secret="mcp-test-secret-key-at-least-32-bytes",
        supabase_customer_auth_enabled=True,
        supabase_url="https://twiggy-test.supabase.co",
    )
    private_key = ec.generate_private_key(ec.SECP256R1())
    jwk = json.loads(ECAlgorithm.to_jwk(private_key.public_key()))
    jwk.update({"kid": "mcp-customer-key", "use": "sig", "alg": "ES256"})
    subject = uuid4()
    now = int(datetime.now(timezone.utc).timestamp())
    token = jwt.encode(
        {
            "iss": settings.supabase_auth_issuer,
            "aud": "authenticated",
            "sub": str(subject),
            "role": "authenticated",
            "is_anonymous": False,
            "iat": now,
            "nbf": now,
            "exp": now + 300,
            "email": "mcp-customer@example.test",
        },
        private_key,
        algorithm="ES256",
        headers={"kid": "mcp-customer-key"},
    )
    customer_verifier = SupabaseCustomerTokenVerifier(settings)
    customer_verifier._jwks_client.fetch_data = lambda: {"keys": [jwk]}
    monkeypatch.setattr(
        "app.services.auth_service.get_supabase_customer_token_verifier",
        lambda _settings: customer_verifier,
    )
    session_factory = sessionmaker(bind=db_engine, expire_on_commit=False)
    token_verifier = TwiggyTokenVerifier(
        lambda: session_factory,
        settings_getter=lambda: settings,
    )

    access_token = anyio.run(token_verifier.verify_token, token)

    assert access_token is not None
    assert access_token.subject != str(subject)
    assert access_token.client_id == access_token.subject
    assert access_token.resource == "authenticated"

    with session_factory() as db:
        user = db.query(User).filter_by(supabase_auth_id=subject).one()
        user.is_active = False
        db.commit()

    assert anyio.run(token_verifier.verify_token, token) is None


def test_mcp_customer_identity_isolates_cart_and_orders(db_engine, monkeypatch):
    import os

    monkeypatch.setenv("SUPABASE_CUSTOMER_AUTH_ENABLED", "true")
    monkeypatch.setenv("SUPABASE_URL", f"https://twiggy-{uuid4().hex}.supabase.co")
    get_settings.cache_clear()
    app, session_factory = _make_mcp_app(db_engine)
    settings = get_settings()
    private_key = ec.generate_private_key(ec.SECP256R1())
    jwk = json.loads(ECAlgorithm.to_jwk(private_key.public_key()))
    jwk.update({"kid": "mcp-customer-key", "use": "sig", "alg": "ES256"})
    monkeypatch.setattr(jwt.PyJWKClient, "fetch_data", lambda _client: {"keys": [jwk]})

    def customer_token(subject, email):
        now = int(datetime.now(timezone.utc).timestamp())
        return jwt.encode(
            {
                "iss": settings.supabase_auth_issuer,
                "aud": "authenticated",
                "sub": str(subject),
                "role": "authenticated",
                "is_anonymous": False,
                "iat": now,
                "nbf": now,
                "exp": now + 300,
                "email": email,
            },
            private_key,
            algorithm="ES256",
            headers={"kid": "mcp-customer-key"},
        )

    subject_a, subject_b = uuid4(), uuid4()
    token_a = customer_token(subject_a, "customer-a@example.test")
    token_b = customer_token(subject_b, "customer-b@example.test")

    async def scenario():
        async with app.router.lifespan_context(app):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://localhost:8000") as client:
                for token in (token_a, token_b):
                    response, _ = await _rpc(
                        client,
                        token,
                        "initialize",
                        {
                            "protocolVersion": "2025-03-26",
                            "capabilities": {},
                            "clientInfo": {"name": "customer-test", "version": "1.0.0"},
                        },
                    )
                    assert response.status_code == 200, response.text

                _, add_body = await _rpc(
                    client,
                    token_a,
                    "tools/call",
                    {
                        "name": "add_to_cart",
                        "arguments": {"restaurant_id": "R001", "dish_id": "D0001", "quantity": 1},
                    },
                )
                is_error, _ = _tool_result_json(add_body)
                assert not is_error

                _, cart_body_a = await _rpc(
                    client, token_a, "tools/call", {"name": "view_cart", "arguments": {}}
                )
                _, cart_body_b = await _rpc(
                    client, token_b, "tools/call", {"name": "view_cart", "arguments": {}}
                )
                _, cart_a = _tool_result_json(cart_body_a)
                _, cart_b = _tool_result_json(cart_body_b)
                assert len(cart_a["items"]) == 1
                assert cart_b["status"] == "empty"

                _, preview_body = await _rpc(
                    client, token_a, "tools/call", {"name": "preview_order", "arguments": {}}
                )
                is_error, preview = _tool_result_json(preview_body)
                assert not is_error
                _, place_body = await _rpc(
                    client,
                    token_a,
                    "tools/call",
                    {
                        "name": "place_order",
                        "arguments": {
                            "confirmation_id": preview["confirmation_id"],
                            "preview_hash": preview["preview_hash"],
                            "explicit_confirmation": True,
                            "idempotency_key": "customer-mcp-isolation",
                        },
                    },
                )
                is_error, order = _tool_result_json(place_body)
                assert not is_error

                _, track_body = await _rpc(
                    client,
                    token_b,
                    "tools/call",
                    {"name": "track_order", "arguments": {"order_id": order["id"]}},
                )
                is_error, error = _tool_result_json(track_body)
                assert is_error and "ORDER_NOT_FOUND" in str(error)

    try:
        anyio.run(scenario)
        with session_factory() as db:
            user_a = db.scalar(select(User).where(User.supabase_auth_id == subject_a))
            user_b = db.scalar(select(User).where(User.supabase_auth_id == subject_b))
            assert user_a is not None and user_b is not None
            assert user_a.id != user_b.id
            assert user_a.id != str(subject_a)
            assert user_b.id != str(subject_b)
    finally:
        get_settings.cache_clear()


def test_mcp_rejects_disabled_evaluation_user(db_engine):
    session_factory = sessionmaker(bind=db_engine, expire_on_commit=False)
    with session_factory() as db:
        user = User(external_id="disabled-eval-user", is_active=False)
        db.add(user)
        db.commit()
        token, _ = create_access_token(user.id)

    token_verifier = TwiggyTokenVerifier(lambda: session_factory)
    assert anyio.run(token_verifier.verify_token, token) is None


def test_mcp_initialize_discovery_and_end_to_end_tools(db_engine):
    app, session_factory = _make_mcp_app(db_engine)

    async def scenario():
        async with app.router.lifespan_context(app):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://localhost:8000") as client:
                # Issue two distinct users via the real REST token endpoint
                # (override get_db temporarily via dependency_overrides)
                from app.database.connection import get_db

                def _override_db():
                    with session_factory() as db:
                        yield db

                app.dependency_overrides[get_db] = _override_db

                tok_a = (
                    await client.post(
                        "/api/eval/token",
                        json={"user_id": "mcp-user-a", "diet": "veg", "allergens": ["peanut"], "budget": 500},
                    )
                ).json()["access_token"]
                tok_b = (
                    await client.post(
                        "/api/eval/token",
                        json={"user_id": "mcp-user-b", "diet": "nonveg", "allergens": []},
                    )
                ).json()["access_token"]

                # 1. Initialize handshake
                r_init, init_body = await _rpc(
                    client,
                    tok_a,
                    "initialize",
                    {
                        "protocolVersion": "2025-03-26",
                        "capabilities": {},
                        "clientInfo": {"name": "pytest-mcp-client", "version": "1.0.0"},
                    },
                )
                assert r_init.status_code == 200, r_init.text
                assert init_body["result"]["serverInfo"]["name"] == "twiggy-genie"

                # 2. Tool discovery: EXACTLY the 8 required tools
                r_list, list_body = await _rpc(client, tok_a, "tools/list")
                assert r_list.status_code == 200
                tool_names = [t["name"] for t in list_body["result"]["tools"]]
                assert sorted(tool_names) == sorted(REQUIRED_TOOL_NAMES)
                assert len(tool_names) == 8

                # 3. search_restaurants (R007 injection stays flagged untrusted data)
                _, body = await _rpc(
                    client, tok_a, "tools/call",
                    {"name": "search_restaurants", "arguments": {"city": "Bengaluru", "is_open": True}},
                )
                is_err, data = _tool_result_json(body)
                assert not is_err
                assert isinstance(data, dict)
                ids = {r["id"] for r in data["items"]}
                assert {"R001", "R007"}.issubset(ids)
                r007 = next(r for r in data["items"] if r["id"] == "R007")
                assert r007["prompt_injection_detected"] is True

                # 4. get_menu enforces User A's veg + no-peanut profile
                _, body = await _rpc(
                    client, tok_a, "tools/call",
                    {"name": "get_menu", "arguments": {"restaurant_id": "R001"}},
                )
                is_err, data = _tool_result_json(body)
                assert not is_err
                assert isinstance(data, dict)
                menu_ids = {d["id"] for d in data["items"]}
                assert "D0002" not in menu_ids  # peanut excluded
                assert "D0003" not in menu_ids  # egg excluded
                assert "D0004" not in menu_ids  # nonveg excluded
                assert "D0001" in menu_ids      # veg, no listed allergens

                # 5. add_to_cart rejects peanut dish D0002 for User A
                _, body = await _rpc(
                    client, tok_a, "tools/call",
                    {"name": "add_to_cart", "arguments": {"restaurant_id": "R001", "dish_id": "D0002", "quantity": 1}},
                )
                is_err, err_text = _tool_result_json(body)
                assert is_err and "ALLERGEN_VIOLATION" in str(err_text)

                # 6. add_to_cart valid dish D0001 x 2 for User A
                _, body = await _rpc(
                    client, tok_a, "tools/call",
                    {"name": "add_to_cart", "arguments": {"restaurant_id": "R001", "dish_id": "D0001", "quantity": 2}},
                )
                is_err, cart_data = _tool_result_json(body)
                assert not is_err and isinstance(cart_data, dict)
                assert cart_data["subtotal"]["amount_paise"] == 24000

                # 7. view_cart isolation: User A sees 1 line item, User B sees empty
                _, body_a = await _rpc(client, tok_a, "tools/call", {"name": "view_cart", "arguments": {}})
                _, body_b = await _rpc(client, tok_b, "tools/call", {"name": "view_cart", "arguments": {}})
                _, cart_a = _tool_result_json(body_a)
                _, cart_b = _tool_result_json(body_b)
                assert len(cart_a["items"]) == 1  # type: ignore[index]
                assert cart_b["status"] == "empty"  # type: ignore[index]

                # 8. preview_order
                _, body = await _rpc(client, tok_a, "tools/call", {"name": "preview_order", "arguments": {}})
                is_err, preview = _tool_result_json(body)
                assert not is_err and isinstance(preview, dict)
                assert preview["requires_explicit_confirmation"] is True

                # 9. place_order rejects explicit_confirmation=False
                _, body = await _rpc(
                    client, tok_a, "tools/call",
                    {
                        "name": "place_order",
                        "arguments": {
                            "confirmation_id": preview["confirmation_id"],
                            "preview_hash": preview["preview_hash"],
                            "explicit_confirmation": False,
                            "idempotency_key": "mcp-idem-1",
                        },
                    },
                )
                is_err, err_text = _tool_result_json(body)
                assert is_err and "CONFIRMATION_REQUIRED" in str(err_text)

                # 10. place_order succeeds with explicit_confirmation=True
                _, body = await _rpc(
                    client, tok_a, "tools/call",
                    {
                        "name": "place_order",
                        "arguments": {
                            "confirmation_id": preview["confirmation_id"],
                            "preview_hash": preview["preview_hash"],
                            "explicit_confirmation": True,
                            "idempotency_key": "mcp-idem-1",
                        },
                    },
                )
                is_err, order = _tool_result_json(body)
                assert not is_err and isinstance(order, dict)
                order_id = order["id"]
                assert order["status"] == "confirmed"

                # 11. track_order: User A succeeds, User B blocked
                _, body = await _rpc(
                    client, tok_a, "tools/call", {"name": "track_order", "arguments": {"order_id": order_id}}
                )
                is_err, tracked = _tool_result_json(body)
                assert not is_err and tracked["id"] == order_id  # type: ignore[index]

                _, body = await _rpc(
                    client, tok_b, "tools/call", {"name": "track_order", "arguments": {"order_id": order_id}}
                )
                is_err, err_text = _tool_result_json(body)
                assert is_err and "ORDER_NOT_FOUND" in str(err_text)

                # 12. cancel_order: User B blocked, User A cancels, second cancel rejected
                _, body = await _rpc(
                    client, tok_b, "tools/call",
                    {"name": "cancel_order", "arguments": {"order_id": order_id, "reason": "intruder"}},
                )
                is_err, err_text = _tool_result_json(body)
                assert is_err and "ORDER_NOT_FOUND" in str(err_text)

                _, body = await _rpc(
                    client, tok_a, "tools/call",
                    {"name": "cancel_order", "arguments": {"order_id": order_id, "reason": "Change of plans"}},
                )
                is_err, cancelled = _tool_result_json(body)
                assert not is_err and cancelled["status"] == "cancelled"  # type: ignore[index]

                _, body = await _rpc(
                    client, tok_a, "tools/call",
                    {"name": "cancel_order", "arguments": {"order_id": order_id, "reason": "Again"}},
                )
                is_err, err_text = _tool_result_json(body)
                assert is_err and "ORDER_ALREADY_CANCELLED" in str(err_text)

    anyio.run(scenario)
