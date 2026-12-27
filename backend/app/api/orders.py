from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.auth import get_current_user
from app.database.connection import get_db
from app.schemas.auth import AuthenticatedUser
from app.schemas.order import CancelOrderRequest, OrderOut, OrderPreviewResponse, PlaceOrderRequest
from app.services.order_service import place_order, preview_order
from app.services.order_tracking_service import cancel_order, list_user_orders, track_order

router = APIRouter(prefix="/orders", tags=["orders"])


@router.post(
    "/preview",
    response_model=OrderPreviewResponse,
    summary="Preview the active cart and issue a short-lived confirmation token",
)
def preview_current_order(
    address_id: UUID | None = Query(default=None),
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderPreviewResponse:
    return preview_order(db, current_user, address_id=str(address_id) if address_id else None)


@router.post(
    "",
    response_model=OrderOut,
    status_code=status.HTTP_201_CREATED,
    summary="Place an explicitly confirmed, idempotent order",
)
def create_order(
    payload: PlaceOrderRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderOut:
    return place_order(db, current_user, payload)


@router.get(
    "",
    response_model=list[OrderOut],
    summary="List orders belonging to the authenticated user",
)
def get_my_orders(
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[OrderOut]:
    return list_user_orders(db, current_user)


@router.get(
    "/{order_id}",
    response_model=OrderOut,
    summary="Track an order owned by the authenticated user (no fabricated live GPS/ETA)",
)
def get_order_status(
    order_id: str,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderOut:
    return track_order(db, current_user, order_id)


@router.post(
    "/{order_id}/cancel",
    response_model=OrderOut,
    summary="Cancel an order when permitted by the order state machine",
)
def cancel_my_order(
    order_id: str,
    payload: CancelOrderRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderOut:
    return cancel_order(db, current_user, order_id, reason=payload.reason)
