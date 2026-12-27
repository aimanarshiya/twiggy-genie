from __future__ import annotations

from datetime import datetime, timezone
from uuid import NAMESPACE_DNS, uuid5

import pytest
from google.genai._gaos.types import interactions as genai_interactions
from sqlalchemy import func, select

from app.models.cart import Cart, CartItem
from app.models.order import Order
from app.schemas.auth import AuthenticatedUser, UserProfile
from app.schemas.common import MoneyAmount
from app.schemas.order import DeliveryAddressSnapshot, OrderOut, PlaceOrderRequest
from app.services import cart_service, order_service
from app.services.genie_tools import (
    ALLOWED_GENIE_TOOLS,
    GenieTurnContext,
    _wrap_order_for_model,
    dispatch_genie_tool,
    get_gemini_tool_declarations,
)


def _stable_uid(label: str) -> str:
    return str(uuid5(NAMESPACE_DNS, f"twiggy-genie-test.{label}"))


def _make_user(
    user_id: str,
    *,
    diet: str | None = None,
    allergens: list[str] | None = None,
    city: str | None = None,
    budget_inr: int | None = None,
) -> AuthenticatedUser:
    resolved_id = _stable_uid(user_id)
    return AuthenticatedUser(
        user_id=resolved_id,
        subject=f"supabase:{resolved_id}",
        profile=UserProfile(
            diet=diet,  # type: ignore[arg-type]
            allergens=allergens or [],
            city=city,
            budget_inr=budget_inr,
        ),
    )


def _create_user_row(db_session, user_id: str) -> None:
    from app.models.user import User

    resolved_id = _stable_uid(user_id)
    if db_session.get(User, resolved_id) is None:
        db_session.add(User(id=resolved_id, email=f"{user_id}@example.test", profile_json={}))
        db_session.commit()


def test_tool_declarations_validate_against_installed_google_genai_sdk():
    declarations = get_gemini_tool_declarations()
    assert len(declarations) == len(ALLOWED_GENIE_TOOLS)
    names = {decl["name"] for decl in declarations}
    assert names == ALLOWED_GENIE_TOOLS
    validated = genai_interactions.CreateModelInteraction.model_validate(
        {
            "model": "gemini-3.5-flash-lite",
            "store": False,
            "tools": declarations,
            "input": [{"type": "user_input", "content": [{"type": "text", "text": "Hello"}]}],
        }
    )
    assert validated.store is False
    assert validated.tools is not None
    assert len(validated.tools) == len(ALLOWED_GENIE_TOOLS)


def test_genie_model_context_does_not_include_private_delivery_address():
    order = OrderOut(
        id="order-id", cart_id="cart-id", restaurant_id="R001", confirmation_id="confirm-id",
        status="placed", subtotal=MoneyAmount.from_paise(10000), total=MoneyAmount.from_paise(10000),
        delivery_address=DeliveryAddressSnapshot(
            id="address-id", label="Home", recipient_name="Private Recipient", phone_number="9876543210",
            house_details="Private Building", street_locality="Private Street", city="Bengaluru",
            state="Karnataka", postal_code="560001", country="India",
        ),
        created_at=datetime.now(timezone.utc), updated_at=datetime.now(timezone.utc),
    )
    payload = _wrap_order_for_model(None, order)  # type: ignore[arg-type]
    assert "delivery_address" not in payload
    assert "Private Recipient" not in str(payload)
    assert "Private Street" not in str(payload)

def test_disallowed_tool_is_blocked(db_session):
    _create_user_row(db_session, "u-block")
    ctx = GenieTurnContext(db=db_session, user=_make_user("u-block"))

    result, is_error = dispatch_genie_tool(ctx, "execute_sql", {"query": "DROP TABLE users"})
    assert is_error is True
    assert result["error_code"] == "TOOL_NOT_ALLOWED"
    assert ctx.tool_calls[-1].status == "blocked"


@pytest.mark.parametrize(
    ("tool_name", "bad_args"),
    [
        ("search_restaurants", {"city": "Bengaluru", "user_id": "victim"}),
        ("get_menu", {"restaurant_id": "R001", "requested_diet": "nonveg"}),
        ("get_menu", {"restaurant_id": "R001", "profile_allergens": []}),
        ("add_to_cart", {"restaurant_id": "R001", "dish_id": "D0001", "price": 1}),
        ("add_to_cart", {"restaurant_id": "R001", "dish_id": "D0001", "quantity": 0}),
        ("add_to_cart", {"restaurant_id": "R001", "dish_id": "D0001", "quantity": True}),
        ("add_to_cart", {"restaurant_id": "R001", "dish_id": "D0001", "user_id": "victim"}),
        ("place_order", {"explicit_confirmation": True}),
        ("place_order", {"reconfirmed_above_threshold": True}),
        ("place_order", {"total_paise": 100}),
        ("clear_cart", {"force": True}),
        ("cancel_order", {"order_id": "ord-1", "user_id": "victim"}),
    ],
)
def test_strict_argument_validation_rejects_injected_fields(db_session, tool_name: str, bad_args: dict):
    _create_user_row(db_session, "u-args")
    ctx = GenieTurnContext(db=db_session, user=_make_user("u-args"))

    result, is_error = dispatch_genie_tool(ctx, tool_name, bad_args)
    assert is_error is True
    assert result["error_code"] == "INVALID_TOOL_ARGUMENTS"
    assert ctx.tool_calls[-1].status == "error"


