from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError, ValidationAppError
from app.models.order import Order
from app.models.order_event import OrderEvent

OrderStatus = Literal["placed", "accepted", "preparing", "out_for_delivery", "delivered", "cancelled"]

ALLOWED_ORDER_TRANSITIONS: dict[str, frozenset[str]] = {
    "placed": frozenset({"accepted", "cancelled"}),
    "accepted": frozenset({"preparing"}),
    "preparing": frozenset({"out_for_delivery", "cancelled"}),
    "out_for_delivery": frozenset({"delivered"}),
    "delivered": frozenset(),
    "cancelled": frozenset(),
}
ALLOWED_CANCELLATION_STATUSES = frozenset({"placed", "preparing"})
_EVENT_TYPES = {
    "placed": "order_placed",
    "accepted": "order_accepted",
    "preparing": "order_preparing",
    "out_for_delivery": "order_out_for_delivery",
    "delivered": "order_delivered",
    "cancelled": "order_cancelled",
}


def record_order_placed(
    db: Session,
    order: Order,
    *,
    actor_user_id: str,
    metadata: dict[str, object],
) -> None:
    """Record initial placement through the same lifecycle event vocabulary."""
    if order.status != "placed":
        raise ValidationAppError("New orders must start in placed status.", code="INVALID_INITIAL_ORDER_STATUS")
    db.add(
        OrderEvent(
            order_id=order.id,
            actor_user_id=actor_user_id,
            event_type=_EVENT_TYPES["placed"],
            from_status=None,
            to_status="placed",
            reason="Explicitly confirmed by user.",
            metadata_json={**metadata, "source": "customer_checkout"},
        )
    )


def transition_order_status(
    db: Session,
    *,
    order_id: str,
    expected_status: OrderStatus,
    target_status: OrderStatus,
    source: Literal["customer_cancellation", "staging_simulator"],
    reason: str | None = None,
    actor_user_id: str | None = None,
    owner_user_id: str | None = None,
) -> Order:
    """Validate, atomically apply and audit exactly one order state transition."""
    cleaned_id = order_id.strip()
    if not cleaned_id:
        raise ValidationAppError("order_id must not be empty.", code="INVALID_ORDER_ID")

    stmt = select(Order).where(Order.id == cleaned_id)
    if owner_user_id is not None:
        stmt = stmt.where(Order.user_id == owner_user_id)
    order = db.scalar(stmt.with_for_update().execution_options(populate_existing=True))
    if order is None:
        raise NotFoundError(f"Order '{cleaned_id}' was not found.", code="ORDER_NOT_FOUND")

    current_status = order.status
    if current_status != expected_status:
        raise ConflictError(
            "Order status changed before this transition could be applied.",
            code="ORDER_STATUS_CONFLICT",
            details={"expected_status": expected_status, "current_status": current_status},
        )
    if current_status == target_status:
        raise ConflictError(
            f"Order is already in status '{target_status}'.",
            code="ORDER_ALREADY_CANCELLED" if target_status == "cancelled" else "ORDER_ALREADY_IN_STATUS",
            details={"current_status": current_status},
        )
    if source == "customer_cancellation":
        if target_status != "cancelled" or current_status not in ALLOWED_CANCELLATION_STATUSES:
            raise ConflictError(
                f"Order in status '{current_status}' cannot be cancelled.",
                code="ORDER_CANCELLATION_NOT_ALLOWED",
                details={"current_status": current_status},
            )
        if reason is None or len(reason.strip()) < 3 or len(reason.strip()) > 500:
            raise ValidationAppError("Cancellation reason must be 3 to 500 characters.", code="INVALID_REASON")
    elif target_status not in ALLOWED_ORDER_TRANSITIONS.get(current_status, frozenset()):
        raise ConflictError(
            f"Transition from '{current_status}' to '{target_status}' is not allowed.",
            code="INVALID_ORDER_TRANSITION",
            details={"current_status": current_status, "target_status": target_status},
        )

    now = datetime.now(timezone.utc)
    values: dict[str, object] = {"status": target_status, "updated_at": now}
    if target_status == "cancelled":
        values["cancellation_reason"] = reason.strip() if reason else None
        values["cancelled_at"] = now
    if source == "staging_simulator":
        values["is_simulated_status"] = True

    conditions = [Order.id == order.id, Order.status == expected_status]
    if owner_user_id is not None:
        conditions.append(Order.user_id == owner_user_id)
    changed = db.execute(update(Order).where(*conditions).values(**values))
    if changed.rowcount != 1:
        db.rollback()
        raise ConflictError("Order status changed concurrently.", code="ORDER_STATUS_CONFLICT")

    db.add(
        OrderEvent(
            order_id=order.id,
            actor_user_id=actor_user_id,
            event_type=_EVENT_TYPES[target_status],
            from_status=current_status,
            to_status=target_status,
            reason=reason.strip() if reason else ("Staging tracking simulator" if source == "staging_simulator" else None),
            metadata_json={"source": source},
        )
    )
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise
    refreshed = db.scalar(select(Order).where(Order.id == cleaned_id).execution_options(populate_existing=True))
    if refreshed is None:
        raise NotFoundError(f"Order '{cleaned_id}' was not found.", code="ORDER_NOT_FOUND")
    return refreshed
