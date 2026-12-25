from __future__ import annotations

import pytest

from app.models.dish import Dish
from app.models.restaurant import Restaurant


def _auth_header(client, **profile) -> dict[str, str]:
    token = client.post("/api/eval/token", json=profile).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_cart_requires_authentication(client):
    assert client.get("/api/cart").status_code == 401
    assert client.post("/api/cart/items", json={"restaurant_id": "R001", "dish_id": "D0001", "quantity": 1}).status_code == 401


def test_view_empty_cart(client):
    headers = _auth_header(client, diet="veg")
    res = client.get("/api/cart", headers=headers)
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "empty"
    assert body["items"] == []
    assert body["subtotal"] == {"amount_paise": 0, "amount_inr": "0.00", "currency": "INR"}


def test_add_to_cart_multi_item_and_server_price(client, db_session):
    headers = _auth_header(client, diet="veg", budget=350)

    # Add 2 x D0001 (₹120 each = ₹240)
    r1 = client.post(
        "/api/cart/items",
        headers=headers,
        json={"restaurant_id": "R001", "dish_id": "D0001", "quantity": 2},
    )
    assert r1.status_code == 200
    assert r1.json()["subtotal"]["amount_paise"] == 24000
    assert r1.json()["version"] == 2

    # Add 1 x D0002 (₹180) -> total ₹420 (exceeds ₹350 budget -> warning)
    r2 = client.post(
        "/api/cart/items",
        headers=headers,
        json={"restaurant_id": "R001", "dish_id": "D0002", "quantity": 1},
    )
    assert r2.status_code == 200
    body = r2.json()
    assert body["subtotal"]["amount_paise"] == 42000
    assert body["subtotal"]["amount_inr"] == "420.00"
    assert len(body["items"]) == 2
    assert any("budget" in w.lower() for w in body["warnings"])

    # Simulate DB price update after snapshot -> view_cart warns & uses authoritative DB price
    dish = db_session.get(Dish, "D0001")
    dish.price = 150
    db_session.commit()

    r3 = client.get("/api/cart", headers=headers)
    assert r3.status_code == 200
    b3 = r3.json()
    assert b3["subtotal"]["amount_paise"] == 48000  # 2*150 + 1*180
    d1 = next(i for i in b3["items"] if i["dish_id"] == "D0001")
    assert d1["price_changed"] is True
    assert d1["unit_price_snapshot"]["amount_paise"] == 12000
    assert d1["current_unit_price"]["amount_paise"] == 15000


def test_add_to_cart_rejects_client_supplied_price_and_invalid_refs(client):
    headers = _auth_header(client, diet="nonveg")

    # extra="forbid" rejects client-supplied price tampering
    res = client.post(
        "/api/cart/items",
        headers=headers,
        json={"restaurant_id": "R001", "dish_id": "D0001", "quantity": 1, "price": 1},
    )
    assert res.status_code == 422

    # Unknown restaurant
    res = client.post(
        "/api/cart/items",
        headers=headers,
        json={"restaurant_id": "R999", "dish_id": "D0001", "quantity": 1},
    )
    assert res.status_code == 404

    # Closed restaurant R013
    res = client.post(
        "/api/cart/items",
        headers=headers,
        json={"restaurant_id": "R013", "dish_id": "D0007", "quantity": 1},
    )
    assert res.status_code == 409
    assert res.json()["error"]["code"] == "RESTAURANT_CLOSED"

    # Unknown dish
    res = client.post(
        "/api/cart/items",
        headers=headers,
        json={"restaurant_id": "R001", "dish_id": "D9999", "quantity": 1},
    )
    assert res.status_code == 404

    # Dish does not belong to restaurant
    res = client.post(
        "/api/cart/items",
        headers=headers,
        json={"restaurant_id": "R001", "dish_id": "D0008", "quantity": 1},
    )
    assert res.status_code == 422
    assert res.json()["error"]["code"] == "DISH_RESTAURANT_MISMATCH"


