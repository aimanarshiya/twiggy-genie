from __future__ import annotations

from app.models import Dish
from app.services.menu_service import inspect_dish_allergens


def test_get_menu_returns_exact_paise_and_disclaimers(client):
    res = client.get("/api/restaurants/R001/menu")
    assert res.status_code == 200
    body = res.json()
    assert body["restaurant_id"] == "R001"
    assert body["restaurant_is_open"] is True
    assert body["is_open_source"] == "dataset_snapshot"
    assert body["pagination"]["total"] == 6

    idli = next(item for item in body["items"] if item["id"] == "D0001")
    assert idli["price_inr"] == 120
    assert idli["price"] == {"amount_paise": 12000, "amount_inr": "120.00", "currency": "INR"}
    assert idli["allergen_data_status"] == "none_listed_unverified"
    assert len(idli["allergen_warnings"]) >= 1
    assert idli["name_is_untrusted_data"] is True


def test_get_menu_vegetarian_excludes_egg_and_nonveg(client):
    res = client.get("/api/restaurants/R001/menu?vegetarian_only=true")
    assert res.status_code == 200
    items = res.json()["items"]
    assert all(item["veg_type"] == "veg" for item in items)
    assert {item["id"] for item in items} == {"D0001", "D0002", "D0005"}


def test_get_menu_jain_uses_db_flag_not_dish_name(client):
    res = client.get("/api/restaurants/R001/menu?jain_friendly=true")
    assert res.status_code == 200
    ids = [item["id"] for item in res.json()["items"]]
    # D0005 is named "Jain Tomato Salad" but has jain_friendly=False in DB -> MUST be excluded!
    assert ids == ["D0001"]


def test_get_menu_spice_level_includes_zero(client):
    res = client.get("/api/restaurants/R001/menu?min_spice_level=0&max_spice_level=0")
    assert res.status_code == 200
    assert [item["id"] for item in res.json()["items"]] == ["D0001"]

    res_hot = client.get("/api/restaurants/R001/menu?min_spice_level=4&max_spice_level=5")
    assert res_hot.status_code == 200
    assert {item["id"] for item in res_hot.json()["items"]} == {"D0004", "D0006"}


def test_get_menu_max_price_and_pagination(client):
    res = client.get("/api/restaurants/R001/menu?max_price=200&sort_by=price_asc&page=1&page_size=2")
    assert res.status_code == 200
    body = res.json()
    assert body["pagination"]["total"] == 3
    assert [item["id"] for item in body["items"]] == ["D0001", "D0005"]


def test_get_menu_allergen_exclusion_and_strict_mode(client):
    # Comma-separated & mixed-case allergen exclusion
    res = client.get("/api/restaurants/R001/menu?exclude_allergens=PEANUT,dairy")
    assert res.status_code == 200
    ids = {item["id"] for item in res.json()["items"]}
    # D0002 (peanut, dairy) and D0004 (dairy) MUST be excluded.
    # D0001 has [] -> retained in non-strict mode with explicit warning.
    assert "D0002" not in ids
    assert "D0004" not in ids
    assert "D0001" in ids
    d1 = next(item for item in res.json()["items"] if item["id"] == "D0001")
    assert d1["allergen_data_status"] == "none_listed_unverified"

    # Strict verification excludes empty [] allergen lists too
    res_strict = client.get(
        "/api/restaurants/R001/menu?exclude_allergens=peanut&exclude_allergens=dairy&strict_allergen_verification=true"
    )
    assert res_strict.status_code == 200
    strict_ids = {item["id"] for item in res_strict.json()["items"]}
    assert "D0001" not in strict_ids
    assert strict_ids == {"D0003", "D0005", "D0006"}


def test_inspect_dish_allergens_unknown_and_malformed():
    for bad_value in [None, "peanut", {"peanut": True}, [123], [""]]:
        allergens, status, warnings = inspect_dish_allergens(bad_value)
        assert allergens == []
        assert status == "unknown"
        assert len(warnings) >= 1


def test_get_menu_excludes_unknown_allergen_records(client, db_session):
    db_session.add(
        Dish(
            id="D0099",
            restaurant_id="R001",
            name="Mystery Dish",
            veg_type="veg",
            jain_friendly=False,
            spice_level=1,
            allergens=[""],  # invalid token -> treated as unknown
            price=100,
            prep_minutes=10,
            rating=3.5,
        )
    )
    db_session.commit()

    res = client.get("/api/restaurants/R001/menu?exclude_allergens=peanut")
    assert res.status_code == 200
    ids = {item["id"] for item in res.json()["items"]}
    assert "D0099" not in ids


def test_get_menu_restaurant_not_found(client):
    res = client.get("/api/restaurants/R999/menu")
    assert res.status_code == 404
    assert res.json()["error"]["code"] == "RESTAURANT_NOT_FOUND"
