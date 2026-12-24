from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken, TokenVerifier
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings
from app.core.errors import AppError, AuthenticationError
from app.core.security import decode_access_token
from app.schemas.auth import AuthenticatedUser
from app.services.auth_service import (
    authenticate_bearer_token,
    authenticate_supabase_customer_token,
    uses_supabase_customer_token,
)

logger = logging.getLogger("twiggy_genie.mcp.auth")

SessionFactoryGetter = Callable[[], sessionmaker[Session]]


class TwiggyTokenVerifier(TokenVerifier):
    """MCP TokenVerifier validating evaluation or Supabase tokens and backing User records."""

    def __init__(
        self,
        session_factory_getter: SessionFactoryGetter,
        *,
        settings_getter: Callable[[], Settings] = get_settings,
    ) -> None:
        self._get_session_factory = session_factory_getter
        self._get_settings = settings_getter

    async def verify_token(self, token: str) -> AccessToken | None:
        settings = self._get_settings()
        if uses_supabase_customer_token(token, settings=settings):
            factory = self._get_session_factory()
            try:
                with factory() as db:
                    identity, auth_user = authenticate_supabase_customer_token(
                        db,
                        token,
                        settings=settings,
                    )
            except AppError as exc:
                logger.info("MCP customer bearer token rejected", extra={"code": exc.code})
                return None
            return AccessToken(
                token=token,
                client_id=auth_user.user_id,
                scopes=[],
                expires_at=int(identity.expires_at.timestamp()),
                resource=identity.audience,
                subject=auth_user.subject,
                claims={
                    "iss": identity.issuer,
                    "aud": identity.audience,
                    "role": identity.role,
                    "profile": auth_user.profile.model_dump(by_alias=False),
                },
            )

        try:
            claims = decode_access_token(token, settings=settings)
        except AuthenticationError as exc:
            logger.info("MCP bearer token rejected", extra={"code": exc.code})
            return None
        except Exception as exc:
            logger.warning("MCP token verification error", extra={"error_type": type(exc).__name__})
            return None

        factory = self._get_session_factory()
        with factory() as db:
            try:
                auth_user = authenticate_bearer_token(db, token, settings=settings)
            except AppError as exc:
                logger.info("MCP user resolution rejected", extra={"code": exc.code})
                return None

        exp = claims.get("exp")
        expires_at = int(exp) if isinstance(exp, (int, float)) else None
        aud = claims.get("aud")
        resource = aud if isinstance(aud, str) else None

        return AccessToken(
            token=token,
            client_id=auth_user.user_id,
            scopes=[],
            expires_at=expires_at,
            resource=resource,
            subject=auth_user.subject,
            claims={
                "iss": claims.get("iss"),
                "aud": claims.get("aud"),
                "profile": auth_user.profile.model_dump(by_alias=False),
            },
        )


def resolve_mcp_user(
    session_factory_getter: SessionFactoryGetter,
    *,
    settings_getter: Callable[[], Settings] = get_settings,
) -> AuthenticatedUser:
    """Resolve the authenticated user for the current MCP tool call from verified bearer context."""
    access_token = get_access_token()
    if access_token is None or not access_token.token:
        raise AuthenticationError("Authenticated bearer token is required.", code="TOKEN_MISSING")

    factory = session_factory_getter()
    with factory() as db:
        return authenticate_bearer_token(db, access_token.token, settings=settings_getter())


def build_safe_error_message(code: str, message: str, details: dict[str, Any] | None = None) -> str:
    """Format an AppError concisely and safely for MCP ToolError output."""
    if details:
        safe_keys = [
            "restaurant_id",
            "dish_id",
            "current_restaurant_id",
            "requested_restaurant_id",
            "allergen_data_status",
            "current_status",
            "threshold_paise",
            "total_paise",
        ]
        subset = {k: details[k] for k in safe_keys if k in details}
        if subset:
            return f"[{code}] {message} ({subset})"
    return f"[{code}] {message}"
