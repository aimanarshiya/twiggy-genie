from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import ConflictError, NotFoundError, ValidationAppError
from app.models.cart import Cart, CartItem
from app.models.dish import Dish
from app.models.restaurant import Restaurant
from app.schemas.auth import AuthenticatedUser
from app.schemas.cart import CartItemOut, CartViewResponse
from app.schemas.common import MoneyAmount
from app.services.dietary_service import enforce_dish_for_profile
from app.services.menu_service import inspect_dish_allergens
from app.services.restaurant_service import get_restaurant_by_id


def get_active_cart(db: Session, user_id: str, *, for_update: bool = False) -> Cart | None:
    stmt = select(Cart).where(Cart.user_id == user_id, Cart.status == "active")
    if for_update:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    return db.scalar(stmt)


def _acquire_or_create_active_cart(
    db: Session,
    user_id: str,
    restaurant_id: str,
) -> Cart:
    """Acquire the user's active cart with a row lock, creating it race-safely if absent."""
    cart = get_active_cart(db, user_id, for_update=True)
    if cart is not None:
        return cart

    # Handle simultaneous initial active-cart creation via savepoint + partial unique index.
    try:
        with db.begin_nested():
            new_cart = Cart(
                id=str(uuid.uuid4()),
                user_id=user_id,
                restaurant_id=restaurant_id,
                status="active",
                version=1,
            )
            db.add(new_cart)
            db.flush()
    except IntegrityError:
        pass

    cart = get_active_cart(db, user_id, for_update=True)
    if cart is None:
        raise ConflictError(
            "Unable to acquire active cart due to a concurrent update; please retry.",
            code="CART_CONFLICT",
        )
    return cart


def _atomic_upsert_cart_item(
    db: Session,
    *,
    cart_id: str,
    dish_id: str,
    quantity: int,
    unit_price_paise: int,
    max_quantity: int,
) -> bool:
    """Atomically insert or increment a cart item while enforcing max_quantity in SQL.

    Returns True if applied, False if the increment would exceed `max_quantity`.
    """
    now = datetime.now(timezone.utc)
    dialect_name = db.bind.dialect.name if db.bind is not None else ""

    values = {
        "id": str(uuid.uuid4()),
        "cart_id": cart_id,
        "dish_id": dish_id,
        "quantity": quantity,
        "unit_price_snapshot_paise": unit_price_paise,
        "created_at": now,
        "updated_at": now,
    }

    if dialect_name == "postgresql":
        insert_stmt = pg_insert(CartItem).values(**values)
        upsert_stmt = (
            insert_stmt.on_conflict_do_update(
                index_elements=["cart_id", "dish_id"],
                set_={
                    "quantity": CartItem.quantity + insert_stmt.excluded.quantity,
                    "unit_price_snapshot_paise": insert_stmt.excluded.unit_price_snapshot_paise,
                    "updated_at": now,
                },
                where=(CartItem.quantity + insert_stmt.excluded.quantity <= max_quantity),
            )
            .returning(CartItem.id)
        )
        return db.execute(upsert_stmt).scalar_one_or_none() is not None

    if dialect_name == "sqlite":
        insert_stmt = sqlite_insert(CartItem).values(**values)
        upsert_stmt = (
            insert_stmt.on_conflict_do_update(
                index_elements=["cart_id", "dish_id"],
                set_={
                    "quantity": CartItem.quantity + insert_stmt.excluded.quantity,
                    "unit_price_snapshot_paise": insert_stmt.excluded.unit_price_snapshot_paise,
                    "updated_at": now,
                },
                where=(CartItem.quantity + insert_stmt.excluded.quantity <= max_quantity),
            )
            .returning(CartItem.id)
        )
        return db.execute(upsert_stmt).scalar_one_or_none() is not None

    # Generic fallback for any other SQLAlchemy dialect (relies on Cart row lock).
    existing_item = db.scalar(
        select(CartItem).where(CartItem.cart_id == cart_id, CartItem.dish_id == dish_id).with_for_update()
    )
    if existing_item is None:
        db.add(CartItem(**values))
        return True
    if existing_item.quantity + quantity > max_quantity:
        return False
    existing_item.quantity = existing_item.quantity + quantity
    existing_item.unit_price_snapshot_paise = unit_price_paise
    existing_item.updated_at = now
    return True


