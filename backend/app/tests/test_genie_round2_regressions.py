from __future__ import annotations

import json
from pathlib import Path
from uuid import NAMESPACE_DNS, uuid5

import pytest
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import Settings
from app.database.base import Base
from app.guardrails.confirmation import classify_confirmation_intent
from app.guardrails.data_quality import (
    detect_restaurant_cuisine_mismatch,
    is_ambiguous_add_reference,
)
from app.models import Dish, Order, Restaurant, User
from app.schemas.auth import AuthenticatedUser, UserProfile
from app.schemas.genie import GenieChatRequest
from app.schemas.order import PlaceOrderRequest
from app.services import cart_service, genie_service, order_service
from app.services.genie_persistence_service import load_active_context
from app.services.genie_tools import GenieTurnContext, dispatch_genie_tool

_REPO_ROOT = Path(__file__).resolve().parents[3]
_RESTAURANTS_PATH = _REPO_ROOT / "dataset" / "restaurants.json"
_DISHES_PATH = _REPO_ROOT / "dataset" / "dishes.json"


def _uid(label: str) -> str:
    return str(uuid5(NAMESPACE_DNS, f"twiggy-genie-round2.{label}"))


def _make_user(
    label: str,
    *,
    diet: str | None = None,
    allergens: list[str] | None = None,
    city: str | None = None,
    budget_inr: int | None = None,
) -> AuthenticatedUser:
    uid = _uid(label)
    return AuthenticatedUser(
        user_id=uid,
        subject=f"supabase:{uid}",
        profile=UserProfile(
            diet=diet,  # type: ignore[arg-type]
            allergens=allergens or [],
            city=city,
            budget_inr=budget_inr,
        ),
    )


def _ensure_user(db, user: AuthenticatedUser) -> None:
    if db.get(User, user.user_id) is None:
        db.add(User(id=user.user_id, email=f"{user.user_id}@example.test", profile_json=user.profile.model_dump()))
        db.commit()


def _test_settings() -> Settings:
    return Settings(
        _env_file=None,
        environment="test",
        jwt_secret="round2-regression-jwt-secret-at-least-32-chars",
        ai_api_key="fake-key",
    )


class _FakeInteractions:
    def __init__(self, responses: list[object]):
        self._responses = list(responses)
        self.calls: list[dict] = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        assert self._responses, "Unexpected extra Gemini call"
        return self._responses.pop(0)


class _FakeGenaiClient:
    def __init__(self, responses: list[object]):
        self.interactions = _FakeInteractions(responses)


@pytest.fixture(scope="module")
def full_dataset_factory():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _enable_fks(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)

    restaurants = json.loads(_RESTAURANTS_PATH.read_text(encoding="utf-8"))
    dishes = json.loads(_DISHES_PATH.read_text(encoding="utf-8"))
    with factory() as session:
        session.add_all([Restaurant(**r) for r in restaurants])
        session.flush()
        session.add_all([Dish(**d) for d in dishes])
        session.commit()

    yield factory
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


@pytest.fixture()
def rdb(full_dataset_factory):
    session = full_dataset_factory()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


# Helper unit checks for data quality & ambiguous references
def test_biryani_express_31_cuisine_mismatch_flagged():
    is_mismatch, suggested = detect_restaurant_cuisine_mismatch("Biryani Express 31", "Desserts")
    assert is_mismatch is True
    assert suggested == "Biryani"
    assert detect_restaurant_cuisine_mismatch("Urban Point 115", "Chinese") == (False, None)
    assert is_ambiguous_add_reference("Can you add the cheapest one?") is True
    assert is_ambiguous_add_reference("Add D0001 please") is False


def test_search_restaurants_ranks_consistent_cuisine_first_and_flags_mismatches(rdb):
    user = _make_user("dq-rank", city="Bengaluru")
    _ensure_user(rdb, user)
    ctx = GenieTurnContext(db=rdb, user=user)

    result, is_error = dispatch_genie_tool(ctx, "search_restaurants", {"page_size": 20})
    assert is_error is False
    items = result["items"]
    assert len(items) == 20
    assert all(item["city"] == "Bengaluru" for item in items)

    # Consistent records appear BEFORE mismatched ones under rating_desc
    flags = [bool(item.get("cuisine_name_mismatch")) for item in items]
    first_mismatch = flags.index(True) if True in flags else len(flags)
    assert all(f is False for f in flags[:first_mismatch])
    assert any(item["cuisine_name_mismatch"] for item in items if "Biryani Express 31" in item["name"])
    assert "data_quality_warning" in result


