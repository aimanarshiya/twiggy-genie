from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError, ValidationAppError
from app.models.order import Order
from app.models.order_event import OrderEvent
from app.schemas.auth import AuthenticatedUser
from app.schemas.order import OrderOut
from app.services.order_service import serialize_order

ALLOWED_CANCELLATION_STATUSES = frozenset({"confirmed", "preparing"})

ALLOWED_ORDER_TRANSITIONS: dict[str, frozenset[str]] = {
    "confirmed": frozenset({"preparing", "cancelled"}),
    "preparing": frozenset({"out_for_delivery", "cancelled"}),
    "out_for_delivery": frozenset({"delivered"}),
    "delivered": frozenset(),
    "cancelled": frozenset(),
}


def _get_owned_order(
    db: Session,
    user: AuthenticatedUser,
    order_id: str,
    *,
    for_update: bool = False,
) -> Order:
    cleaned = order_id.strip()
    if not cleaned:
        raise ValidationAppError("order_id must not be empty.", code="INVALID_ORDER_ID")
    stmt = select(Order).where(Order.id == cleaned, Order.user_id == user.user_id)
    if for_update:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    order = db.scalar(stmt)
    if order is None:
        raise NotFoundError(
            f"Order '{cleaned}' was not found.",
            code="ORDER_NOT_FOUND",
        )
    return order


def list_user_orders(db: Session, user: AuthenticatedUser) -> list[OrderOut]:
    orders = db.scalars(
        select(Order)
        .where(Order.user_id == user.user_id)
        .order_by(Order.created_at.desc(), Order.id.desc())
    ).all()
    return [serialize_order(db, order) for order in orders]


def track_order(db: Session, user: AuthenticatedUser, order_id: str) -> OrderOut:
    """Return factual, ownership-scoped order state without inventing GPS or delivery partner data."""
    order = _get_owned_order(db, user, order_id)
    return serialize_order(db, order)


def cancel_order(
    db: Session,
    user: AuthenticatedUser,
    order_id: str,
    *,
    reason: str,
) -> OrderOut:
    """Cancel an order atomically (single winning transition + exactly one audit event)."""
    cleaned_reason = reason.strip()
    if len(cleaned_reason) < 3:
        raise ValidationAppError("Cancellation reason must be at least 3 characters.", code="INVALID_REASON")

    now = datetime.now(timezone.utc)
    try:
        # Lock row (PostgreSQL) so previous_status snapshot is authoritative.
        order = _get_owned_order(db, user, order_id, for_update=True)
        previous_status = order.status

        if previous_status == "cancelled":
            raise ConflictError(
                f"Order '{order.id}' is already cancelled.",
                code="ORDER_ALREADY_CANCELLED",
            )
        if previous_status not in ALLOWED_CANCELLATION_STATUSES:
            raise ConflictError(
                f"Order '{order.id}' in status '{previous_status}' cannot be cancelled.",
                code="ORDER_CANCELLATION_NOT_ALLOWED",
                details={"current_status": previous_status},
            )

        # F5 fix: Atomic conditional UPDATE guarantees only one concurrent caller succeeds
        # across BOTH PostgreSQL and SQLite (even when SQLite ignores FOR UPDATE).
        result = db.execute(
            update(Order)
            .where(
                Order.id == order.id,
                Order.user_id == user.user_id,
                Order.status.in_(tuple(ALLOWED_CANCELLATION_STATUSES)),
            )
            .values(
                status="cancelled",
                cancellation_reason=cleaned_reason,
                cancelled_at=now,
                updated_at=now,
            )
        )
        if result.rowcount != 1:
            db.rollback()
            refreshed = _get_owned_order(db, user, order_id)
            if refreshed.status == "cancelled":
                raise ConflictError(
                    f"Order '{refreshed.id}' is already cancelled.",
                    code="ORDER_ALREADY_CANCELLED",
                )
            raise ConflictError(
                f"Order '{refreshed.id}' in status '{refreshed.status}' cannot be cancelled.",
                code="ORDER_CANCELLATION_NOT_ALLOWED",
                details={"current_status": refreshed.status},
            )

        db.add(
            OrderEvent(
                order_id=order.id,
                actor_user_id=user.user_id,
                event_type="order_cancelled",
                from_status=previous_status,
                to_status="cancelled",
                reason=cleaned_reason,
            )
        )
        db.commit()
    except Exception:
        db.rollback()
        raise

    updated_order = _get_owned_order(db, user, order_id)
    return serialize_order(db, updated_order)
