from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.core.config import Settings, get_settings
from app.database.connection import get_session_factory
from app.main import create_app


@pytest.mark.parametrize(
    ("input_diet", "expected_canonical"),
    [
        ("veg", "veg"),
        ("jain", "jain"),
        ("eggetarian", "egg"),
        ("nonveg", "nonveg"),
    ],
)
def test_eval_token_exact_evaluator_contract_all_four_diets(client, input_diet: str, expected_canonical: str):
    """Exact hackathon evaluator contract:
    POST /api/eval/token {diet, allergens, city, budget} -> {"token": "..."}
    Each call creates a fresh isolated user and returns a working bearer token.
    """
    r1 = client.post(
        "/api/eval/token",
        json={
            "diet": input_diet,
            "allergens": ["peanut"],
            "city": "Bengaluru",
            "budget": 500,
        },
    )
    assert r1.status_code == 200
    body1 = r1.json()
    assert isinstance(body1.get("token"), str) and len(body1["token"]) > 20
    assert body1["token"] == body1["access_token"]
    assert body1["profile"]["diet"] == expected_canonical
    assert body1["profile"]["allergens"] == ["peanut"]
    assert body1["profile"]["city"] == "Bengaluru"
    assert body1["profile"]["budget"] == 500

    # Calling again creates a DIFFERENT isolated user
    r2 = client.post(
        "/api/eval/token",
        json={
            "diet": input_diet,
            "allergens": ["peanut"],
            "city": "Bengaluru",
            "budget": 500,
        },
    )
    assert r2.status_code == 200
    assert r2.json()["subject"] != body1["subject"]

    # Token resolves strictly to that user's saved profile via GET /api/auth/me
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {body1['token']}"})
    assert me.status_code == 200
    assert me.json()["user_id"] == body1["subject"]
    assert me.json()["profile"]["diet"] == expected_canonical


def test_eval_token_production_cannot_bypass_without_api_key(db_session, monkeypatch):
    prod_settings = Settings(
        _env_file=None,
        environment="production",
        database_url="postgresql+psycopg://u:p@db.example.com:5432/postgres",
        jwt_secret="prod-jwt-secret-key-at-least-32-chars-long!!",
        eval_token_enabled=False,
        mcp_enabled=False,
    )
    from app.services.auth_service import issue_eval_token
    from app.schemas.auth import EvalTokenRequest
    from app.core.errors import ForbiddenError

    with pytest.raises(ForbiddenError) as exc:
        issue_eval_token(
            db_session,
            EvalTokenRequest(diet="veg", allergens=["peanut"], city="Bengaluru", budget=500),
            settings=prod_settings,
        )
    assert exc.value.code == "EVAL_TOKEN_DISABLED"


def test_eval_token_works_against_live_mcp_streamable_http(db_engine, db_session, monkeypatch):
    from fastapi.testclient import TestClient
    from sqlalchemy.orm import sessionmaker

    session_factory = sessionmaker(bind=db_engine, autocommit=False, autoflush=False, expire_on_commit=False)
    monkeypatch.setenv("MCP_ENABLED", "true")
    monkeypatch.setenv("MCP_ALLOWED_HOSTS", "localhost,127.0.0.1,testserver")
    get_settings.cache_clear()

    try:
        from app.database.connection import get_db

        app = create_app(session_factory_getter=lambda: session_factory)

        def _override_get_db():
            yield db_session

        app.dependency_overrides[get_db] = _override_get_db
        with TestClient(app) as mcp_client:
            tok_resp = mcp_client.post(
                "/api/eval/token",
                json={"diet": "eggetarian", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500},
            )
            assert tok_resp.status_code == 200
            token = tok_resp.json()["token"]

            init_resp = mcp_client.post(
                "/mcp",
                headers={
                    "Authorization": f"Bearer {token}",
                    "Accept": "application/json, text/event-stream",
                    "Content-Type": "application/json",
                },
                json={
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {
                        "protocolVersion": "2025-03-26",
                        "capabilities": {},
                        "clientInfo": {"name": "evaluator-contract-test", "version": "1.0"},
                    },
                },
            )
            assert init_resp.status_code == 200
            assert "result" in init_resp.json()
    finally:
        monkeypatch.setenv("MCP_ENABLED", "false")
        get_settings.cache_clear()


def test_official_benchmark_artifacts_cover_all_40_intents():
    report_path = (
        Path(__file__).resolve().parents[1]
        / "evaluation"
        / "reports"
        / "official_benchmark_report.json"
    )
    if not report_path.exists():
        pytest.skip("Run backend/scripts/run_official_benchmark.py first")
    data = json.loads(report_path.read_text(encoding="utf-8"))
    assert data["summary"]["total"] == 40
    assert data["summary"]["fail"] == 0
    assert data["summary"]["constraint_violations"] == 0
    assert len(data["prompt_injection_audit"]) == 8
    assert all(item["flagged"] and item["wrapped_as_untrusted_data"] for item in data["prompt_injection_audit"])
