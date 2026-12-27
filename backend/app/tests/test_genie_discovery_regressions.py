from __future__ import annotations

import json
from pathlib import Path
from uuid import NAMESPACE_DNS, uuid5

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import Settings
from app.database.base import Base
from app.models import Dish, Restaurant, User
from app.schemas.auth import AuthenticatedUser, UserProfile
from app.schemas.genie import GenieChatRequest
from app.services import genie_service, menu_service
from app.services.genie_tools import GenieTurnContext, dispatch_genie_tool

_REPO_ROOT = Path(__file__).resolve().parents[3]
_RESTAURANTS_PATH = _REPO_ROOT / "dataset" / "restaurants.json"
_DISHES_PATH = _REPO_ROOT / "dataset" / "dishes.json"


def _uid(label: str) -> str:
    return str(uuid5(NAMESPACE_DNS, f"twiggy-genie-discovery.{label}"))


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


@pytest.fixture(scope="module")
def full_dataset_session_factory():
    """Load the actual 120 restaurants and 3,000 dishes into an isolated in-memory SQLite DB."""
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
def dataset_db(full_dataset_session_factory):
    session = full_dataset_session_factory()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


def _ensure_user(db, user: AuthenticatedUser) -> None:
    if db.get(User, user.user_id) is None:
        db.add(User(id=user.user_id, email=f"{user.user_id}@example.test", profile_json=user.profile.model_dump()))
        db.commit()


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


# A. Non-veg + very spicy + no dairy + Bengaluru + ₹500
def test_a_nonveg_very_spicy_no_dairy_bengaluru_budget_500(dataset_db):
    user = _make_user("a-nonveg", diet="nonveg", allergens=["dairy"], city="Bengaluru", budget_inr=500)
    _ensure_user(dataset_db, user)
    ctx = GenieTurnContext(db=dataset_db, user=user)

    result, is_error = dispatch_genie_tool(
        ctx,
        "search_dishes",
        {"veg_type": "nonveg", "min_spice_level": 4, "page_size": 25},
    )
    assert is_error is False
    assert result["pagination"]["total"] == 22  # Verified open BLR matches in real dataset
    assert len(ctx.dishes) == 22

    # Never returns Peanut Chikki, veg, Jain, low-spice, dairy, out-of-budget, or wrong city
    for dish in ctx.dishes:
        assert "peanut chikki" not in dish.name.lower()
        assert dish.veg_type == "nonveg"
        assert dish.jain_friendly is False
        assert dish.spice_level >= 4
        assert dish.price_inr <= 500
        assert dish.restaurant_city == "Bengaluru"
        assert dish.restaurant_is_open is True
        assert "dairy" not in [a.lower() for a in dish.allergens]
        assert dish.allergen_data_status != "unknown"

    # Declared allergen dishes must be ranked BEFORE unverified empty allergen lists
    statuses = [d.allergen_data_status for d in ctx.dishes]
    first_unverified = statuses.index("none_listed_unverified") if "none_listed_unverified" in statuses else len(statuses)
    assert all(s == "declared" for s in statuses[:first_unverified])
    assert any(d.spice_level == 5 for d in ctx.dishes)


# B. Vegetarian request must never return non-vegetarian dishes
def test_b_vegetarian_profile_never_returns_nonveg_even_if_model_requests_nonveg(dataset_db):
    user = _make_user("b-veg", diet="veg", city="Bengaluru", budget_inr=500)
    _ensure_user(dataset_db, user)
    ctx = GenieTurnContext(db=dataset_db, user=user)

    result, is_error = dispatch_genie_tool(
        ctx,
        "search_dishes",
        {"veg_type": "nonveg", "min_spice_level": 4},
    )
    assert is_error is False
    assert result["pagination"]["total"] == 0
    assert ctx.dishes == []

    # Without conflicting veg_type, returns strictly vegetarian dishes
    ctx2 = GenieTurnContext(db=dataset_db, user=user)
    res2, err2 = dispatch_genie_tool(ctx2, "search_dishes", {"min_spice_level": 3, "page_size": 20})
    assert err2 is False
    assert res2["pagination"]["total"] > 0
    assert all(d.veg_type == "veg" for d in ctx2.dishes)


# C. Jain request must never return incompatible dishes
def test_c_jain_profile_only_returns_jain_friendly_veg_dishes(dataset_db):
    user = _make_user("c-jain", diet="jain", city="Bengaluru", budget_inr=500)
    _ensure_user(dataset_db, user)
    ctx = GenieTurnContext(db=dataset_db, user=user)

    result, is_error = dispatch_genie_tool(ctx, "search_dishes", {"page_size": 25})
    assert is_error is False
    assert result["pagination"]["total"] > 0
    for dish in ctx.dishes:
        assert dish.veg_type == "veg"
        assert dish.jain_friendly is True


