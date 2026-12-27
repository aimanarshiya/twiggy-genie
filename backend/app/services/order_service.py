from __future__ import annotations

import hashlib
import hmac
import json
import math
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import ConflictError, GuardrailViolationError, NotFoundError
from app.guardrails.confirmation import requires_threshold_reconfirmation
from app.models.cart import Cart, CartItem
from app.models.dish import Dish
from app.models.order import Order
from app.models.order_confirmation import OrderConfirmation
from app.models.order_event import OrderEvent
from app.models.order_item import OrderItem
from app.models.restaurant import Restaurant
from app.schemas.auth import AuthenticatedUser
from app.schemas.common import MoneyAmount
from app.schemas.order import (
    OrderEventOut,
    OrderItemOut,
    OrderLineSnapshot,
    OrderOut,
    OrderPreviewResponse,
    PlaceOrderRequest,
)
from app.services.cart_service import get_active_cart
from app.services.address_service import get_checkout_address_snapshot
from app.services.dietary_service import evaluate_dish_compliance
from app.services.order_lifecycle_service import record_order_placed


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _ensure_utc(dt: datetime) -> datetime:
    """Normalize SQLite naive datetimes and PostgreSQL aware datetimes to UTC."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _straight_line_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    radius_km = 6371.0088
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    delta_phi = math.radians(lat2 - lat1)
    delta_lambda = math.radians(lng2 - lng1)
    value = math.sin(delta_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2) ** 2
    return round(radius_km * 2 * math.atan2(math.sqrt(value), math.sqrt(1 - value)), 2)


def compute_preview_hash(
    *,
    user_id: str,
    cart_id: str,
    cart_version: int,
    restaurant_id: str,
    items: list[tuple[str, int, int]],
    total_paise: int,
    currency: str,
    requires_reconfirmation: bool,
    delivery_address_id: str | None,
) -> str:
    """Bind confirmation to cart contents, total, and selected address without hashing PII."""
    payload = {
        "user_id": user_id,
        "cart_id": cart_id,
        "cart_version": cart_version,
        "restaurant_id": restaurant_id,
        "items": sorted(items, key=lambda row: row[0]),
        "total_paise": total_paise,
        "currency": currency,
        "requires_reconfirmation": requires_reconfirmation,
        "delivery_address_id": delivery_address_id,
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def serialize_order(db: Session, order: Order) -> OrderOut:
    restaurant = db.get(Restaurant, order.restaurant_id)
    items = db.scalars(
        select(OrderItem).where(OrderItem.order_id == order.id).order_by(OrderItem.id.asc())
    ).all()
    events = db.scalars(
        select(OrderEvent).where(OrderEvent.order_id == order.id).order_by(OrderEvent.created_at.asc(), OrderEvent.id.asc())
    ).all()
    address_snapshot = order.delivery_address_snapshot
    distance_km = None
    if (
        restaurant is not None
        and address_snapshot
        and address_snapshot.get("latitude") is not None
        and address_snapshot.get("longitude") is not None
    ):
        distance_km = _straight_line_km(
            float(address_snapshot["latitude"]), float(address_snapshot["longitude"]), restaurant.lat, restaurant.lng
        )

    return OrderOut(
        id=order.id,
        cart_id=order.cart_id,
        restaurant_id=order.restaurant_id,
        restaurant_name=restaurant.name if restaurant else None,
        confirmation_id=order.confirmation_id,
        status=order.status,
        subtotal=MoneyAmount.from_paise(int(order.subtotal_paise)),
        total=MoneyAmount.from_paise(int(order.total_paise)),
        currency="INR",
        is_simulated_status=bool(order.is_simulated_status),
        delivery_address=order.delivery_address_snapshot,
        delivery_distance_km=distance_km,
        delivery_distance_kind="straight_line" if distance_km is not None else None,
        preparation_estimate_minutes=order.preparation_estimate_minutes,
        delivery_estimate_note=(
            "Straight-line distance only; this is not road distance. Preparation time is the maximum listed dish estimate; neither value is a guaranteed delivery ETA."
            if distance_km is not None
            else "No customer coordinates or road routing are available, so delivery distance and ETA are not estimated. Preparation time is the maximum listed dish estimate."
        ),
        cancellation_reason=order.cancellation_reason,
        cancelled_at=order.cancelled_at,
        items=[
            OrderItemOut(
                dish_id=item.dish_id,
                dish_name_snapshot=item.dish_name_snapshot,
                quantity=item.quantity,
                unit_price_snapshot=MoneyAmount.from_paise(int(item.unit_price_snapshot_paise)),
                line_total=MoneyAmount.from_paise(int(item.line_total_paise)),
            )
            for item in items
        ],
        events=[
            OrderEventOut(
                id=event.id,
                event_type=event.event_type,
                # Preserve raw historical events; expose their old initial label in
                # the current lifecycle vocabulary without rewriting audit records.
                from_status="placed" if event.from_status == "confirmed" else event.from_status,
                to_status="placed" if event.to_status == "confirmed" else event.to_status,
                reason=event.reason,
                source=(event.metadata_json or {}).get("source"),
                created_at=event.created_at,
            )
            for event in events
        ],
        created_at=order.created_at,
        updated_at=order.updated_at,
    )


def _evaluate_cart_snapshot(
    db: Session,
    user: AuthenticatedUser,
    cart: Cart,
) -> tuple[Restaurant, list[OrderLineSnapshot], list[tuple[str, int, int]], int, bool, bool, list[str]]:
    if not cart.restaurant_id:
        raise ConflictError("Cart has no associated restaurant.", code="CART_EMPTY")

    restaurant = db.get(Restaurant, cart.restaurant_id)
    if restaurant is None:
        raise NotFoundError(f"Restaurant '{cart.restaurant_id}' not found.", code="RESTAURANT_NOT_FOUND")
    if not restaurant.is_open:
        raise ConflictError(
            f"Restaurant '{restaurant.id}' is marked closed in the dataset and cannot accept orders.",
            code="RESTAURANT_CLOSED",
        )

    cart_items = db.scalars(
        select(CartItem).where(CartItem.cart_id == cart.id).order_by(CartItem.dish_id.asc())
    ).all()
    if not cart_items:
        raise ConflictError("Cart is empty. Add items before previewing or placing an order.", code="CART_EMPTY")

    lines: list[OrderLineSnapshot] = []
    hash_items: list[tuple[str, int, int]] = []
    subtotal_paise = 0
    dietary_ok = True
    allergen_ok = True
    warnings: list[str] = []

    for ci in cart_items:
        dish = db.get(Dish, ci.dish_id)
        if dish is None:
            raise ConflictError(f"Dish '{ci.dish_id}' is no longer available.", code="DISH_UNAVAILABLE")

        compliance = evaluate_dish_compliance(dish, user.profile)
        if not compliance.diet_ok:
            dietary_ok = False
            warnings.append(compliance.violation_message or f"Dish '{dish.id}' fails dietary check.")
        if not compliance.allergen_ok:
            allergen_ok = False
            warnings.append(compliance.violation_message or f"Dish '{dish.id}' fails allergen check.")
        warnings.extend(compliance.warnings)

        unit_price_paise = int(dish.price) * 100
        if unit_price_paise != int(ci.unit_price_snapshot_paise):
            warnings.append(
                f"Price for dish '{dish.id}' updated from snapshot to current authoritative DB price."
            )
        line_total_paise = unit_price_paise * int(ci.quantity)
        subtotal_paise += line_total_paise

        hash_items.append((dish.id, int(ci.quantity), unit_price_paise))
        lines.append(
            OrderLineSnapshot(
                dish_id=dish.id,
                dish_name=dish.name,
                quantity=ci.quantity,
                unit_price=MoneyAmount.from_paise(unit_price_paise),
                line_total=MoneyAmount.from_paise(line_total_paise),
                allergen_data_status=compliance.allergen_data_status,
                allergens=compliance.allergens,
            )
        )

    return restaurant, lines, hash_items, subtotal_paise, dietary_ok, allergen_ok, warnings


def preview_order(
    db: Session,
    user: AuthenticatedUser,
    *,
    address_id: str | None = None,
) -> OrderPreviewResponse:
    """Create a short-lived order confirmation snapshot without placing an order."""
    settings = get_settings()
    # Serialize previews and checkout against the active cart. A newer preview
    # supersedes every earlier unconsumed confirmation for this cart.
    cart = get_active_cart(db, user.user_id, for_update=True)
    if cart is None:
        raise ConflictError("Cart is empty. Add items before previewing an order.", code="CART_EMPTY")
    delivery_address = get_checkout_address_snapshot(db, user, address_id)

    restaurant, lines, hash_items, subtotal_paise, dietary_ok, allergen_ok, warnings = _evaluate_cart_snapshot(
        db, user, cart
    )
    total_paise = subtotal_paise  # No taxes or delivery fees defined in dataset; never fabricate.
    prep_values = db.scalars(select(Dish.prep_minutes).where(Dish.id.in_([line.dish_id for line in lines]))).all()
    preparation_estimate_minutes = max((int(value) for value in prep_values), default=None)
    distance_km = None
    if delivery_address and delivery_address.get("latitude") is not None and delivery_address.get("longitude") is not None:
        distance_km = _straight_line_km(
            float(delivery_address["latitude"]), float(delivery_address["longitude"]), restaurant.lat, restaurant.lng
        )

    if user.profile.budget_inr is None:
        budget_status = "no_budget_set"
    elif total_paise <= user.profile.budget_inr * 100:
        budget_status = "within_budget"
    else:
        budget_status = "exceeds_budget"
        warnings.append(f"Order total exceeds profile budget of INR {user.profile.budget_inr}.00.")

    requires_reconfirmation = requires_threshold_reconfirmation(
        total_paise, settings.reconfirm_threshold_paise
    )
    if requires_reconfirmation:
        warnings.append(
            "Order total exceeds INR 2000.00; explicit reconfirmation above threshold is required."
        )

    preview_hash = compute_preview_hash(
        user_id=user.user_id,
        cart_id=cart.id,
        cart_version=cart.version,
        restaurant_id=restaurant.id,
        items=hash_items,
        total_paise=total_paise,
        currency=settings.currency,
        requires_reconfirmation=requires_reconfirmation,
        delivery_address_id=str(delivery_address["id"]) if delivery_address else None,
    )

    expires_at = _utc_now() + timedelta(seconds=settings.confirmation_ttl_seconds)
    snapshot_payload: dict[str, Any] = {
        "items": [line.model_dump() for line in lines],
        "dietary_check_passed": dietary_ok,
        "allergen_check_passed": allergen_ok,
        "budget_status": budget_status,
        "warnings": warnings,
        "delivery_address": delivery_address,
        "preparation_estimate_minutes": preparation_estimate_minutes,
    }

    confirmation = OrderConfirmation(
        user_id=user.user_id,
        cart_id=cart.id,
        restaurant_id=restaurant.id,
        cart_version=cart.version,
        preview_hash=preview_hash,
        subtotal_paise=subtotal_paise,
        total_paise=total_paise,
        currency=settings.currency,
        requires_reconfirmation=requires_reconfirmation,
        reconfirmed_above_threshold=False,
        snapshot_json=snapshot_payload,
        expires_at=expires_at,
    )
    db.execute(
        update(OrderConfirmation)
        .where(
            OrderConfirmation.user_id == user.user_id,
            OrderConfirmation.cart_id == cart.id,
            OrderConfirmation.consumed_at.is_(None),
        )
        .values(consumed_at=_utc_now())
    )
    db.add(confirmation)
    db.commit()
    db.refresh(confirmation)

    return OrderPreviewResponse(
        confirmation_id=confirmation.id,
        preview_hash=preview_hash,
        cart_id=cart.id,
        cart_version=cart.version,
        restaurant_id=restaurant.id,
        restaurant_name=restaurant.name,
        delivery_address=delivery_address,
        delivery_distance_km=distance_km,
        delivery_distance_kind="straight_line" if distance_km is not None else None,
        preparation_estimate_minutes=preparation_estimate_minutes,
        delivery_estimate_note=(
            "Straight-line distance only; this is not road distance. Preparation time is the maximum listed dish estimate; neither value is a guaranteed delivery ETA."
            if distance_km is not None
            else "No customer coordinates or road routing are available, so delivery distance and ETA are not estimated. Preparation time is the maximum listed dish estimate."
        ),
        restaurant_is_open=restaurant.is_open,
        items=lines,
        subtotal=MoneyAmount.from_paise(subtotal_paise),
        total=MoneyAmount.from_paise(total_paise),
        currency="INR",
        dietary_check_passed=dietary_ok,
        allergen_check_passed=allergen_ok,
        budget_status=budget_status,  # type: ignore[arg-type]
        requires_explicit_confirmation=True,
        requires_reconfirmation_above_threshold=requires_reconfirmation,
        reconfirmation_threshold=MoneyAmount.from_paise(settings.reconfirm_threshold_paise),
        warnings=warnings,
        expires_at=expires_at,
    )


def place_order(
    db: Session,
    user: AuthenticatedUser,
    request: PlaceOrderRequest,
) -> OrderOut:
    """Place an order atomically with explicit confirmation, stale-preview rejection, and idempotency."""
    settings = get_settings()

    # 1. Idempotency retry check scoped to authenticated user.
    existing_by_key = db.scalar(
        select(Order).where(
            Order.user_id == user.user_id,
            Order.idempotency_key == request.idempotency_key,
        )
    )
    if existing_by_key is not None:
        if existing_by_key.confirmation_id != request.confirmation_id:
            raise ConflictError(
                "idempotency_key has already been used for a different order confirmation.",
                code="IDEMPOTENCY_KEY_REUSED",
            )
        return serialize_order(db, existing_by_key)

    # 2. Explicit confirmation gate (never auto-place on vague or false confirmation).
    if not request.explicit_confirmation:
        raise GuardrailViolationError(
            code="CONFIRMATION_REQUIRED",
            message="Explicit affirmative confirmation (explicit_confirmation=true) is required to place an order.",
        )

    # 3. Validate confirmation record ownership, consumption, expiry, and hash binding.
    confirmation = db.scalar(
        select(OrderConfirmation).where(
            OrderConfirmation.id == request.confirmation_id,
            OrderConfirmation.user_id == user.user_id,
        )
    )
    if confirmation is None:
        raise NotFoundError(
            f"Order confirmation '{request.confirmation_id}' was not found.",
            code="CONFIRMATION_NOT_FOUND",
        )
    # Preserve the stable reuse response without waiting on an already-checked-out cart.
    if confirmation.consumed_at is not None:
        raise ConflictError(
            "Order confirmation has already been used.",
            code="CONFIRMATION_ALREADY_USED",
        )

    # Lock the cart before re-reading the confirmation. Preview creation takes
    # the same lock, so a newly selected address cannot race an old confirmation
    # into checkout after that confirmation has been superseded.
    cart = db.scalar(
        select(Cart)
        .where(
            Cart.id == confirmation.cart_id,
            Cart.user_id == user.user_id,
            Cart.status == "active",
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if cart is None:
        raise ConflictError(
            "The cart associated with this confirmation is no longer active.",
            code="STALE_CONFIRMATION",
        )
    confirmation = db.scalar(
        select(OrderConfirmation)
        .where(
            OrderConfirmation.id == request.confirmation_id,
            OrderConfirmation.user_id == user.user_id,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if confirmation is None:
        raise NotFoundError(
            f"Order confirmation '{request.confirmation_id}' was not found.",
            code="CONFIRMATION_NOT_FOUND",
        )
    if confirmation.consumed_at is not None:
        raise ConflictError(
            "Order confirmation has already been used.",
            code="CONFIRMATION_ALREADY_USED",
        )
    if _ensure_utc(confirmation.expires_at) <= _utc_now():
        raise ConflictError(
            "Order confirmation has expired. Please preview your order again.",
            code="CONFIRMATION_EXPIRED",
        )
    if not hmac.compare_digest(confirmation.preview_hash, request.preview_hash):
        raise ConflictError(
            "preview_hash does not match the issued confirmation.",
            code="CONFIRMATION_HASH_MISMATCH",
        )

    # 4. Enforce ₹2,000 reconfirmation policy before placing order.
    if confirmation.requires_reconfirmation and not request.reconfirmed_above_threshold:
        raise GuardrailViolationError(
            code="RECONFIRMATION_REQUIRED_ABOVE_THRESHOLD",
            message=(
                "Order total exceeds INR 2000.00. Explicit reconfirmation "
                "(reconfirmed_above_threshold=true) is required."
            ),
            details={"threshold_paise": settings.reconfirm_threshold_paise, "total_paise": int(confirmation.total_paise)},
        )

    # 5. Re-validate active cart contents, version, live prices, restaurant status & guardrails.
    if cart.version != confirmation.cart_version:
        raise ConflictError(
            "Cart was modified after preview. Please generate a new order preview and confirm again.",
            code="STALE_CONFIRMATION",
        )

    restaurant, lines, hash_items, subtotal_paise, dietary_ok, allergen_ok, _ = _evaluate_cart_snapshot(
        db, user, cart
    )
    total_paise = subtotal_paise
    requires_reconfirmation = requires_threshold_reconfirmation(
        total_paise, settings.reconfirm_threshold_paise
    )

    live_hash = compute_preview_hash(
        user_id=user.user_id,
        cart_id=cart.id,
        cart_version=cart.version,
        restaurant_id=restaurant.id,
        items=hash_items,
        total_paise=total_paise,
        currency=settings.currency,
        requires_reconfirmation=requires_reconfirmation,
        delivery_address_id=(
            str(confirmation.snapshot_json["delivery_address"]["id"])
            if confirmation.snapshot_json.get("delivery_address")
            else None
        ),
    )
    if not hmac.compare_digest(live_hash, confirmation.preview_hash):
        raise ConflictError(
            "Cart contents or authoritative prices changed after preview. Please preview and confirm again.",
            code="STALE_CONFIRMATION",
        )

    if not dietary_ok or not allergen_ok:
        raise GuardrailViolationError(
            code="PROFILE_COMPLIANCE_FAILED",
            message="One or more cart items violate the authenticated user's dietary or allergen restrictions.",
        )

    if requires_reconfirmation and not request.reconfirmed_above_threshold:
        raise GuardrailViolationError(
            code="RECONFIRMATION_REQUIRED_ABOVE_THRESHOLD",
            message="Order total exceeds INR 2000.00; explicit reconfirmation is required.",
        )

    # 6. Atomic order creation with DB-backed uniqueness against concurrent duplicates.
    now = _utc_now()
    try:
        confirmation.consumed_at = now
        confirmation.reconfirmed_above_threshold = bool(request.reconfirmed_above_threshold)
        cart.status = "checked_out"
        cart.version += 1

        order = Order(
            user_id=user.user_id,
            cart_id=cart.id,
            restaurant_id=restaurant.id,
            confirmation_id=confirmation.id,
            idempotency_key=request.idempotency_key,
            status="placed",
            subtotal_paise=subtotal_paise,
            total_paise=total_paise,
            currency=settings.currency,
            is_simulated_status=False,
            delivery_address_snapshot=confirmation.snapshot_json.get("delivery_address"),
            preparation_estimate_minutes=confirmation.snapshot_json.get("preparation_estimate_minutes"),
        )
        db.add(order)
        db.flush()

        for line in lines:
            db.add(
                OrderItem(
                    order_id=order.id,
                    dish_id=line.dish_id,
                    dish_name_snapshot=line.dish_name,
                    quantity=line.quantity,
                    unit_price_snapshot_paise=line.unit_price.amount_paise,
                    line_total_paise=line.line_total.amount_paise,
                )
            )

        record_order_placed(
            db,
            order,
            actor_user_id=user.user_id,
            metadata={
                    "confirmation_id": confirmation.id,
                    "total_paise": total_paise,
                    "reconfirmed_above_threshold": bool(request.reconfirmed_above_threshold),
            },
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        existing = db.scalar(
            select(Order).where(
                Order.user_id == user.user_id,
                Order.idempotency_key == request.idempotency_key,
            )
        )
        if existing is not None and existing.confirmation_id == request.confirmation_id:
            return serialize_order(db, existing)
        raise ConflictError(
            "Order placement conflicted with a concurrent transaction.",
            code="ORDER_CONFLICT",
        ) from exc
    except Exception:
        db.rollback()
        raise

    return serialize_order(db, order)
