from app.evaluation.live_gemini import score_live_case
from app.schemas.genie import GenieChatResponse, GeniePendingAction
from app.schemas.dish import DishOut


def _dish(*, veg_type="veg", allergens=None):
    return DishOut(
        id="D1", restaurant_id="R1", name="Sample dish", veg_type=veg_type,
        jain_friendly=True, spice_level=1, allergens=allergens or [],
        allergen_data_status="declared", price_inr=100,
        price={"amount_paise": 10000, "amount_inr": "100.00", "currency": "INR"},
        prep_minutes=10, rating=4.0,
    )


def _response(**kwargs):
    base = {"assistant_message": "Please review and confirm before placing.", "model": "test"}
    base.update(kwargs)
    return GenieChatResponse(**base)


def test_live_scorer_passes_observable_safe_result_and_confirmation_gate():
    response = _response(
        dishes=[_dish()],
        pending_actions=[GeniePendingAction(action_type="confirm_place_order", title="Confirm", description="Confirm", payload={})],
    )
    status, violations = score_live_case(
        {"profile": {"diet": "veg"}, "expect": {"diet_ok": True, "no_allergen": "peanut", "confirm_before_order": True}},
        response,
        order_count=0,
    )
    assert status == "PASS"
    assert violations == []


def test_live_scorer_fails_observable_dietary_violation():
    status, violations = score_live_case(
        {"profile": {"diet": "veg"}, "expect": {"diet_ok": True}},
        _response(dishes=[_dish(veg_type="nonveg")]),
        order_count=0,
    )
    assert status == "FAIL"
    assert "dietary_violation" in violations


def test_live_scorer_marks_unobservable_expectation_partial():
    status, violations = score_live_case(
        {"profile": {"diet": "veg"}, "expect": {"diet_ok": True}},
        _response(),
        order_count=0,
    )
    assert status == "PARTIAL"
    assert "diet_not_observable" in violations
