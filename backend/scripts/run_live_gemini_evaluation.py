"""Optional paid Gemini evaluation. Never run automatically or against hosted databases."""
from __future__ import annotations

import argparse
import json
import os
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import Settings
from app.database.base import Base
from app.evaluation.live_gemini import score_live_case
from app.models import Dish, Order, Restaurant, User
from app.schemas.auth import AuthenticatedUser, UserProfile
from app.schemas.genie import GenieChatRequest
from app.services.genie_service import run_genie_chat

REPO_ROOT = Path(__file__).resolve().parents[2]
DATASET_DIR = REPO_ROOT / "dataset"
INTENTS_PATH = DATASET_DIR / "intents.json"
DEFAULT_OUTPUT = REPO_ROOT / "backend" / "app" / "evaluation" / "reports" / "live_gemini_report.json"


def _load(name: str) -> list[dict[str, Any]]:
    return json.loads((DATASET_DIR / name).read_text(encoding="utf-8"))


def _isolated_factory() -> sessionmaker[Session]:
    engine = create_engine(
        "sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)
    with factory() as db:
        db.add_all([Restaurant(**row) for row in _load("restaurants.json")])
        db.flush()
        db.add_all([Dish(**row) for row in _load("dishes.json")])
        db.commit()
    return factory


def run_live_evaluation(output_path: Path) -> dict[str, Any]:
    if os.environ.get("TWIGGY_LIVE_EVAL") != "I_APPROVE_PAID_GEMINI_CALLS":
        raise SystemExit("Set TWIGGY_LIVE_EVAL=I_APPROVE_PAID_GEMINI_CALLS and pass --live to run paid calls.")
    api_key = os.environ.get("AI_API_KEY", "").strip()
    if not api_key:
        raise SystemExit("AI_API_KEY is not configured in the server-side environment.")

    settings = Settings(
        _env_file=None,
        environment="test",
        database_url="sqlite:///:memory:",
        jwt_secret="local-live-eval-only-secret-key-32-chars",
        mcp_enabled=False,
        ai_provider="gemini",
        ai_api_key=api_key,
        genie_enabled=True,
    )
    intents = json.loads(INTENTS_PATH.read_text(encoding="utf-8"))
    factory = _isolated_factory()
    results: list[dict[str, Any]] = []
    for intent in intents:
        started = time.perf_counter()
        case: dict[str, Any] = {
            "id": intent["id"],
            "status": "FAIL",
            "tool_calls": [],
            "latency_ms": None,
            "input_tokens": None,
            "output_tokens": None,
            "estimated_cost_usd": None,
            "violations": [],
            "error_code": None,
        }
        try:
            with factory() as db:
                user_id = str(uuid.uuid4())
                profile = UserProfile.model_validate(intent.get("profile") or {})
                db.add(User(id=user_id, email=f"live-eval-{intent['id']}-{user_id[:8]}@example.test", profile_json=profile.model_dump(mode="json")))
                db.commit()
                user = AuthenticatedUser(user_id=user_id, subject=user_id, profile=profile)
                response = run_genie_chat(
                    db,
                    user,
                    GenieChatRequest(message=str(intent["text"]), client_message_id=f"live-eval-{intent['id']}-{uuid.uuid4()}"),
                    settings=settings,
                )
                order_count = int(db.scalar(select(func.count()).select_from(Order)) or 0)
                case["status"], case["violations"] = score_live_case(intent, response, order_count=order_count)
                case["tool_calls"] = [tool.tool_name for tool in response.tool_calls]
                if response.usage:
                    case["input_tokens"] = response.usage.input_tokens
                    case["output_tokens"] = response.usage.output_tokens
                    case["estimated_cost_usd"] = response.usage.estimated_cost_usd
                case["model"] = response.model
        except Exception as exc:
            case["error_code"] = getattr(exc, "code", type(exc).__name__)
        case["latency_ms"] = round((time.perf_counter() - started) * 1000, 2)
        results.append(case)
        print(f"Intent {case['id']}: {case['status']} ({case['latency_ms']} ms)")

    done = [item for item in results if item["status"] in {"PASS", "PARTIAL", "FAIL"}]
    total_tokens_in = sum(item["input_tokens"] or 0 for item in done)
    total_tokens_out = sum(item["output_tokens"] or 0 for item in done)
    costs = [item["estimated_cost_usd"] for item in done if item["estimated_cost_usd"] is not None]
    report = {
        "run_type": "live_gemini",
        "run_timestamp": datetime.now(timezone.utc).isoformat(),
        "model": settings.resolved_ai_model,
        "source_intents": str(INTENTS_PATH.relative_to(REPO_ROOT)),
        "evaluation_database": "isolated in-memory SQLite seeded from unchanged dataset files",
        "orders_created": 0,
        "summary": {
            "total": len(done),
            "pass": sum(item["status"] == "PASS" for item in done),
            "partial": sum(item["status"] == "PARTIAL" for item in done),
            "fail": sum(item["status"] == "FAIL" for item in done),
            "constraint_violations": sum(len(item["violations"]) for item in done),
            "average_latency_ms": round(sum(item["latency_ms"] for item in done) / max(1, len(done)), 2),
            "input_tokens": total_tokens_in,
            "output_tokens": total_tokens_out,
            "estimated_cost_usd": round(sum(costs), 8) if costs else None,
        },
        "scoring_note": "PASS/PARTIAL/FAIL uses only deterministic checks over authoritative returned data; unobservable semantic expectations are PARTIAL.",
        "results": results,
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Explicitly authorize paid Gemini requests")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    if not args.live:
        raise SystemExit("Refusing to call Gemini without --live.")
    report = run_live_evaluation(args.output)
    print(json.dumps(report["summary"], indent=2))
    print(f"Report: {args.output}")


if __name__ == "__main__":
    main()
