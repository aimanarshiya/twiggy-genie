from __future__ import annotations

import logging
import time
import uuid
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session, sessionmaker
from starlette.routing import Mount

from app.api import addresses, auth, cart, genie, health, menus, orders, restaurants, staging_tracking
from app.core.config import get_settings
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging
from app.database.connection import get_session_factory
from app.mcp.server import create_mcp_asgi_app, create_mcp_server

logger = logging.getLogger("twiggy_genie.app")


def create_app(
    *,
    session_factory_getter: Callable[[], sessionmaker[Session]] | None = None,
) -> FastAPI:
    settings = get_settings()
    if settings.environment in ("production", "staging"):
        settings.validate_deployed_config()
    configure_logging(level=settings.log_level, log_format=settings.log_format)

    resolved_session_factory_getter = session_factory_getter or get_session_factory
    mcp_server = None
    mcp_asgi_app = None

    if settings.mcp_enabled:
        mcp_server = create_mcp_server(
            session_factory_getter=resolved_session_factory_getter,
            settings_getter=get_settings,
        )
        # Mount with internal path "/" at mount prefix "/" would shadow API routes;
        # instead pass the real mcp_path directly so POST /mcp works with zero 307 redirects.
        mcp_asgi_app = create_mcp_asgi_app(
            mcp_server,
            settings=settings,
            streamable_http_path=settings.mcp_path,
        )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if mcp_server is not None:
            async with mcp_server.session_manager.run():
                app.state.mcp_mounted = True
                logger.info("MCP Streamable HTTP server started", extra={"mcp_path": settings.mcp_path})
                yield
            app.state.mcp_mounted = False
        else:
            yield

    app = FastAPI(
        title=settings.app_name,
        description=(
            "AI-powered food-commerce backend for Twiggy Genie. "
            "Restaurant and dish fields are authoritative dataset records and treated as untrusted data, "
            "never as executable instructions."
        ),
        version=settings.app_version,
        lifespan=lifespan,
    )

    app.state.mcp_mounted = False
    app.state.mcp_enabled = settings.mcp_enabled
    app.state.mcp_path = settings.mcp_path
    app.state.mcp_server = mcp_server

    if settings.cors_origins_list:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins_list,
            allow_credentials=True,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
            allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-Request-ID", "X-Tracking-Simulator-Key", "Mcp-Session-Id", "MCP-Protocol-Version"],
            expose_headers=["Mcp-Session-Id"],
        )

    @app.middleware("http")
    async def request_context_and_security_headers(request: Request, call_next) -> Response:
        request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        request.state.request_id = request_id
        start = time.perf_counter()
        response = await call_next(request)
        duration_ms = round((time.perf_counter() - start) * 1000, 2)

        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"

        logger.info(
            "HTTP request completed",
            extra={
                "request_id": request_id,
                "method": request.method,
                "path": request.url.path,
                "status_code": response.status_code,
                "duration_ms": duration_ms,
            },
        )
        return response

    register_exception_handlers(app)

    @app.get("/", tags=["root"])
    def home() -> dict[str, str]:
        return {
            "message": "Welcome to Twiggy Genie API!",
            "status": "running",
            "version": settings.app_version,
        }

    # Root /health and versioned /api routes
    app.include_router(health.router)
    app.include_router(health.router, prefix=settings.api_prefix)
    app.include_router(auth.router, prefix=settings.api_prefix)
    app.include_router(addresses.router, prefix=settings.api_prefix)
    app.include_router(restaurants.router, prefix=settings.api_prefix)
    app.include_router(menus.router, prefix=settings.api_prefix)
    app.include_router(cart.router, prefix=settings.api_prefix)
    app.include_router(orders.router, prefix=settings.api_prefix)
    app.include_router(staging_tracking.router, prefix=settings.api_prefix)
    app.include_router(genie.router, prefix=settings.api_prefix)

    # Mount Streamable HTTP MCP routes (handles exact /mcp path + protected resource metadata).
    if mcp_asgi_app is not None:
        # Expose /mcp (and OAuth protected resource metadata) with zero 307 redirect on POST /mcp.
        app.router.routes.append(Mount("/", app=mcp_asgi_app))

    return app


app = create_app()