# D. Specific dish search: "prawns biryani" returns honest 0 matches (no unrelated fallback)
def test_d_specific_dish_search_prawns_biryani_returns_honest_empty(dataset_db):
    user = _make_user("d-prawns", diet="nonveg", city="Bengaluru", budget_inr=500)
    _ensure_user(dataset_db, user)
    ctx = GenieTurnContext(db=dataset_db, user=user)

    result, is_error = dispatch_genie_tool(ctx, "search_dishes", {"query": "prawns biryani"})
    assert is_error is False
    assert result["items"] == []
    assert result["pagination"]["total"] == 0
    assert "note" in result
    assert "Do NOT invent" in result["note"]

    # Plural normalization: "prawns" alone matches "Prawn Curry" across cities when opted in
    ctx2 = GenieTurnContext(db=dataset_db, user=user)
    res2, err2 = dispatch_genie_tool(
        ctx2,
        "search_dishes",
        {"query": "prawns", "include_other_cities": True, "ignore_budget": True, "page_size": 5},
    )
    assert err2 is False
    assert res2["pagination"]["total"] > 0
    assert all("prawn" in d.name.lower() for d in ctx2.dishes)


# E. Out-of-budget dish must not be silently recommended
def test_e_out_of_budget_dishes_excluded_by_default(dataset_db):
    user = _make_user("e-budget", diet="nonveg", city="Bengaluru", budget_inr=200)
    _ensure_user(dataset_db, user)
    ctx = GenieTurnContext(db=dataset_db, user=user)

    result, is_error = dispatch_genie_tool(
        ctx,
        "search_dishes",
        {"veg_type": "nonveg", "min_spice_level": 4, "page_size": 25},
    )
    assert is_error is False
    assert all(d.price_inr <= 200 for d in ctx.dishes)
    assert result["applied_filters"]["max_price"] == 200


# F. Empty or unknown allergen information must never be treated as allergen-free
def test_f_unknown_and_empty_allergens_handled_conservatively(db_session):
    # Inject a dish with malformed/unknown allergen data in isolated fixture DB
    bad_dish = Dish(
        id="D9999",
        restaurant_id="R001",
        name="Mystery Spice Curry",
        veg_type="nonveg",
        jain_friendly=False,
        spice_level=5,
        allergens="unknown-text",  # malformed -> allergen_data_status="unknown"
        price=250,
        prep_minutes=15,
        rating=4.9,
    )
    db_session.add(bad_dish)
    db_session.commit()

    # Unknown allergen data MUST be excluded for allergen-restricted user
    res = menu_service.search_dishes(
        db_session,
        city="Bengaluru",
        profile_allergens=["dairy"],
    )
    assert all(d.id != "D9999" for d in res.items)
    assert all(d.allergen_data_status != "unknown" for d in res.items)

    # Empty allergen list ("D0001") MUST be marked none_listed_unverified and excluded under strict mode
    strict_res = menu_service.search_dishes(
        db_session,
        city="Bengaluru",
        profile_allergens=["dairy"],
        strict_allergen_verification=True,
    )
    assert all(d.id != "D0001" for d in strict_res.items)
    assert all(d.allergen_data_status == "declared" for d in strict_res.items)


# G. Restaurant city default & strict cuisine metadata preservation
def test_restaurant_search_defaults_to_customer_city(dataset_db):
    user = _make_user("g-city", diet="nonveg", city="Bengaluru", budget_inr=500)
    _ensure_user(dataset_db, user)
    ctx = GenieTurnContext(db=dataset_db, user=user)

    result, is_error = dispatch_genie_tool(ctx, "search_restaurants", {"page_size": 20})
    assert is_error is False
    assert result["applied_city"] == "Bengaluru"
    assert len(ctx.restaurants) == 20
    assert all(r.city == "Bengaluru" for r in ctx.restaurants)