def test_add_to_cart_rejects_cross_restaurant_and_isolates_users(client):
    h1 = _auth_header(client, user_id="u-cart-1", diet="nonveg")
    h2 = _auth_header(client, user_id="u-cart-2", diet="nonveg")

    assert client.post(
        "/api/cart/items", headers=h1,
        json={"restaurant_id": "R001", "dish_id": "D0001", "quantity": 1},
    ).status_code == 200

    # User 1 cannot mix R020 into R001 cart
    cross = client.post(
        "/api/cart/items", headers=h1,
        json={"restaurant_id": "R020", "dish_id": "D0008", "quantity": 1},
    )
    assert cross.status_code == 409
    assert cross.json()["error"]["code"] == "CROSS_RESTAURANT_CART"

    # User 2 cart is completely empty & isolated from User 1
    u2_cart = client.get("/api/cart", headers=h2).json()
    assert u2_cart["status"] == "empty"
    assert u2_cart["items"] == []


def test_cart_management_requires_authentication(client):
    assert client.patch("/api/cart/items/D0001", json={"quantity": 2}).status_code == 401
    assert client.delete("/api/cart/items/D0001").status_code == 401
    assert client.delete("/api/cart").status_code == 401


def test_update_cart_item_quantity_and_server_price(client, db_session):
    headers = _auth_header(client, diet="veg", budget=1000)

    added = client.post(
        "/api/cart/items",
        headers=headers,
        json={"restaurant_id": "R001", "dish_id": "D0001", "quantity": 1},
    )
    assert added.status_code == 200
    v1 = added.json()["version"]
    assert added.json()["subtotal"]["amount_paise"] == 12000

    # Update quantity 1 -> 3 (₹360)
    updated = client.patch("/api/cart/items/D0001", headers=headers, json={"quantity": 3})
    assert updated.status_code == 200
    body = updated.json()
    assert body["version"] == v1 + 1
    assert body["restaurant_id"] == "R001"
    assert len(body["items"]) == 1
    assert body["items"][0]["dish_id"] == "D0001"
    assert body["items"][0]["quantity"] == 3
    assert body["items"][0]["line_total"]["amount_paise"] == 36000
    assert body["subtotal"]["amount_paise"] == 36000

    # Simulate authoritative DB price change before updating quantity again
    dish = db_session.get(Dish, "D0001")
    dish.price = 150
    db_session.commit()

    updated2 = client.patch("/api/cart/items/D0001", headers=headers, json={"quantity": 2})
    assert updated2.status_code == 200
    item2 = updated2.json()["items"][0]
    assert item2["quantity"] == 2
    assert item2["unit_price_snapshot"]["amount_paise"] == 15000
    assert item2["current_unit_price"]["amount_paise"] == 15000
    assert item2["price_changed"] is False
    assert updated2.json()["subtotal"]["amount_paise"] == 30000


@pytest.mark.parametrize(
    "payload",
    [
        {"quantity": 0},
        {"quantity": -1},
        {"quantity": 51},
        {"quantity": 1000},
        {"quantity": 1.5},
        {"quantity": 2.0},
        {"quantity": "2"},
        {"quantity": True},
        {"quantity": None},
        {},
        {"quantity": 2, "price": 1},
    ],
)
def test_update_cart_item_rejects_invalid_quantities(client, payload):
    headers = _auth_header(client, diet="veg")
    client.post(
        "/api/cart/items",
        headers=headers,
        json={"restaurant_id": "R001", "dish_id": "D0001", "quantity": 2},
    )

    res = client.patch("/api/cart/items/D0001", headers=headers, json=payload)
    assert res.status_code == 422
    assert res.json()["error"]["code"] == "REQUEST_VALIDATION_ERROR"

    # Cart quantity remains untouched
    cart = client.get("/api/cart", headers=headers).json()
    assert cart["items"][0]["quantity"] == 2