def add_to_cart(
    db: Session,
    user: AuthenticatedUser,
    *,
    restaurant_id: str,
    dish_id: str,
    quantity: int,
) -> CartViewResponse:
    """Add a validated dish to the authenticated user's single-restaurant cart atomically."""
    settings = get_settings()
    if quantity < 1 or quantity > settings.max_item_quantity:
        raise ValidationAppError(
            f"quantity must be between 1 and {settings.max_item_quantity}.",
            code="INVALID_QUANTITY",
        )

    cleaned_rest_id = restaurant_id.strip()
    cleaned_dish_id = dish_id.strip()
    if not cleaned_dish_id:
        raise ValidationAppError("dish_id must not be empty.", code="INVALID_DISH_ID")

    restaurant = get_restaurant_by_id(db, cleaned_rest_id)
    if not restaurant.is_open:
        raise ConflictError(
            f"Restaurant '{restaurant.id}' is marked closed in the dataset and cannot accept orders.",
            code="RESTAURANT_CLOSED",
            details={"restaurant_id": restaurant.id, "is_open_source": "dataset_snapshot"},
        )

    dish = db.get(Dish, cleaned_dish_id)
    if dish is None:
        raise NotFoundError(
            f"Dish '{cleaned_dish_id}' was not found.",
            code="DISH_NOT_FOUND",
            details={"dish_id": cleaned_dish_id},
        )
    if dish.restaurant_id != restaurant.id:
        raise ValidationAppError(
            f"Dish '{dish.id}' does not belong to restaurant '{restaurant.id}'.",
            code="DISH_RESTAURANT_MISMATCH",
            details={"dish_id": dish.id, "restaurant_id": restaurant.id},
        )

    # Enforce dietary & allergen guardrails from authenticated profile.
    enforce_dish_for_profile(dish, user.profile)

    authoritative_unit_price_paise = int(dish.price) * 100
    now = datetime.now(timezone.utc)

    try:
        cart = _acquire_or_create_active_cart(db, user.user_id, restaurant.id)

        if cart.restaurant_id is not None and cart.restaurant_id != restaurant.id:
            raise ConflictError(
                (
                    f"Active cart already contains items from restaurant '{cart.restaurant_id}'. "
                    f"Cannot mix items from '{restaurant.id}'."
                ),
                code="CROSS_RESTAURANT_CART",
                details={
                    "current_restaurant_id": cart.restaurant_id,
                    "requested_restaurant_id": restaurant.id,
                },
            )

        applied = _atomic_upsert_cart_item(
            db,
            cart_id=cart.id,
            dish_id=dish.id,
            quantity=quantity,
            unit_price_paise=authoritative_unit_price_paise,
            max_quantity=settings.max_item_quantity,
        )
        if not applied:
            raise ValidationAppError(
                f"Cumulative quantity for dish '{dish.id}' cannot exceed {settings.max_item_quantity}.",
                code="INVALID_QUANTITY",
            )

        # Atomic SQL increment for optimistic cart version counter (no lost version bumps).
        version_result = db.execute(
            update(Cart)
            .where(Cart.id == cart.id, Cart.status == "active")
            .values(
                restaurant_id=restaurant.id,
                version=Cart.version + 1,
                updated_at=now,
            )
        )
        if version_result.rowcount != 1:
            raise ConflictError(
                "Cart is no longer active; please retry.",
                code="CART_CONFLICT",
            )
        db.commit()
    except Exception:
        db.rollback()
        raise

    return view_cart(db, user)