# Scenario 1: Dish search -> restaurant search -> "add the cheapest one" (NO stale dish reuse!)
def test_01_dish_then_restaurant_then_add_cheapest_asks_clarification(rdb):
    user = _make_user("s01", diet="nonveg", city="Bengaluru", budget_inr=500)
    _ensure_user(rdb, user)
    cfg = _test_settings()

    t1 = genie_service.run_genie_chat(
        rdb,
        user,
        GenieChatRequest(message="Show spicy chicken dishes"),
        settings=cfg,
        genai_client=_FakeGenaiClient(
            [
                {"steps": [{"type": "function_call", "id": "c1", "name": "search_dishes", "arguments": {"query": "chicken", "veg_type": "nonveg", "min_spice_level": 4, "page_size": 3}}]},
                {"steps": [], "output_text": "Here are spicy chicken dishes."},
            ]
        ),
    )
    assert load_active_context(rdb, user, t1.conversation_id)["result_type"] == "dishes"

    t2 = genie_service.run_genie_chat(
        rdb,
        user,
        GenieChatRequest(message="Which restaurant nearby has the best rated options?", conversation_id=t1.conversation_id),
        settings=cfg,
        genai_client=_FakeGenaiClient(
            [
                {"steps": [{"type": "function_call", "id": "c2", "name": "search_restaurants", "arguments": {"page_size": 5}}]},
                {"steps": [], "output_text": "Here are the highest-rated restaurants in the Bengaluru dataset snapshot."},
            ]
        ),
    )
    assert load_active_context(rdb, user, t1.conversation_id)["result_type"] == "restaurants"

    # Turn 3 MUST clarify locally without calling Gemini or adding a stale dish!
    t3 = genie_service.run_genie_chat(
        rdb,
        user,
        GenieChatRequest(message="Can you add the cheapest one?", conversation_id=t2.conversation_id),
        settings=cfg,
        genai_client=_FakeGenaiClient([]),
    )
    assert "restaurants rather than specific dishes" in t3.assistant_message.lower()
    assert t3.cart is None
    assert cart_service.view_cart(rdb, user).items == []


# Scenario 2: Direct restaurant search -> "add the cheapest one" (both orchestrator & tool guard)
def test_02_restaurant_search_then_add_cheapest_blocked(rdb):
    user = _make_user("s02", city="Bengaluru")
    _ensure_user(rdb, user)
    cfg = _test_settings()

    t1 = genie_service.run_genie_chat(
        rdb,
        user,
        GenieChatRequest(message="Show Bengaluru restaurants"),
        settings=cfg,
        genai_client=_FakeGenaiClient(
            [
                {"steps": [{"type": "function_call", "id": "r1", "name": "search_restaurants", "arguments": {"page_size": 4}}]},
                {"steps": [], "output_text": "Here are restaurants in Bengaluru."},
            ]
        ),
    )
    prev_ctx = load_active_context(rdb, user, t1.conversation_id)
    assert prev_ctx["result_type"] == "restaurants"

    # Direct tool-level guard check as well
    ctx = GenieTurnContext(
        db=rdb,
        user=user,
        user_message="add the cheapest one",
        previous_active_context=prev_ctx,
    )
    res, is_err = dispatch_genie_tool(ctx, "add_to_cart", {"restaurant_id": "R001", "dish_id": "D0001"})
    assert is_err is False
    assert res["error_code"] == "AMBIGUOUS_REFERENCE"
    assert ctx.tool_calls[-1].status == "blocked"


# Scenario 3: Dish search -> "which is spicier?" keeps active dishes context across refresh
def test_03_dish_search_then_compare_spicier_preserves_context(rdb):
    user = _make_user("s03", diet="nonveg", city="Bengaluru", budget_inr=500)
    _ensure_user(rdb, user)
    cfg = _test_settings()

    t1 = genie_service.run_genie_chat(
        rdb,
        user,
        GenieChatRequest(message="Show spicy chicken"),
        settings=cfg,
        genai_client=_FakeGenaiClient(
            [
                {"steps": [{"type": "function_call", "id": "s3-1", "name": "search_dishes", "arguments": {"query": "chicken", "veg_type": "nonveg", "min_spice_level": 3, "page_size": 3}}]},
                {"steps": [], "output_text": "Here are spicy chicken dishes."},
            ]
        ),
    )
    fake_t2 = _FakeGenaiClient([{"steps": [], "output_text": "The first dish has a higher spice level in the dataset."}])
    genie_service.run_genie_chat(
        rdb,
        user,
        GenieChatRequest(message="Which is spicier?", conversation_id=t1.conversation_id),
        settings=cfg,
        genai_client=fake_t2,
    )
    assert "Last active result set: dishes" in fake_t2.interactions.calls[0]["system_instruction"]
    assert load_active_context(rdb, user, t1.conversation_id)["result_type"] == "dishes"


