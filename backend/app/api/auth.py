from __future__ import annotations

from fastapi import APIRouter, Depends, Header
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.connection import get_db
from app.schemas.auth import AuthenticatedUser, EvalTokenRequest, EvalTokenResponse
from app.services.auth_service import (
    authenticate_bearer_token,
    issue_eval_token,
    parse_authorization_header,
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