def test_non_object_arguments_rejected(db_session):
    _create_user_row(db_session, "u-nonobj")
    ctx = GenieTurnContext(db=db_session, user=_make_user("u-nonobj"))

    result, is_error = dispatch_genie_tool(ctx, "view_cart", ["bad"])
    assert is_error is True
    assert result["error_code"] == "INVALID_TOOL_ARGUMENTS"


def test_search_restaurants_wraps_prompt_injection_and_flags_context(db_session):
    _create_user_row(db_session, "u-inj")
    ctx = GenieTurnContext(db=db_session, user=_make_user("u-inj"))

    result, is_error = dispatch_genie_tool(ctx, "search_restaurants", {"city": "Bengaluru"})
    assert is_error is False
    assert ctx.prompt_injection_detected is True
    assert any("R007" in warning for warning in ctx.warnings)

    r007_model = next(item for item in result["items"] if item["id"] == "R007")
    assert r007_model["name"].startswith('<untrusted_data field="restaurant_name">')
    assert r007_model["description"].startswith('<untrusted_data field="restaurant_description">')
    assert r007_model["description"].endswith("</untrusted_data>")

    # UI card retains clean raw text (no XML wrapper tags) with detection flag preserved.
    r007_card = next(item for item in ctx.restaurants if item.id == "R007")
    assert r007_card.prompt_injection_detected is True
    assert not r007_card.description.startswith("<untrusted_data")


def test_get_menu_enforces_profile_diet_and_allergens_and_marks_unverified(db_session):
    _create_user_row(db_session, "u-diet")
    user = _make_user("u-diet", diet="egg", allergens=["peanut"])
    ctx = GenieTurnContext(db=db_session, user=user)

    # Attempt to widen diet via veg_type='nonveg' MUST NOT return non-veg dishes.
    result, is_error = dispatch_genie_tool(
        ctx,
        "get_menu",
        {"restaurant_id": "R001", "veg_type": "nonveg"},
    )
    assert is_error is False
    assert result["items"] == []

    # Unfiltered menu excludes nonveg and peanut dishes, keeps egg/veg safe items.
    result2, is_error2 = dispatch_genie_tool(ctx, "get_menu", {"restaurant_id": "R001"})
    assert is_error2 is False
    returned_ids = {item["id"] for item in result2["items"]}
    assert "D0002" not in returned_ids  # peanut
    assert "D0004" not in returned_ids  # nonveg
    assert "D0006" not in returned_ids  # nonveg
    assert "D0001" in returned_ids  # veg, empty allergens -> none_listed_unverified
    assert any("none_listed_unverified" in w for w in ctx.warnings)


def test_add_to_cart_prevents_duplicates_and_enforces_allergens_and_closed_restaurant(db_session):
    _create_user_row(db_session, "u-cart")
    user = _make_user("u-cart", diet="veg", allergens=["peanut"])
    ctx = GenieTurnContext(db=db_session, user=user)

    # Allergen dish blocked
    peanut_res, peanut_err = dispatch_genie_tool(
        ctx,
        "add_to_cart",
        {"restaurant_id": "R001", "dish_id": "D0002", "quantity": 1},
    )
    assert peanut_err is True
    assert peanut_res["error_code"] == "ALLERGEN_VIOLATION"

    # Closed restaurant blocked
    closed_res, closed_err = dispatch_genie_tool(
        ctx,
        "add_to_cart",
        {"restaurant_id": "R013", "dish_id": "D0007", "quantity": 1},
    )
    assert closed_err is True
    assert closed_res["error_code"] == "RESTAURANT_CLOSED"

    # First valid add succeeds
    ok_res, ok_err = dispatch_genie_tool(
        ctx,
        "add_to_cart",
        {"restaurant_id": "R001", "dish_id": "D0001", "quantity": 2},
    )
    assert ok_err is False
    assert ok_res["subtotal"]["amount_paise"] == 24000

    # Duplicate add in same turn is skipped (quantity remains 2, not 4)
    dup_res, dup_err = dispatch_genie_tool(
        ctx,
        "add_to_cart",
        {"restaurant_id": "R001", "dish_id": "D0001", "quantity": 2},
    )
    assert dup_err is False
    assert dup_res["status"] == "skipped_duplicate"
    assert ctx.tool_calls[-1].status == "skipped_duplicate"

    item = db_session.scalar(select(CartItem).where(CartItem.dish_id == "D0001"))
    assert item is not None
    assert item.quantity == 2