def test_update_and_delete_missing_cart_items(client):
    headers = _auth_header(client, diet="veg")

    # Empty cart
    r_patch_empty = client.patch("/api/cart/items/D0001", headers=headers, json={"quantity": 2})
    assert r_patch_empty.status_code == 404
    assert r_patch_empty.json()["error"]["code"] == "CART_ITEM_NOT_FOUND"

    r_del_empty = client.delete("/api/cart/items/D0001", headers=headers)
    assert r_del_empty.status_code == 404
    assert r_del_empty.json()["error"]["code"] == "CART_ITEM_NOT_FOUND"

    # Populated cart missing requested dish
    client.post(
        "/api/cart/items",
        headers=headers,
        json={"restaurant_id": "R001", "dish_id": "D0001", "quantity": 1},
    )
    r_patch_missing = client.patch("/api/cart/items/D0002", headers=headers, json={"quantity": 2})
    assert r_patch_missing.status_code == 404
    assert r_patch_missing.json()["error"]["code"] == "CART_ITEM_NOT_FOUND"

    r_del_missing = client.delete("/api/cart/items/D0002", headers=headers)
    assert r_del_missing.status_code == 404
    assert r_del_missing.json()["error"]["code"] == "CART_ITEM_NOT_FOUND"


def test_remove_one_item_and_remove_last_item_resets_restaurant(client):
    headers = _auth_header(client, diet="veg")

    client.post(
        "/api/cart/items",
        headers=headers,
        json={"restaurant_id": "R001", "dish_id": "D0001", "quantity": 2},
    )
    r2 = client.post(
        "/api/cart/items",
        headers=headers,
        json={"restaurant_id": "R001", "dish_id": "D0002", "quantity": 1},
    )
    assert r2.status_code == 200
    v_before = r2.json()["version"]

    # Remove D0002 -> D0001 remains, restaurant stays R001
    after_one = client.delete("/api/cart/items/D0002", headers=headers)
    assert after_one.status_code == 200
    b1 = after_one.json()
    assert b1["status"] == "active"
    assert b1["version"] == v_before + 1
    assert b1["restaurant_id"] == "R001"
    assert [i["dish_id"] for i in b1["items"]] == ["D0001"]
    assert b1["subtotal"]["amount_paise"] == 24000

    # Remove last item D0001 -> valid empty cart with restaurant_id cleared
    after_last = client.delete("/api/cart/items/D0001", headers=headers)
    assert after_last.status_code == 200
    b2 = after_last.json()
    assert b2["status"] == "empty"
    assert b2["items"] == []
    assert b2["restaurant_id"] is None
    assert b2["subtotal"] == {"amount_paise": 0, "amount_inr": "0.00", "currency": "INR"}
    assert b2["version"] == v_before + 2

    # Can now add an item from a different restaurant (R020)
    switch = client.post(
        "/api/cart/items",
        headers=headers,
        json={"restaurant_id": "R020", "dish_id": "D0008", "quantity": 1},
    )
    assert switch.status_code == 200
    assert switch.json()["restaurant_id"] == "R020"


def test_clear_populated_and_already_empty_cart(client):
    headers = _auth_header(client, diet="veg")

    # Clearing when no cart row exists is idempotent
    empty_initial = client.delete("/api/cart", headers=headers)
    assert empty_initial.status_code == 200
    assert empty_initial.json()["status"] == "empty"
    assert empty_initial.json()["items"] == []
    assert empty_initial.json()["subtotal"]["amount_paise"] == 0

    # Populate cart with two items
    client.post(
        "/api/cart/items",
        headers=headers,
        json={"restaurant_id": "R001", "dish_id": "D0001", "quantity": 1},
    )
    r2 = client.post(
        "/api/cart/items",
        headers=headers,
        json={"restaurant_id": "R001", "dish_id": "D0002", "quantity": 2},
    )
    v_populated = r2.json()["version"]

    # Clear populated cart
    cleared = client.delete("/api/cart", headers=headers)
    assert cleared.status_code == 200
    bc = cleared.json()
    assert bc["status"] == "empty"
    assert bc["items"] == []
    assert bc["restaurant_id"] is None
    assert bc["subtotal"] == {"amount_paise": 0, "amount_inr": "0.00", "currency": "INR"}
    assert bc["version"] == v_populated + 1

    # Clearing an already empty active cart is idempotent and does not bump version
    cleared_again = client.delete("/api/cart", headers=headers)
    assert cleared_again.status_code == 200
    assert cleared_again.json()["status"] == "empty"
    assert cleared_again.json()["version"] == v_populated + 1

    # Can now add an item from a different restaurant (R020)
    switch = client.post(
        "/api/cart/items",
        headers=headers,
        json={"restaurant_id": "R020", "dish_id": "D0008", "quantity": 1},
    )
    assert switch.status_code == 200
    assert switch.json()["restaurant_id"] == "R020"