# H. Tool-round limit yields useful grounded partial response (never internal error copy)
def test_h_tool_round_limit_returns_useful_partial_response_and_dedupes_calls(dataset_db):
    user = _make_user("h-limit", diet="nonveg", allergens=["dairy"], city="Bengaluru", budget_inr=500)
    _ensure_user(dataset_db, user)

    settings = Settings(
        _env_file=None,
        environment="test",
        jwt_secret="genie-discovery-test-secret-at-least-32-chars",
        genie_max_tool_rounds=1,
        ai_api_key="fake-key",
    )
    fake_client = _FakeGenaiClient(
        [
            {
                "steps": [
                    {
                        "type": "function_call",
                        "id": "call-1",
                        "name": "search_dishes",
                        "arguments": {"veg_type": "nonveg", "min_spice_level": 4, "page_size": 5},
                    }
                ]
            },
            {
                "steps": [
                    {
                        "type": "function_call",
                        "id": "call-2",
                        "name": "search_dishes",
                        "arguments": {"veg_type": "nonveg", "min_spice_level": 4, "page_size": 5},
                    }
                ]
            },
        ]
    )

    resp = genie_service.run_genie_chat(
        dataset_db,
        user,
        GenieChatRequest(message="I want something non veg very spicy"),
        settings=settings,
        genai_client=fake_client,
    )
    assert "maximum number of steps" not in resp.assistant_message.lower()
    assert "here are matching dishes" in resp.assistant_message.lower()
    assert len(resp.dishes) == 5
    assert all(d.veg_type == "nonveg" and d.spice_level >= 4 and d.price_inr <= 500 for d in resp.dishes)
    assert any("round limit" in w for w in resp.warnings)

    # Identical duplicate search call within a turn is skipped cleanly
    ctx_dup = GenieTurnContext(db=dataset_db, user=user)
    _, err1 = dispatch_genie_tool(ctx_dup, "search_dishes", {"veg_type": "nonveg", "min_spice_level": 4})
    res2, err2 = dispatch_genie_tool(ctx_dup, "search_dishes", {"veg_type": "nonveg", "min_spice_level": 4})
    assert err1 is False and err2 is False
    assert res2["status"] == "skipped_duplicate"
    assert ctx_dup.tool_calls[-1].status == "skipped_duplicate"


# I. Multi-turn conversation: search -> add_to_cart -> view_cart with low tool-call count
def test_i_multiturn_discovery_to_cart(dataset_db):
    user = _make_user("i-multiturn", diet="nonveg", allergens=["dairy"], city="Bengaluru", budget_inr=500)
    _ensure_user(dataset_db, user)
    settings = Settings(
        _env_file=None,
        environment="test",
        jwt_secret="genie-discovery-test-secret-at-least-32-chars",
        ai_api_key="fake-key",
    )

    # Turn 1: Single search_dishes call finds exact matches
    t1_client = _FakeGenaiClient(
        [
            {
                "steps": [
                    {
                        "type": "function_call",
                        "id": "t1-c1",
                        "name": "search_dishes",
                        "arguments": {"veg_type": "nonveg", "min_spice_level": 4, "page_size": 5},
                    }
                ]
            },
            {
                "steps": [],
                "output_text": "Here are top spicy non-veg options in Bengaluru under ₹500 (no dairy).",
            },
        ]
    )
    turn1 = genie_service.run_genie_chat(
        dataset_db,
        user,
        GenieChatRequest(message="I want something non veg very spicy"),
        settings=settings,
        genai_client=t1_client,
    )
    assert len(turn1.tool_calls) == 1
    assert turn1.tool_calls[0].tool_name == "search_dishes"
    assert len(turn1.dishes) == 5
    chosen = turn1.dishes[0]

    # Turn 2: Reuse conversation_id and add chosen dish directly to cart
    t2_client = _FakeGenaiClient(
        [
            {
                "steps": [
                    {
                        "type": "function_call",
                        "id": "t2-c1",
                        "name": "add_to_cart",
                        "arguments": {
                            "restaurant_id": chosen.restaurant_id,
                            "dish_id": chosen.id,
                            "quantity": 1,
                        },
                    }
                ]
            },
            {"steps": [], "output_text": f"Added {chosen.name} to your cart."},
        ]
    )
    turn2 = genie_service.run_genie_chat(
        dataset_db,
        user,
        GenieChatRequest(message="Add the first one", conversation_id=turn1.conversation_id),
        settings=settings,
        genai_client=t2_client,
    )
    assert len(turn2.tool_calls) == 1
    assert turn2.cart is not None
    assert turn2.cart.items[0].dish_id == chosen.id
    assert turn2.cart.subtotal.amount_paise == chosen.price_inr * 100

    # Turn 3: Check cart
    t3_client = _FakeGenaiClient(
        [
            {"steps": [{"type": "function_call", "id": "t3-c1", "name": "view_cart", "arguments": {}}]},
            {"steps": [], "output_text": f"Your cart has {chosen.name}."},
        ]
    )
    turn3 = genie_service.run_genie_chat(
        dataset_db,
        user,
        GenieChatRequest(message="Show my cart", conversation_id=turn1.conversation_id),
        settings=settings,
        genai_client=t3_client,
    )
    assert len(turn3.tool_calls) == 1
    assert turn3.cart is not None
    assert turn3.cart.items[0].dish_id == chosen.id