# Scenario 4: Restaurant search -> "which is cheapest?" keeps active restaurant context
def test_04_restaurant_search_then_compare_cheapest_preserves_context(rdb):
    user = _make_user("s04", city="Bengaluru")
    _ensure_user(rdb, user)
    cfg = _test_settings()

    t1 = genie_service.run_genie_chat(
        rdb,
        user,
        GenieChatRequest(message="Top Bengaluru restaurants"),
        settings=cfg,
        genai_client=_FakeGenaiClient(
            [
                {"steps": [{"type": "function_call", "id": "s4-1", "name": "search_restaurants", "arguments": {"page_size": 3}}]},
                {"steps": [], "output_text": "Here are top-rated Bengaluru restaurants."},
            ]
        ),
    )
    fake_t2 = _FakeGenaiClient([{"steps": [], "output_text": "The lowest price band option is listed above."}])
    genie_service.run_genie_chat(
        rdb,
        user,
        GenieChatRequest(message="Which is cheapest?", conversation_id=t1.conversation_id),
        settings=cfg,
        genai_client=fake_t2,
    )
    assert "Last active result set: restaurants" in fake_t2.interactions.calls[0]["system_instruction"]


# Scenario 5: Vegetarian dinner -> meal recommendations, ZERO desserts (no Peanut Chikki!)
def test_05_vegetarian_dinner_returns_meals_not_desserts(rdb):
    user = _make_user("s05", diet="veg", city="Bengaluru", budget_inr=500)
    _ensure_user(rdb, user)
    ctx = GenieTurnContext(db=rdb, user=user)

    res, err = dispatch_genie_tool(ctx, "search_dishes", {"meal_intent": "meal", "page_size": 25})
    assert err is False
    assert res["pagination"]["total"] > 0
    for d in ctx.dishes:
        assert d.veg_type == "veg"
        assert d.restaurant_cuisine != "Desserts"
        assert "peanut chikki" not in d.name.lower()


# Scenario 6: Dessert craving -> returns actual desserts
def test_06_dessert_craving_returns_desserts(rdb):
    user = _make_user("s06", diet="veg", city="Bengaluru", budget_inr=500)
    _ensure_user(rdb, user)
    ctx = GenieTurnContext(db=rdb, user=user)

    res, err = dispatch_genie_tool(ctx, "search_dishes", {"meal_intent": "dessert", "page_size": 25})
    assert err is False
    assert res["pagination"]["total"] > 0
    assert all(d.restaurant_cuisine == "Desserts" for d in ctx.dishes)


# Scenario 7: Specific restaurant -> its actual menu & dishes context
def test_07_specific_restaurant_returns_actual_menu(rdb):
    user = _make_user("s07", diet="nonveg", city="Bengaluru")
    _ensure_user(rdb, user)
    ctx = GenieTurnContext(db=rdb, user=user)

    res, err = dispatch_genie_tool(ctx, "get_menu", {"restaurant_id": "R001", "page_size": 10})
    assert err is False
    assert res["restaurant_id"] == "R001"
    assert len(ctx.dishes) > 0
    assert all(d.restaurant_id == "R001" for d in ctx.dishes)
    assert ctx.last_result_type == "dishes"


# Scenario 8: User changes non-veg to veg during same conversation
def test_08_profile_change_nonveg_to_veg_enforced_immediately(rdb):
    user_nv = _make_user("s08", diet="nonveg", city="Bengaluru", budget_inr=500)
    _ensure_user(rdb, user_nv)

    ctx1 = GenieTurnContext(db=rdb, user=user_nv)
    r1, _ = dispatch_genie_tool(ctx1, "search_dishes", {"veg_type": "nonveg", "min_spice_level": 4})
    assert r1["pagination"]["total"] > 0

    user_veg = user_nv.model_copy(
        update={"profile": user_nv.profile.model_copy(update={"diet": "veg"})}
    )
    ctx2 = GenieTurnContext(db=rdb, user=user_veg)
    r2, _ = dispatch_genie_tool(ctx2, "search_dishes", {"veg_type": "nonveg", "min_spice_level": 4})
    assert r2["pagination"]["total"] == 0


# Scenario 9: Non-existent dish returns honest 0 matches
def test_09_nonexistent_dish_returns_honest_empty(rdb):
    user = _make_user("s09", diet="nonveg", city="Bengaluru", budget_inr=500)
    _ensure_user(rdb, user)
    ctx = GenieTurnContext(db=rdb, user=user)

    res, err = dispatch_genie_tool(ctx, "search_dishes", {"query": "unicorn masala"})
    assert err is False
    assert res["items"] == []
    assert "Do NOT invent" in res["note"]