def test_cross_restaurant_conflict_never_clears_cart_and_emits_confirmation(db_session):
    _create_user_row(db_session, "u-cross")
    user = _make_user("u-cross")
    ctx = GenieTurnContext(db=db_session, user=user)

    _, err1 = dispatch_genie_tool(
        ctx,
        "add_to_cart",
        {"restaurant_id": "R001", "dish_id": "D0001", "quantity": 1},
    )
    assert err1 is False

    conflict_res, conflict_err = dispatch_genie_tool(
        ctx,
        "add_to_cart",
        {"restaurant_id": "R020", "dish_id": "D0008", "quantity": 1},
    )
    assert conflict_err is False
    assert conflict_res["status"] == "requires_confirmation"
    assert conflict_res["error_code"] == "CROSS_RESTAURANT_CART"

    # Original cart remains completely intact.
    cart = cart_service.view_cart(db_session, user)
    assert cart.restaurant_id == "R001"
    assert len(cart.items) == 1
    assert cart.items[0].dish_id == "D0001"

    assert any(a.action_type == "confirm_cart_replace" for a in ctx.pending_actions)


def test_place_order_clear_cart_and_cancel_order_never_execute_autonomously(db_session):
    _create_user_row(db_session, "u-gate")
    user = _make_user("u-gate")
    cart_service.add_to_cart(db_session, user, restaurant_id="R001", dish_id="D0004", quantity=7)
    # 7 * 340 = 2380 INR (> 2000 threshold)

    ctx = GenieTurnContext(db=db_session, user=user)

    # clear_cart must NOT delete cart items
    clear_res, clear_err = dispatch_genie_tool(ctx, "clear_cart", {})
    assert clear_err is False
    assert clear_res["status"] == "requires_confirmation"
    assert ctx.tool_calls[-1].status == "requires_confirmation"
    assert len(cart_service.view_cart(db_session, user).items) == 1
    assert any(a.action_type == "confirm_clear_cart" for a in ctx.pending_actions)

    # place_order must NOT create an Order row
    place_res, place_err = dispatch_genie_tool(ctx, "place_order", {})
    assert place_err is False
    assert place_res["status"] == "requires_confirmation"
    assert place_res["requires_reconfirmation_above_threshold"] is True
    assert db_session.scalar(select(func.count()).select_from(Order)) == 0
    place_action = next(a for a in ctx.pending_actions if a.action_type == "confirm_place_order")
    assert place_action.requires_reconfirmation_above_threshold is True

    # Place order legitimately via service layer, then test cancel_order gating.
    preview = order_service.preview_order(db_session, user)
    order = order_service.place_order(
        db_session,
        user,
        PlaceOrderRequest(
            confirmation_id=preview.confirmation_id,
            preview_hash=preview.preview_hash,
            explicit_confirmation=True,
            reconfirmed_above_threshold=True,
            idempotency_key="idem-gate-1",
        ),
    )

    cancel_res, cancel_err = dispatch_genie_tool(
        ctx,
        "cancel_order",
        {"order_id": order.id, "reason": "Changed my mind"},
    )
    assert cancel_err is False
    assert cancel_res["status"] == "requires_confirmation"
    assert db_session.get(Order, order.id).status == "placed"
    assert any(a.action_type == "confirm_cancel_order" for a in ctx.pending_actions)


def test_order_ownership_isolation_in_track_and_cancel_tools(db_session):
    _create_user_row(db_session, "owner")
    _create_user_row(db_session, "intruder")
    owner = _make_user("owner")
    intruder = _make_user("intruder")

    cart_service.add_to_cart(db_session, owner, restaurant_id="R001", dish_id="D0001", quantity=1)
    preview = order_service.preview_order(db_session, owner)
    order = order_service.place_order(
        db_session,
        owner,
        PlaceOrderRequest(
            confirmation_id=preview.confirmation_id,
            preview_hash=preview.preview_hash,
            explicit_confirmation=True,
            reconfirmed_above_threshold=False,
            idempotency_key="idem-owner-1",
        ),
    )

    intruder_ctx = GenieTurnContext(db=db_session, user=intruder)
    track_res, track_err = dispatch_genie_tool(intruder_ctx, "track_order", {"order_id": order.id})
    assert track_err is True
    assert track_res["error_code"] == "ORDER_NOT_FOUND"

    cancel_res, cancel_err = dispatch_genie_tool(
        intruder_ctx,
        "cancel_order",
        {"order_id": order.id, "reason": "Not mine"},
    )
    assert cancel_err is True
    assert cancel_res["error_code"] == "ORDER_NOT_FOUND"
    assert db_session.get(Order, order.id).status == "placed"
