from __future__ import annotations

from app.api.auth import get_current_supabase_customer
from app.models.order import Order
from app.schemas.auth import AuthenticatedUser
from app.tests.test_orders import _auth_header, _place_sample_order


def _address_payload(label: str = "Home", postal_code: str = "560001") -> dict:
    return {
        "label": label,
        "recipient_name": "Test Customer",
        "phone_number": "+91 9876543210",
        "house_details": "12/4 Sample Apartments",
        "street_locality": "Indiranagar",
        "city": "Bengaluru",
        "state": "Karnataka",
        "postal_code": postal_code,
        "country": "India",
        "latitude": 12.9784,
        "longitude": 77.6408,
    }


def _set_customer(client, user_id: str):
    user = AuthenticatedUser(user_id=user_id, subject=user_id)
    client.app.dependency_overrides[get_current_supabase_customer] = lambda: user


def test_address_create_list_default_update_delete_and_user_isolation(client):
    token_headers = _auth_header(client, user_id="address-owner-a", diet="veg")
    user_id = client.get("/api/auth/me", headers=token_headers).json()["user_id"]
    _set_customer(client, user_id)

    created = client.post("/api/addresses", json=_address_payload())
    assert created.status_code == 201
    first = created.json()
    assert first["is_default"] is True
    address_id = first["id"]
    assert client.get("/api/addresses").json()[0]["id"] == address_id

    second = client.post("/api/addresses", json=_address_payload("Work"))
    assert second.status_code == 201
    assert second.json()["is_default"] is False
    selected = client.post(f"/api/addresses/{second.json()['id']}/default")
    assert selected.json()["is_default"] is True
    assert client.get("/api/addresses").json()[1]["is_default"] is False

    changed = client.patch(f"/api/addresses/{address_id}", json={"house_details": "Building 99"})
    assert changed.status_code == 200
    assert changed.json()["house_details"] == "Building 99"

    other_headers = _auth_header(client, user_id="address-owner-b", diet="veg")
    other_id = client.get("/api/auth/me", headers=other_headers).json()["user_id"]
    _set_customer(client, other_id)
    assert client.get("/api/addresses").json() == []
    assert client.patch(f"/api/addresses/{address_id}", json={"label": "stolen"}).status_code == 404
    assert client.post(f"/api/addresses/{address_id}/default").status_code == 404
    assert client.delete(f"/api/addresses/{address_id}").status_code == 404

    _set_customer(client, user_id)
    assert client.delete(f"/api/addresses/{address_id}").status_code == 204


def test_address_validation_rejects_bad_pin_and_unpaired_coordinates(client):
    headers = _auth_header(client, user_id="address-validation-u", diet="veg")
    user_id = client.get("/api/auth/me", headers=headers).json()["user_id"]
    _set_customer(client, user_id)
    bad_pin = client.post("/api/addresses", json=_address_payload(postal_code="1234"))
    assert bad_pin.status_code == 422
    unpaired = _address_payload()
    unpaired["longitude"] = None
    assert client.post("/api/addresses", json=unpaired).status_code == 422


def test_address_validation_rejects_non_indian_country(client):
    headers = _auth_header(client, user_id="address-country-u", diet="veg")
    user_id = client.get("/api/auth/me", headers=headers).json()["user_id"]
    _set_customer(client, user_id)

    unsupported = _address_payload()
    unsupported["country"] = "United States"
    response = client.post("/api/addresses", json=unsupported)
    assert response.status_code == 422

    created = client.post("/api/addresses", json=_address_payload())
    updated = client.patch(f"/api/addresses/{created.json()['id']}", json={"country": "Canada"})
    assert updated.status_code == 422


def test_address_and_preview_ids_reject_malformed_uuids(client):
    headers = _auth_header(client, user_id="address-uuid-u", diet="veg")
    user_id = client.get("/api/auth/me", headers=headers).json()["user_id"]
    _set_customer(client, user_id)

    assert client.patch("/api/addresses/not-a-uuid", json={"label": "Home"}).status_code == 422
    assert client.post("/api/addresses/not-a-uuid/default").status_code == 422
    assert client.delete("/api/addresses/not-a-uuid").status_code == 422

    preview = client.post("/api/orders/preview?address_id=not-a-uuid", headers=headers)
    assert preview.status_code == 422