def update_cart_item(
    db: Session,
    user: AuthenticatedUser,
    *,
    dish_id: str,
    quantity: int,
) -> CartViewResponse:
    """Update quantity for an existing dish in the authenticated user's active cart."""
    settings = get_settings()
    if (
        isinstance(quantity, bool)
        or not isinstance(quantity, int)
        or quantity < 1
        or quantity > settings.max_item_quantity
    ):
        raise ValidationAppError(
            f"quantity must be between 1 and {settings.max_item_quantity}.",
            code="INVALID_QUANTITY",
        )

    cleaned_dish_id = dish_id.strip()
    if not cleaned_dish_id:
        raise ValidationAppError("dish_id must not be empty.", code="INVALID_DISH_ID")

    now = datetime.now(timezone.utc)
    try:
        cart = get_active_cart(db, user.user_id, for_update=True)
        if cart is None:
            raise NotFoundError(
                f"Cart item '{cleaned_dish_id}' was not found in your cart.",
                code="CART_ITEM_NOT_FOUND",
                details={"dish_id": cleaned_dish_id},
            )

        item = db.scalar(
            select(CartItem)
            .where(CartItem.cart_id == cart.id, CartItem.dish_id == cleaned_dish_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if item is None:
            raise NotFoundError(
                f"Cart item '{cleaned_dish_id}' was not found in your cart.",
                code="CART_ITEM_NOT_FOUND",
                details={"dish_id": cleaned_dish_id},
            )

        dish = db.get(Dish, item.dish_id)
        if dish is None:
            raise ConflictError(
                f"Dish '{item.dish_id}' is no longer available in the catalog.",
                code="DISH_UNAVAILABLE",
                details={"dish_id": item.dish_id},
            )

        if cart.restaurant_id is not None and dish.restaurant_id != cart.restaurant_id:
            raise ConflictError(
                (
                    f"Dish '{dish.id}' does not belong to the active cart's restaurant "
                    f"'{cart.restaurant_id}'."
                ),
                code="CROSS_RESTAURANT_CART",
                details={
                    "current_restaurant_id": cart.restaurant_id,
                    "dish_restaurant_id": dish.restaurant_id,
                },
            )

        restaurant = get_restaurant_by_id(db, dish.restaurant_id)
        if not restaurant.is_open:
            raise ConflictError(
                f"Restaurant '{restaurant.id}' is marked closed in the dataset and cannot accept orders.",
                code="RESTAURANT_CLOSED",
                details={"restaurant_id": restaurant.id, "is_open_source": "dataset_snapshot"},
            )

        enforce_dish_for_profile(dish, user.profile)

        item.quantity = quantity
        item.unit_price_snapshot_paise = int(dish.price) * 100
        item.updated_at = now

        version_result = db.execute(
            update(Cart)
            .where(Cart.id == cart.id, Cart.status == "active")
            .values(version=Cart.version + 1, updated_at=now)
        )
        if version_result.rowcount != 1:
            raise ConflictError(
                "Cart is no longer active; please retry.",
                code="CART_CONFLICT",
            )
        db.commit()
    except Exception:
        db.rollback()
        raise

    return view_cart(db, user)


def remove_cart_item(
    db: Session,
    user: AuthenticatedUser,
    *,
    dish_id: str,
) -> CartViewResponse:
    """Remove a dish from the authenticated user's active cart atomically."""
    cleaned_dish_id = dish_id.strip()
    if not cleaned_dish_id:
        raise ValidationAppError("dish_id must not be empty.", code="INVALID_DISH_ID")

    now = datetime.now(timezone.utc)
    try:
        cart = get_active_cart(db, user.user_id, for_update=True)
        if cart is None:
            raise NotFoundError(
                f"Cart item '{cleaned_dish_id}' was not found in your cart.",
                code="CART_ITEM_NOT_FOUND",
                details={"dish_id": cleaned_dish_id},
            )

        del_result = db.execute(
            delete(CartItem).where(
                CartItem.cart_id == cart.id,
                CartItem.dish_id == cleaned_dish_id,
            )
        )
        if del_result.rowcount == 0:
            raise NotFoundError(
                f"Cart item '{cleaned_dish_id}' was not found in your cart.",
                code="CART_ITEM_NOT_FOUND",
                details={"dish_id": cleaned_dish_id},
            )

        remaining_count = db.scalar(
            select(func.count()).select_from(CartItem).where(CartItem.cart_id == cart.id)
        )
        update_values: dict[str, object] = {
            "version": Cart.version + 1,
            "updated_at": now,
        }
        if (remaining_count or 0) == 0:
            update_values["restaurant_id"] = None

        version_result = db.execute(
            update(Cart)
            .where(Cart.id == cart.id, Cart.status == "active")
            .values(**update_values)
        )
        if version_result.rowcount != 1:
            raise ConflictError(
                "Cart is no longer active; please retry.",
                code="CART_CONFLICT",
            )
        db.commit()
    except Exception:
        db.rollback()
        raise

    return view_cart(db, user)


def clear_cart(db: Session, user: AuthenticatedUser) -> CartViewResponse:
    """Clear all items from the authenticated user's active cart idempotently."""
    now = datetime.now(timezone.utc)
    try:
        cart = get_active_cart(db, user.user_id, for_update=True)
        if cart is None:
            return view_cart(db, user)

        del_result = db.execute(delete(CartItem).where(CartItem.cart_id == cart.id))
        if del_result.rowcount > 0 or cart.restaurant_id is not None:
            version_result = db.execute(
                update(Cart)
                .where(Cart.id == cart.id, Cart.status == "active")
                .values(
                    restaurant_id=None,
                    version=Cart.version + 1,
                    updated_at=now,
                )
            )
            if version_result.rowcount != 1:
                raise ConflictError(
                    "Cart is no longer active; please retry.",
                    code="CART_CONFLICT",
                )
        db.commit()
    except Exception:
        db.rollback()
        raise

    return view_cart(db, user)


def view_cart(db: Session, user: AuthenticatedUser) -> CartViewResponse:
    """Return the authenticated user's cart with server-calculated totals and warnings."""
    cart = get_active_cart(db, user.user_id)
    if cart is None:
        return CartViewResponse(
            cart_id=None,
            status="empty",
            version=0,
            subtotal=MoneyAmount.from_paise(0),
            warnings=[],
        )

    rows = db.scalars(
        select(CartItem).where(CartItem.cart_id == cart.id).order_by(CartItem.created_at.asc(), CartItem.id.asc())
    ).all()
    if not rows:
        return CartViewResponse(
            cart_id=cart.id,
            status="empty",
            version=cart.version,
            restaurant_id=None,
            restaurant_name=None,
            restaurant_is_open=None,
            items=[],
            subtotal=MoneyAmount.from_paise(0),
            warnings=[],
            updated_at=cart.updated_at,
        )

    restaurant = db.get(Restaurant, cart.restaurant_id) if cart.restaurant_id else None

    items_out: list[CartItemOut] = []
    warnings: list[str] = []
    subtotal_paise = 0

    if restaurant is not None and not restaurant.is_open:
        warnings.append(
            f"Restaurant '{restaurant.id}' is currently marked closed in the dataset."
        )

    for item in rows:
        dish = db.get(Dish, item.dish_id)
        if dish is None:
            warnings.append(f"Dish '{item.dish_id}' is no longer available in the catalog.")
            continue

        current_price_paise = int(dish.price) * 100
        price_changed = current_price_paise != int(item.unit_price_snapshot_paise)
        line_total_paise = current_price_paise * int(item.quantity)
        subtotal_paise += line_total_paise

        allergens, allergen_status, allergen_warnings = inspect_dish_allergens(dish.allergens)
        item_warnings = list(allergen_warnings)
        if price_changed:
            msg = (
                f"Price for dish '{dish.id}' changed since it was added to your cart; "
                "subtotal reflects the current authoritative database price."
            )
            item_warnings.append(msg)
            warnings.append(msg)
        if allergen_status != "declared":
            warnings.append(f"Dish '{dish.id}' allergen status is '{allergen_status}'.")

        items_out.append(
            CartItemOut(
                id=item.id,
                dish_id=dish.id,
                dish_name=dish.name,
                quantity=item.quantity,
                unit_price_snapshot=MoneyAmount.from_paise(int(item.unit_price_snapshot_paise)),
                current_unit_price=MoneyAmount.from_paise(current_price_paise),
                price_changed=price_changed,
                line_total=MoneyAmount.from_paise(line_total_paise),
                veg_type=dish.veg_type,
                jain_friendly=bool(dish.jain_friendly),
                allergens=allergens,
                allergen_data_status=allergen_status,
                warnings=item_warnings,
            )
        )

    if user.profile.budget_inr is not None and subtotal_paise > user.profile.budget_inr * 100:
        warnings.append(
            f"Cart subtotal exceeds profile budget of INR {user.profile.budget_inr}.00."
        )

    settings = get_settings()
    if subtotal_paise > settings.reconfirm_threshold_paise:
        warnings.append(
            "Order total exceeds INR 2000.00; explicit reconfirmation is required before placing the order."
        )

    return CartViewResponse(
        cart_id=cart.id,
        status=cart.status,  # type: ignore[arg-type]
        version=cart.version,
        restaurant_id=restaurant.id if restaurant else cart.restaurant_id,
        restaurant_name=restaurant.name if restaurant else None,
        restaurant_is_open=restaurant.is_open if restaurant else None,
        items=items_out,
        subtotal=MoneyAmount.from_paise(subtotal_paise),
        warnings=warnings,
        updated_at=cart.updated_at,
    )
