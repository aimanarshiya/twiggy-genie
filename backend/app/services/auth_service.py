from __future__ import annotations

import hmac
import uuid

import jwt
from pydantic import SecretStr, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import AuthenticationError, ConflictError, ForbiddenError, ValidationAppError
from app.core.security import create_access_token, decode_access_token
from app.core.supabase_auth import (
    SUPABASE_CUSTOMER_ALGORITHMS,
    SupabaseCustomerIdentity,
    SupabaseTokenVerificationError,
    get_supabase_customer_token_verifier,
)
from app.models.user import User
from app.schemas.auth import (
    AuthenticatedUser,
    EvalTokenRequest,
    EvalTokenResponse,
    ProfileUpdateRequest,
    UserProfile,
)
from app.services.supabase_user_service import resolve_supabase_user


def verify_eval_api_key(
    provided_key: str | None,
    *,
    settings: Settings | None = None,
) -> bool:
    """Authorize privileged eval-token operations using constant-time key comparison.

    Returns:
      - True if a configured EVAL_TOKEN_API_KEY matches `provided_key`.
      - False if no EVAL_TOKEN_API_KEY is configured (non-production local/eval mode).
    Raises:
      - AuthenticationError if EVAL_TOKEN_API_KEY IS configured and the caller's key is missing/invalid.
    """
    cfg = settings or get_settings()
    configured_key = cfg.eval_token_api_key
    if isinstance(configured_key, SecretStr):
        configured_key = configured_key.get_secret_value()
    if not configured_key:
        if cfg.environment == "production":
            raise ForbiddenError(
                "Evaluation token issuance is not configured for production.",
                code="EVAL_TOKEN_DISABLED",
            )
        return False

    if not provided_key or not hmac.compare_digest(provided_key.strip(), configured_key):
        raise AuthenticationError(
            "Valid X-Eval-Api-Key header is required for evaluation token issuance.",
            code="EVAL_API_KEY_INVALID",
        )
    return True


def issue_eval_token(
    db: Session,
    request: EvalTokenRequest,
    *,
    settings: Settings | None = None,
    eval_api_key: str | None = None,
) -> EvalTokenResponse:
    """Create a scoped evaluation user (never overwriting existing profiles unauthenticated)."""
    cfg = settings or get_settings()
    if not cfg.eval_token_enabled:
        raise ForbiddenError(
            "Evaluation token issuance is disabled.",
            code="EVAL_TOKEN_DISABLED",
        )

    admin_authorized = verify_eval_api_key(eval_api_key, settings=cfg)

    profile = request.resolved_profile()
    profile_data = profile.model_dump(by_alias=False)

    if request.user_id is not None:
        external_id = request.user_id.strip()
        if not external_id:
            raise ValidationAppError("user_id must not be blank.", code="INVALID_USER_ID")
    else:
        external_id = f"eval-{uuid.uuid4()}"

    user = db.scalar(select(User).where(User.external_id == external_id))
    if user is None:
        user = User(external_id=external_id, profile_json=profile_data)
        db.add(user)
        try:
            db.commit()
            db.refresh(user)
        except IntegrityError as exc:
            db.rollback()
            if not admin_authorized:
                raise ConflictError(
                    "An account with this user_id already exists. "
                    "Unauthenticated callers cannot claim or overwrite an existing profile.",
                    code="USER_ID_ALREADY_EXISTS",
                ) from exc
            user = db.scalar(select(User).where(User.external_id == external_id))
            if user is None:
                raise
            user.profile_json = profile_data
            db.commit()
            db.refresh(user)
    else:
        # F1 fix: NEVER allow unauthenticated callers to claim an existing user_id or overwrite profile.
        if not admin_authorized:
            raise ConflictError(
                "An account with this user_id already exists. "
                "Unauthenticated callers cannot claim or overwrite an existing profile.",
                code="USER_ID_ALREADY_EXISTS",
            )
        user.profile_json = profile_data
        db.commit()
        db.refresh(user)

    token, expires_at = create_access_token(
        subject=user.id,
        profile=profile_data,
        settings=cfg,
    )

    return EvalTokenResponse(
        token=token,
        access_token=token,
        token_type="bearer",
        expires_at=expires_at,
        subject=user.id,
        profile=profile,
    )


def parse_authorization_header(authorization_header: str | None) -> str:
    """Extract raw bearer token from an Authorization header strictly."""
    if not authorization_header:
        raise AuthenticationError("Authorization header is required.", code="TOKEN_MISSING")
    parts = authorization_header.strip().split()
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1]:
        raise AuthenticationError(
            "Authorization header must use the 'Bearer <token>' scheme.",
            code="INVALID_AUTH_SCHEME",
        )
    return parts[1]


