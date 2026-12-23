from __future__ import annotations

from app.models.dish import Dish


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
