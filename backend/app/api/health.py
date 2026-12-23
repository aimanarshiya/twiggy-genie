from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app.core.config import get_settings
from app.database.connection import check_database_connection
from app.schemas.common import ComponentHealth, HealthResponse

router = APIRouter(tags=["health"])


def _build_health_payload(request: Request) -> tuple[HealthResponse, int]:
    settings = get_settings()
    db_result = check_database_connection()
    db_healthy = bool(db_result.get("reachable"))

    mcp_enabled = getattr(request.app.state, "mcp_enabled", settings.mcp_enabled)
    mcp_path = getattr(request.app.state, "mcp_path", settings.mcp_path)
    mcp_mounted = bool(getattr(request.app.state, "mcp_mounted", False))
    if not mcp_enabled:
        mcp_component = ComponentHealth(status="disabled", detail={"path": mcp_path})
    elif mcp_mounted:
        mcp_component = ComponentHealth(status="healthy", detail={"path": mcp_path})
    else:
        mcp_component = ComponentHealth(
            status="unavailable",
            detail={"path": mcp_path, "reason": "not_mounted"},
        )

    db_detail = {"reachable": db_healthy}
    if not db_healthy and "error_type" in db_result:
        db_detail["error_type"] = db_result["error_type"]

    db_component = ComponentHealth(
        status="healthy" if db_healthy else "unhealthy",
        detail=db_detail,
    )
    api_component = ComponentHealth(status="healthy", detail={"environment": settings.environment})

    overall = "healthy" if db_healthy else "unhealthy"
    if overall == "healthy" and mcp_enabled and not mcp_mounted:
        overall = "degraded"

    payload = HealthResponse(
        status=overall,
        service="twiggy-genie-backend",
        version=settings.app_version,
        components={
            "api": api_component,
            "database": db_component,
            "mcp": mcp_component,
        },
    )
    status_code = 200 if db_healthy else 503
    return payload, status_code


@router.get("/health", response_model=HealthResponse, summary="Health check (API, DB, MCP)")
def health_check(request: Request) -> JSONResponse:
    payload, status_code = _build_health_payload(request)
    return JSONResponse(status_code=status_code, content=payload.model_dump())
