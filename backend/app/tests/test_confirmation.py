from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.models.dish import Dish
from app.models.order_confirmation import OrderConfirmation


def _auth_header(client, **profile) -> dict[str, str]:
    token = client.post("/api/eval/token", json=profile).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _add_and_preview(client, headers, restaurant_id="R001", dish_id="D0001", quantity=1):
    add = client.post(
        "/api/cart/items",
        headers=headers,
        json={"restaurant_id": restaurant_id, "dish_id": dish_id, "quantity": quantity},
    )
    assert add.status_code == 200, add.text
    prev = client.post("/api/orders/preview", headers=headers)
    assert prev.status_code == 200, prev.text
    return prev.json()


def test_preview_does_not_place_order(client):
    headers = _auth_header(client, diet="veg")
    preview = _add_and_preview(client, headers, quantity=2)
    assert preview["total"]["amount_paise"] == 24000
    assert preview["requires_explicit_confirmation"] is True
    assert preview["requires_reconfirmation_above_threshold"] is False
    assert preview["dietary_check_passed"] is True
    assert preview["allergen_check_passed"] is True

    # Cart still active; no orders created
    assert client.get("/api/cart", headers=headers).json()["status"] == "active"
    assert client.get("/api/orders", headers=headers).json() == []


def test_place_order_rejects_missing_or_false_explicit_confirmation(client):
    headers = _auth_header(client, diet="veg")
    preview = _add_and_preview(client, headers)

    res = client.post(
        "/api/orders",
        headers=headers,
        json={
            "confirmation_id": preview["confirmation_id"],
            "preview_hash": preview["preview_hash"],
            "explicit_confirmation": False,
            "idempotency_key": "idem-false-confirm",
        },
    )
    assert res.status_code == 422
    assert res.json()["error"]["code"] == "CONFIRMATION_REQUIRED"


def test_place_order_rejects_expired_confirmation(client, db_session):
    headers = _auth_header(client, diet="veg")
    preview = _add_and_preview(client, headers)

    conf = db_session.get(OrderConfirmation, preview["confirmation_id"])
    conf.expires_at = datetime.now(timezone.utc) - timedelta(seconds=5)
    db_session.commit()

    res = client.post(
        "/api/orders",
        headers=headers,
        json={
            "confirmation_id": preview["confirmation_id"],
            "preview_hash": preview["preview_hash"],
            "explicit_confirmation": True,
            "idempotency_key": "idem-expired",
        },
    )
    assert res.status_code == 409
    assert res.json()["error"]["code"] == "CONFIRMATION_EXPIRED"


def test_place_order_rejects_stale_confirmation_on_cart_change_or_price_change(client, db_session):
    # Case A: Cart modified after preview
    h1 = _auth_header(client, user_id="stale-u1", diet="veg")
    p1 = _add_and_preview(client, h1, quantity=1)
    client.post(
        "/api/cart/items",
        headers=h1,
        json={"restaurant_id": "R001", "dish_id": "D0001", "quantity": 1},
    )
    res = client.post(
        "/api/orders",
        headers=h1,
        json={
            "confirmation_id": p1["confirmation_id"],
            "preview_hash": p1["preview_hash"],
            "explicit_confirmation": True,
            "idempotency_key": "idem-stale-cart",
        },
    )
    assert res.status_code == 409
    assert res.json()["error"]["code"] == "STALE_CONFIRMATION"

    # Case B: Authoritative DB price changed after preview
    h2 = _auth_header(client, user_id="stale-u2", diet="veg")
    p2 = _add_and_preview(client, h2, quantity=1)
    dish = db_session.get(Dish, "D0001")
    dish.price = 199
    db_session.commit()

    res2 = client.post(
        "/api/orders",
        headers=h2,
        json={
            "confirmation_id": p2["confirmation_id"],
            "preview_hash": p2["preview_hash"],
            "explicit_confirmation": True,
            "idempotency_key": "idem-stale-price",
        },
    )
    assert res2.status_code == 409
    assert res2.json()["error"]["code"] == "STALE_CONFIRMATION"


def test_place_order_enforces_above_2000_reconfirmation_boundary(client):
    # D0004 = ₹340. 6 x 340 = ₹2,040 (> ₹2,000 -> requires reconfirmation)
    headers = _auth_header(client, diet="nonveg")
    preview = _add_and_preview(client, headers, dish_id="D0004", quantity=6)
    assert preview["total"]["amount_paise"] == 204000
    assert preview["requires_reconfirmation_above_threshold"] is True

    # Missing reconfirmation -> blocked!
    blocked = client.post(
        "/api/orders",
        headers=headers,
        json={
            "confirmation_id": preview["confirmation_id"],
            "preview_hash": preview["preview_hash"],
            "explicit_confirmation": True,
            "reconfirmed_above_threshold": False,
            "idempotency_key": "idem-above-2k",
        },
    )
    assert blocked.status_code == 422
    assert blocked.json()["error"]["code"] == "RECONFIRMATION_REQUIRED_ABOVE_THRESHOLD"

    # Explicitly reconfirmed -> succeeds!
    ok = client.post(
        "/api/orders",
        headers=headers,
        json={
            "confirmation_id": preview["confirmation_id"],
            "preview_hash": preview["preview_hash"],
            "explicit_confirmation": True,
            "reconfirmed_above_threshold": True,
            "idempotency_key": "idem-above-2k",
        },
    )
    assert ok.status_code == 201
    assert ok.json()["total"]["amount_paise"] == 204000


def test_exact_2000_does_not_require_reconfirmation(client, db_session):
    db_session.add(
        Dish(
            id="D0200",
            restaurant_id="R001",
            name="Feast Platter",
            veg_type="veg",
            jain_friendly=False,
            spice_level=1,
            allergens=["dairy"],
            price=2000,
            prep_minutes=25,
            rating=4.5,
        )
    )
    db_session.commit()

    headers = _auth_header(client, diet="veg")
    preview = _add_and_preview(client, headers, dish_id="D0200", quantity=1)
    assert preview["total"]["amount_paise"] == 200000
    assert preview["requires_reconfirmation_above_threshold"] is False

    res = client.post(
        "/api/orders",
        headers=headers,
        json={
            "confirmation_id": preview["confirmation_id"],
            "preview_hash": preview["preview_hash"],
            "explicit_confirmation": True,
            "reconfirmed_above_threshold": False,
            "idempotency_key": "idem-exact-2k",
        },
    )
    assert res.status_code == 201


def test_confirmation_cannot_be_used_by_another_user_or_tampered_hash(client):
    h1 = _auth_header(client, user_id="conf-owner", diet="veg")
    h2 = _auth_header(client, user_id="conf-attacker", diet="veg")
    preview = _add_and_preview(client, h1)

    # Cross-user confirmation theft rejected
    stolen = client.post(
        "/api/orders",
        headers=h2,
        json={
            "confirmation_id": preview["confirmation_id"],
            "preview_hash": preview["preview_hash"],
            "explicit_confirmation": True,
            "idempotency_key": "idem-steal",
        },
    )
    assert stolen.status_code == 404
    assert stolen.json()["error"]["code"] == "CONFIRMATION_NOT_FOUND"

    # Tampered preview hash rejected
    bad_hash = client.post(
        "/api/orders",
        headers=h1,
        json={
            "confirmation_id": preview["confirmation_id"],
            "preview_hash": "0" * 64,
            "explicit_confirmation": True,
            "idempotency_key": "idem-bad-hash",
        },
    )
    assert bad_hash.status_code == 409
    assert bad_hash.json()["error"]["code"] == "CONFIRMATION_HASH_MISMATCH"
