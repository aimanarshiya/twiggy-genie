from __future__ import annotations

from fastapi import APIRouter, Depends, Header
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AuthenticationError
from app.database.connection import get_db
from app.schemas.auth import (
    AuthenticatedUser,
    EvalTokenRequest,
    EvalTokenResponse,
    ProfileUpdateRequest,
)
from app.services.auth_service import (
    authenticate_bearer_token,
    authenticate_supabase_customer_token,
    issue_eval_token,
    parse_authorization_header,
    update_user_profile,
)

router = APIRouter(tags=["auth"])


def get_current_user(
    authorization: str | None = Header(default=None, alias="Authorization"),
    db: Session = Depends(get_db),
) -> AuthenticatedUser:
    """FastAPI dependency enforcing valid Bearer JWT authentication."""
    token = parse_authorization_header(authorization)
    return authenticate_bearer_token(db, token, settings=get_settings())


def get_optional_current_user(
    authorization: str | None = Header(default=None, alias="Authorization"),
    db: Session = Depends(get_db),
) -> AuthenticatedUser | None:
    """FastAPI dependency resolving the current user only when an Authorization header is provided."""
    if not authorization:
        return None
    token = parse_authorization_header(authorization)
    return authenticate_bearer_token(db, token, settings=get_settings())


@router.post(
    "/eval/token",
    response_model=EvalTokenResponse,
    summary="Issue a signed bearer token scoped to an evaluation user profile",
)
def create_eval_token(
    payload: EvalTokenRequest,
    x_eval_api_key: str | None = Header(default=None, alias="X-Eval-Api-Key"),
    db: Session = Depends(get_db),
) -> EvalTokenResponse:
    return issue_eval_token(db, payload, eval_api_key=x_eval_api_key)


@router.get(
    "/auth/me",
    response_model=AuthenticatedUser,
    summary="Return the authenticated user identity and validated preference profile",
)
def get_me(
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> AuthenticatedUser:
    return current_user


def get_current_supabase_customer(
    authorization: str | None = Header(default=None, alias="Authorization"),
    db: Session = Depends(get_db),
) -> AuthenticatedUser:
    """FastAPI dependency accepting only verified Supabase customer bearer tokens."""
    token = parse_authorization_header(authorization)
    settings = get_settings()
    if not settings.supabase_customer_auth_enabled:
        raise AuthenticationError(
            "Supabase customer authentication is required for this endpoint.",
            code="CUSTOMER_AUTH_REQUIRED",
        )
    _, authenticated_user = authenticate_supabase_customer_token(
        db,
        token,
        settings=settings,
    )
    return authenticated_user


@router.patch(
    "/auth/me",
    response_model=AuthenticatedUser,
    summary="Partially update the authenticated customer preference profile",
)
def patch_me(
    payload: ProfileUpdateRequest,
    current_user: AuthenticatedUser = Depends(get_current_supabase_customer),
    db: Session = Depends(get_db),
) -> AuthenticatedUser:
    return update_user_profile(db, current_user, payload)
