from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, ForbiddenError
from app.core.supabase_auth import SupabaseCustomerIdentity
from app.models.user import User
from app.schemas.auth import UserProfile

_SUPABASE_ID_CONSTRAINTS = {
    "uq_users_supabase_auth_id",
    "users_supabase_auth_id_key",
    "ix_users_supabase_auth_id",
}
_EMAIL_CONSTRAINTS = {"uq_users_email", "users_email_key", "ix_users_email"}


def resolve_supabase_user(db: Session, identity: SupabaseCustomerIdentity) -> User:
    """Resolve or create an internal user for a verified Supabase identity."""
    if (
        type(identity) is not SupabaseCustomerIdentity
        or not identity._was_verified()
        or not isinstance(identity.subject, uuid.UUID)
        or identity.role != "authenticated"
        or not identity.issuer
        or identity.audience != "authenticated"
    ):
        raise TypeError("A verified Supabase customer identity is required.")

    user = db.scalar(select(User).where(User.supabase_auth_id == identity.subject))
    if user is not None:
        return _require_active_user(user)

    normalized_email = identity.email.strip().lower() if identity.email else None
    normalized_email = normalized_email or None
    if normalized_email is not None:
        existing_email = db.scalar(
            select(User.id).where(func.lower(func.trim(User.email)) == normalized_email)
        )
        if existing_email is not None:
            raise _account_link_required()

    internal_id = str(uuid.uuid4())
    while internal_id == str(identity.subject):
        internal_id = str(uuid.uuid4())

    user = User(
        id=internal_id,
        supabase_auth_id=identity.subject,
        email=normalized_email,
        profile_json=UserProfile().model_dump(mode="json", by_alias=False),
        is_active=True,
    )

    try:
        with db.begin_nested():
            db.add(user)
            db.flush()
    except IntegrityError as exc:
        constraint_name = _constraint_name(exc)
        identity_conflict = _is_supabase_identity_conflict(exc, constraint_name)
        email_conflict = _is_email_conflict(exc, constraint_name)
        if identity_conflict or email_conflict:
            winner = db.scalar(select(User).where(User.supabase_auth_id == identity.subject))
            if winner is not None:
                return _require_active_user(winner)
        if email_conflict:
            raise _account_link_required() from exc
        raise

    try:
        db.commit()
        db.refresh(user)
    except Exception:
        db.rollback()
        raise
    return user


def _require_active_user(user: User) -> User:
    if not user.is_active:
        raise ForbiddenError(
            "This account is not available.",
            code="ACCOUNT_UNAVAILABLE",
        )
    return user


def _account_link_required() -> ConflictError:
    return ConflictError(
        "This email cannot be used to create a separate account. Contact support for assistance.",
        code="SUPABASE_ACCOUNT_LINK_REQUIRED",
    )


def _constraint_name(exc: IntegrityError) -> str | None:
    diagnostic = getattr(exc.orig, "diag", None)
    name = getattr(diagnostic, "constraint_name", None)
    return name.lower() if isinstance(name, str) else None


def _is_supabase_identity_conflict(exc: IntegrityError, name: str | None) -> bool:
    if name is not None:
        return name in _SUPABASE_ID_CONSTRAINTS
    message = str(exc.orig).lower()
    return "unique constraint failed: users.supabase_auth_id" in message


def _is_email_conflict(exc: IntegrityError, name: str | None) -> bool:
    if name is not None:
        return name in _EMAIL_CONSTRAINTS
    message = str(exc.orig).lower()
    return "unique constraint failed: users.email" in message
