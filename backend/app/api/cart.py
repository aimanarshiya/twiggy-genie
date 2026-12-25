from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.auth import get_current_user
from app.database.connection import get_db
from app.schemas.auth import AuthenticatedUser
from app.schemas.cart import AddToCartRequest, CartViewResponse, UpdateCartItemRequest
from app.services.cart_service import (
    add_to_cart,
    clear_cart,
    remove_cart_item,
    update_cart_item,
    view_cart,
)

router = APIRouter(prefix="/cart", tags=["cart"])


@router.get("", response_model=CartViewResponse, summary="View the authenticated user's active cart")
def get_cart(
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartViewResponse:
    return view_cart(db, current_user)


@router.post("/items", response_model=CartViewResponse, summary="Add a dish to the authenticated user's cart")
def add_cart_item(
    payload: AddToCartRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartViewResponse:
    return add_to_cart(
        db,
        current_user,
        restaurant_id=payload.restaurant_id,
        dish_id=payload.dish_id,
        quantity=payload.quantity,
    )


@router.patch(
    "/items/{dish_id}",
    response_model=CartViewResponse,
    summary="Update the quantity of an existing dish in the authenticated user's cart",
)
def update_cart_item_endpoint(
    dish_id: str,
    payload: UpdateCartItemRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartViewResponse:
    return update_cart_item(
        db,
        current_user,
        dish_id=dish_id,
        quantity=payload.quantity,
    )


@router.delete(
    "/items/{dish_id}",
    response_model=CartViewResponse,
    summary="Remove a specific dish from the authenticated user's cart",
)
def delete_cart_item_endpoint(
    dish_id: str,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartViewResponse:
    return remove_cart_item(db, current_user, dish_id=dish_id)


@router.delete(
    "",
    response_model=CartViewResponse,
    summary="Clear all items from the authenticated user's active cart",
)
def clear_cart_endpoint(
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartViewResponse:
    return clear_cart(db, current_user)