def authenticate_bearer_token(
    db: Session,
    token: str,
    *,
    settings: Settings | None = None,
) -> AuthenticatedUser:
    """Validate an evaluation or Supabase bearer token and resolve its internal user."""
    cfg = settings or get_settings()
    if uses_supabase_customer_token(token, settings=cfg):
        _, authenticated_user = authenticate_supabase_customer_token(
            db,
            token,
            settings=cfg,
        )
        return authenticated_user

    claims = decode_access_token(token, settings=cfg)
    user_id = claims["sub"]

    user = db.get(User, user_id)
    if user is None:
        raise AuthenticationError("User associated with token was not found.", code="USER_NOT_FOUND")
    if not user.is_active:
        raise ForbiddenError("This account is not available.", code="ACCOUNT_UNAVAILABLE")

    raw_profile = claims.get("profile")
    if raw_profile is None:
        raw_profile = user.profile_json or {}

    try:
        profile = UserProfile.model_validate(raw_profile)
    except ValidationError as exc:
        raise AuthenticationError(
            "Token profile claim is malformed.",
            code="TOKEN_INVALID_PROFILE",
        ) from exc

    return AuthenticatedUser(user_id=user.id, subject=user.id, profile=profile)


def uses_supabase_customer_token(token: str, *, settings: Settings | None = None) -> bool:
    """Select the customer verifier using only the token's untrusted algorithm header."""
    cfg = settings or get_settings()
    if not cfg.supabase_customer_auth_enabled:
        return False
    try:
        header = jwt.get_unverified_header(token)
    except (jwt.PyJWTError, TypeError):
        return False
    return header.get("alg") in SUPABASE_CUSTOMER_ALGORITHMS


def authenticate_supabase_customer_token(
    db: Session,
    token: str,
    *,
    settings: Settings | None = None,
) -> tuple[SupabaseCustomerIdentity, AuthenticatedUser]:
    """Verify a Supabase token, resolve its internal user, and enforce account status."""
    cfg = settings or get_settings()
    try:
        identity = get_supabase_customer_token_verifier(cfg).verify(token)
    except SupabaseTokenVerificationError as exc:
        raise AuthenticationError("Invalid bearer token.", code="TOKEN_INVALID") from exc

    user = resolve_supabase_user(db, identity)
    try:
        profile = UserProfile.model_validate(user.profile_json or {})
    except ValidationError as exc:
        raise AuthenticationError(
            "User profile is malformed.",
            code="USER_INVALID_PROFILE",
        ) from exc
    return identity, AuthenticatedUser(user_id=user.id, subject=user.id, profile=profile)


def update_user_profile(
    db: Session,
    current_user: AuthenticatedUser,
    payload: ProfileUpdateRequest,
) -> AuthenticatedUser:
    """Partially update the authenticated user's persisted preference profile."""
    stmt = (
        select(User)
        .where(User.id == current_user.user_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    user = db.scalar(stmt)
    if user is None:
        raise AuthenticationError("User associated with token was not found.", code="USER_NOT_FOUND")
    if not user.is_active:
        raise ForbiddenError("This account is not available.", code="ACCOUNT_UNAVAILABLE")

    try:
        existing_profile = UserProfile.model_validate(user.profile_json or {})
    except ValidationError as exc:
        raise AuthenticationError(
            "User profile is malformed.",
            code="USER_INVALID_PROFILE",
        ) from exc

    merged = existing_profile.model_dump(by_alias=False)
    updates = payload.model_dump(exclude_unset=True, by_alias=False)
    if "allergens" in updates and updates["allergens"] is None:
        raise ValidationAppError("allergens must be a list of strings, not null.", code="INVALID_ALLERGENS")
    merged.update(updates)

    try:
        validated_profile = UserProfile.model_validate(merged)
    except ValidationError as exc:
        raise ValidationAppError(
            "Updated profile values are invalid.",
            code="INVALID_PROFILE_UPDATE",
        ) from exc

    # Assign a new dict so SQLAlchemy reliably marks the JSON column dirty.
    user.profile_json = validated_profile.model_dump(mode="json", by_alias=False)
    try:
        db.commit()
        db.refresh(user)
    except Exception:
        db.rollback()
        raise

    return AuthenticatedUser(user_id=user.id, subject=user.id, profile=validated_profile)