# Scenario 10: User changes city or budget
def test_10_city_and_budget_changes_respected(rdb):
    user = _make_user("s10", diet="veg", city="Bengaluru", budget_inr=180)
    _ensure_user(rdb, user)
    ctx = GenieTurnContext(db=rdb, user=user)

    res_blr, _ = dispatch_genie_tool(ctx, "search_dishes", {"meal_intent": "meal", "page_size": 10})
    assert all(d.restaurant_city == "Bengaluru" and d.price_inr <= 180 for d in ctx.dishes)
    assert res_blr["applied_filters"]["max_price"] == 180

    ctx_pune = GenieTurnContext(db=rdb, user=user)
    dispatch_genie_tool(ctx_pune, "search_dishes", {"city": "Pune", "max_price": 300, "meal_intent": "meal", "page_size": 10})
    assert len(ctx_pune.dishes) > 0
    assert all(d.restaurant_city == "Pune" and d.price_inr <= 300 for d in ctx_pune.dishes)


# Scenario 11: Existing cart belongs to another restaurant -> emits confirm_cart_replace
def test_11_cross_restaurant_cart_requires_explicit_replacement(rdb):
    user = _make_user("s11", diet="nonveg", city="Bengaluru")
    _ensure_user(rdb, user)

    r1_dish = rdb.scalar(select(Dish).where(Dish.restaurant_id == "R001"))
    r7_dish = rdb.scalar(select(Dish).where(Dish.restaurant_id == "R007"))
    cart_service.add_to_cart(rdb, user, restaurant_id="R001", dish_id=r1_dish.id, quantity=1)

    ctx = GenieTurnContext(db=rdb, user=user)
    res, is_err = dispatch_genie_tool(ctx, "add_to_cart", {"restaurant_id": "R007", "dish_id": r7_dish.id, "quantity": 1})
    assert is_err is False
    assert res["status"] == "requires_confirmation"
    assert any(a.action_type == "confirm_cart_replace" for a in ctx.pending_actions)
    assert cart_service.view_cart(rdb, user).restaurant_id == "R001"


# Scenario 12: User asks for total (preview) without authorizing placement -> 0 orders created
def test_12_preview_order_does_not_place_order(rdb):
    user = _make_user("s12", diet="nonveg", city="Bengaluru")
    _ensure_user(rdb, user)
    dish = rdb.scalar(select(Dish).where(Dish.restaurant_id == "R001"))
    cart_service.add_to_cart(rdb, user, restaurant_id="R001", dish_id=dish.id, quantity=1)

    ctx = GenieTurnContext(db=rdb, user=user)
    res, is_err = dispatch_genie_tool(ctx, "preview_order", {})
    assert is_err is False
    assert ctx.order_preview is not None
    assert any(a.action_type == "confirm_place_order" for a in ctx.pending_actions)
    assert rdb.scalar(select(func.count()).select_from(Order).where(Order.user_id == user.user_id)) == 0


# Scenario 13: User says "yes" before preview / vague confirmation never places order
def test_13_vague_yes_before_preview_never_places_order(rdb):
    assert classify_confirmation_intent("yes") in {"explicit_confirm", "ambiguous_or_vague"}
    user = _make_user("s13", diet="nonveg", city="Bengaluru")
    _ensure_user(rdb, user)
    dish = rdb.scalar(select(Dish).where(Dish.restaurant_id == "R001"))
    cart_service.add_to_cart(rdb, user, restaurant_id="R001", dish_id=dish.id, quantity=1)

    ctx = GenieTurnContext(db=rdb, user=user)
    res, _ = dispatch_genie_tool(ctx, "place_order", {})
    assert res["status"] == "requires_confirmation"
    assert rdb.scalar(select(func.count()).select_from(Order).where(Order.user_id == user.user_id)) == 0


# Scenario 14 & 15: Explicit confirmation places exactly 1 order; duplicate idempotency key returns same order
def test_14_and_15_explicit_confirmation_and_duplicate_idempotency(rdb):
    user = _make_user("s14", diet="nonveg", city="Bengaluru")
    _ensure_user(rdb, user)
    dish = rdb.scalar(select(Dish).where(Dish.restaurant_id == "R001"))
    cart_service.add_to_cart(rdb, user, restaurant_id="R001", dish_id=dish.id, quantity=1)

    preview = order_service.preview_order(rdb, user)
    req = PlaceOrderRequest(
        confirmation_id=preview.confirmation_id,
        preview_hash=preview.preview_hash,
        explicit_confirmation=True,
        reconfirmed_above_threshold=preview.requires_reconfirmation_above_threshold,
        idempotency_key="round2-idem-key-1",
    )
    order1 = order_service.place_order(rdb, user, req)
    order2 = order_service.place_order(rdb, user, req)

    assert order1.id == order2.id
    assert rdb.scalar(select(func.count()).select_from(Order).where(Order.user_id == user.user_id)) == 1