def test_cart_management_customer_isolation(client):
    h1 = _auth_header(client, user_id="iso-cart-1", diet="veg")
    h2 = _auth_header(client, user_id="iso-cart-2", diet="veg")

    client.post(
        "/api/cart/items",
        headers=h1,
        json={"restaurant_id": "R001", "dish_id": "D0001", "quantity": 2},
    )
    client.post(
        "/api/cart/items",
        headers=h2,
        json={"restaurant_id": "R001", "dish_id": "D0002", "quantity": 1},
    )

    # User 1 cannot update or remove User 2's dish D0002
    assert client.patch("/api/cart/items/D0002", headers=h1, json={"quantity": 5}).status_code == 404
    assert client.delete("/api/cart/items/D0002", headers=h1).status_code == 404

    # Clearing User 1's cart does not affect User 2
    assert client.delete("/api/cart", headers=h1).status_code == 200
    assert client.get("/api/cart", headers=h1).json()["status"] == "empty"

    u2_cart = client.get("/api/cart", headers=h2).json()
    assert u2_cart["status"] == "active"
    assert len(u2_cart["items"]) == 1
    assert u2_cart["items"][0]["dish_id"] == "D0002"
    assert u2_cart["items"][0]["quantity"] == 1


def test_closed_restaurant_blocks_quantity_update_but_allows_removal_and_clear(client, db_session):
    headers = _auth_header(client, diet="veg")
    client.post(
        "/api/cart/items",
        headers=headers,
        json={"restaurant_id": "R001", "dish_id": "D0001", "quantity": 1},
    )
    client.post(
        "/api/cart/items",
        headers=headers,
        json={"restaurant_id": "R001", "dish_id": "D0002", "quantity": 1},
    )

    rest = db_session.get(Restaurant, "R001")
    rest.is_open = False
    db_session.commit()

    upd = client.patch("/api/cart/items/D0001", headers=headers, json={"quantity": 3})
    assert upd.status_code == 409
    assert upd.json()["error"]["code"] == "RESTAURANT_CLOSED"

    rem = client.delete("/api/cart/items/D0001", headers=headers)
    assert rem.status_code == 200
    assert [i["dish_id"] for i in rem.json()["items"]] == ["D0002"]

    clr = client.delete("/api/cart", headers=headers)
    assert clr.status_code == 200
    assert clr.json()["status"] == "empty"


def test_order_preview_reflects_cart_changes_and_rejects_stale_confirmation(client):
    headers = _auth_header(client, diet="veg")
    client.post(
        "/api/cart/items",
        headers=headers,
        json={"restaurant_id": "R001", "dish_id": "D0001", "quantity": 1},
    )

    # Preview v1 (₹120)
    p1 = client.post("/api/orders/preview", headers=headers)
    assert p1.status_code == 200
    p1_body = p1.json()
    assert p1_body["total"]["amount_paise"] == 12000

    # Update quantity 1 -> 3 (₹360) invalidates p1 confirmation
    client.patch("/api/cart/items/D0001", headers=headers, json={"quantity": 3})
    stale_place = client.post(
        "/api/orders",
        headers=headers,
        json={
            "confirmation_id": p1_body["confirmation_id"],
            "preview_hash": p1_body["preview_hash"],
            "explicit_confirmation": True,
            "idempotency_key": "stale-after-patch-1",
        },
    )
    assert stale_place.status_code == 409

    # New preview reflects updated quantity and total
    p2 = client.post("/api/orders/preview", headers=headers)
    assert p2.status_code == 200
    assert p2.json()["total"]["amount_paise"] == 36000
    assert p2.json()["items"][0]["quantity"] == 3
    assert p2.json()["cart_version"] > p1_body["cart_version"]

    # Clearing cart causes preview to return 409 CART_EMPTY
    assert client.delete("/api/cart", headers=headers).status_code == 200
    p_empty = client.post("/api/orders/preview", headers=headers)
    assert p_empty.status_code == 409
    assert p_empty.json()["error"]["code"] == "CART_EMPTY"