def test_order_preview_binds_address_snapshot_and_keeps_it_after_saved_address_update(client):
    headers = _auth_header(client, user_id="address-order-u", diet="veg")
    user_id = client.get("/api/auth/me", headers=headers).json()["user_id"]
    _set_customer(client, user_id)
    created_address = client.post("/api/addresses", json=_address_payload())
    address_id = created_address.json()["id"]

    client.app.dependency_overrides.pop(get_current_supabase_customer, None)
    _, placed = _place_sample_order(client, headers, idempotency_key="address-snapshot-1")
    # The helper's preview is addressless. Make a fresh cart and obtain an address-bound preview.
    client.post("/api/cart/items", headers=headers, json={"restaurant_id": "R001", "dish_id": "D0001", "quantity": 1})
    preview = client.post(f"/api/orders/preview?address_id={address_id}", headers=headers).json()
    assert preview["delivery_address"]["id"] == address_id
    placed_with_address = client.post(
        "/api/orders",
        headers=headers,
        json={
            "confirmation_id": preview["confirmation_id"],
            "preview_hash": preview["preview_hash"],
            "explicit_confirmation": True,
            "idempotency_key": "address-snapshot-2",
        },
    )
    assert placed_with_address.status_code == 201
    order_id = placed_with_address.json()["id"]
    assert placed_with_address.json()["delivery_address"]["house_details"] == "12/4 Sample Apartments"
    assert placed_with_address.json()["delivery_distance_kind"] == "straight_line"
    assert placed_with_address.json()["preparation_estimate_minutes"] == 12

    _set_customer(client, user_id)
    client.patch(f"/api/addresses/{address_id}", json={"house_details": "Updated later"})
    client.app.dependency_overrides.pop(get_current_supabase_customer, None)
    tracked = client.get(f"/api/orders/{order_id}", headers=headers).json()
    assert tracked["delivery_address"]["house_details"] == "12/4 Sample Apartments"
    assert placed.status_code == 201


def test_new_address_preview_invalidates_old_confirmation_without_order(client, db_session):
    headers = _auth_header(client, user_id="address-switch-u", diet="veg")
    user_id = client.get("/api/auth/me", headers=headers).json()["user_id"]
    _set_customer(client, user_id)

    address_a = client.post("/api/addresses", json=_address_payload("Home")).json()
    address_b_payload = _address_payload("Work")
    address_b_payload["house_details"] = "Office Tower 8"
    address_b = client.post("/api/addresses", json=address_b_payload).json()
    client.app.dependency_overrides.pop(get_current_supabase_customer, None)

    added = client.post(
        "/api/cart/items",
        headers=headers,
        json={"restaurant_id": "R001", "dish_id": "D0001", "quantity": 1},
    )
    assert added.status_code == 200
    preview_a = client.post(f"/api/orders/preview?address_id={address_a['id']}", headers=headers).json()
    preview_b = client.post(f"/api/orders/preview?address_id={address_b['id']}", headers=headers).json()
    assert preview_a["delivery_address"]["id"] == address_a["id"]
    assert preview_b["delivery_address"]["id"] == address_b["id"]
    assert preview_a["preview_hash"] != preview_b["preview_hash"]

    before_count = db_session.query(Order).count()
    rejected = client.post(
        "/api/orders",
        headers=headers,
        json={
            "confirmation_id": preview_a["confirmation_id"],
            "preview_hash": preview_a["preview_hash"],
            "explicit_confirmation": True,
            "idempotency_key": "address-switch-old-preview",
        },
    )
    assert rejected.status_code == 409
    assert rejected.json()["error"]["code"] == "CONFIRMATION_ALREADY_USED"
    assert db_session.query(Order).count() == before_count
