from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError, ValidationAppError
from app.models.order import Order
from app.schemas.auth import AuthenticatedUser
from app.schemas.order import OrderOut
from app.services.order_service import serialize_order
from app.services.order_lifecycle_service import ALLOWED_CANCELLATION_STATUSES, transition_order_status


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
    order = _get_owned_order(db, user, order_id)
    updated_order = transition_order_status(
        db,
        order_id=order_id,
        expected_status=order.status,  # type: ignore[arg-type]
        target_status="cancelled",
        source="customer_cancellation",
        reason=reason,
        actor_user_id=user.user_id,
        owner_user_id=user.user_id,
    )
    return serialize_order(db, updated_order)
