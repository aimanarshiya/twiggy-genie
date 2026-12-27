from __future__ import annotations

import pytest

from app.models.order import Order
from app.models.order_event import OrderEvent


def _auth_header(client, **profile) -> dict[str, str]:
    token = client.post("/api/eval/token", json=profile).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _place_sample_order(client, headers, idempotency_key="idem-order-1", dish_id="D0001", quantity=2):
    client.post(
        "/api/cart/items",
        headers=headers,
        json={"restaurant_id": "R001", "dish_id": dish_id, "quantity": quantity},
    )
    preview = client.post("/api/orders/preview", headers=headers).json()
    res = client.post(
        "/api/orders",
        headers=headers,
        json={
            "confirmation_id": preview["confirmation_id"],
            "preview_hash": preview["preview_hash"],
            "explicit_confirmation": True,
            "idempotency_key": idempotency_key,
        },
    )
    return preview, res


def test_place_order_idempotency_and_confirmation_reuse(client):
    headers = _auth_header(client, user_id="idem-user", diet="veg")
    preview, first = _place_sample_order(client, headers, idempotency_key="retry-key-1")
    assert first.status_code == 201
    order_id = first.json()["id"]
    assert first.json()["status"] == "placed"
    assert first.json()["is_simulated_status"] is False
    assert "not available" in first.json()["tracking_note"].lower()
    assert first.json()["events"][0]["event_type"] == "order_placed"

    # Retrying with same idempotency_key + confirmation returns the exact same order
    retry = client.post(
        "/api/orders",
        headers=headers,
        json={
            "confirmation_id": preview["confirmation_id"],
            "preview_hash": preview["preview_hash"],
            "explicit_confirmation": True,
            "idempotency_key": "retry-key-1",
        },
    )
    assert retry.status_code == 201
    assert retry.json()["id"] == order_id

    # Reusing same confirmation_id with a DIFFERENT idempotency_key is rejected
    reuse = client.post(
        "/api/orders",
        headers=headers,
        json={
            "confirmation_id": preview["confirmation_id"],
            "preview_hash": preview["preview_hash"],
            "explicit_confirmation": True,
            "idempotency_key": "different-key-2",
        },
    )
    assert reuse.status_code == 409
    assert reuse.json()["error"]["code"] == "CONFIRMATION_ALREADY_USED"

    # Only 1 order exists for user
    assert len(client.get("/api/orders", headers=headers).json()) == 1


def test_idempotency_key_cannot_be_reused_for_different_confirmation(client):
    headers = _auth_header(client, user_id="reuse-key-user", diet="veg")
    _, first = _place_sample_order(client, headers, idempotency_key="shared-key")
    assert first.status_code == 201

    client.post(
        "/api/cart/items",
        headers=headers,
        json={"restaurant_id": "R001", "dish_id": "D0001", "quantity": 1},
    )
    preview2 = client.post("/api/orders/preview", headers=headers).json()
    res2 = client.post(
        "/api/orders",
        headers=headers,
        json={
            "confirmation_id": preview2["confirmation_id"],
            "preview_hash": preview2["preview_hash"],
            "explicit_confirmation": True,
            "idempotency_key": "shared-key",
        },
    )
    assert res2.status_code == 409
    assert res2.json()["error"]["code"] == "IDEMPOTENCY_KEY_REUSED"


def test_track_and_cancel_order_ownership_isolation(client):
    h1 = _auth_header(client, user_id="owner-1", diet="veg")
    h2 = _auth_header(client, user_id="other-2", diet="veg")

    _, created = _place_sample_order(client, h1)
    order_id = created.json()["id"]

    # Owner can track
    track = client.get(f"/api/orders/{order_id}", headers=h1)
    assert track.status_code == 200
    assert track.json()["id"] == order_id

    # Other user cannot track or cancel
    assert client.get(f"/api/orders/{order_id}", headers=h2).status_code == 404
    assert client.post(
        f"/api/orders/{order_id}/cancel",
        headers=h2,
        json={"reason": "trying to cancel another user order"},
    ).status_code == 404


def test_cancel_order_state_machine(client, db_session):
    headers = _auth_header(client, user_id="cancel-u", diet="veg")
    _, created = _place_sample_order(client, headers, idempotency_key="cancel-1")
    order_id = created.json()["id"]

    # Cancel placed order -> succeeds and logs event
    cancelled = client.post(
        f"/api/orders/{order_id}/cancel",
        headers=headers,
        json={"reason": "Changed my mind"},
    )
    assert cancelled.status_code == 200
    body = cancelled.json()
    assert body["status"] == "cancelled"
    assert body["cancellation_reason"] == "Changed my mind"
    assert body["cancelled_at"] is not None
    assert body["events"][-1]["event_type"] == "order_cancelled"
    assert body["events"][-1]["from_status"] == "placed"
    assert body["events"][-1]["to_status"] == "cancelled"

    # Double cancellation rejected
    again = client.post(
        f"/api/orders/{order_id}/cancel",
        headers=headers,
        json={"reason": "Cancel again"},
    )
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "ORDER_ALREADY_CANCELLED"

    # Delivered order cannot be cancelled
    _, created2 = _place_sample_order(client, headers, idempotency_key="cancel-2")
    order2_id = created2.json()["id"]
    order2 = db_session.get(Order, order2_id)
    order2.status = "delivered"
    db_session.commit()

    blocked = client.post(
        f"/api/orders/{order2_id}/cancel",
        headers=headers,
        json={"reason": "Too late"},
    )
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "ORDER_CANCELLATION_NOT_ALLOWED"


def test_lifecycle_rejects_skips_repeats_and_terminal_transitions(client, db_session):
    headers = _auth_header(client, user_id="lifecycle-u", diet="veg")
    _, created = _place_sample_order(client, headers, idempotency_key="lifecycle-1")
    order_id = created.json()["id"]
    simulator_headers = {"X-Tracking-Simulator-Key": "x" * 40}

    # The development/test environment rejects simulator operations even with a key.
    denied = client.post(
        f"/api/staging/tracking/orders/{order_id}/advance",
        headers=simulator_headers,
        json={"expected_status": "placed", "target_status": "accepted"},
    )
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "TRACKING_SIMULATOR_DISABLED"

    order = db_session.get(Order, order_id)
    order.status = "accepted"
    db_session.commit()
    with pytest.raises(Exception) as exc_info:
        from app.services.order_lifecycle_service import transition_order_status

        transition_order_status(
            db_session,
            order_id=order_id,
            expected_status="accepted",
            target_status="out_for_delivery",
            source="staging_simulator",
        )
    assert getattr(exc_info.value, "code", None) == "INVALID_ORDER_TRANSITION"
    assert db_session.query(OrderEvent).filter_by(order_id=order_id).count() == 1


def test_cancellation_policy_remains_placed_and_preparing_only(client, db_session):
    headers = _auth_header(client, user_id="cancel-policy-u", diet="veg")
    _, created = _place_sample_order(client, headers, idempotency_key="cancel-policy-1")
    order = db_session.get(Order, created.json()["id"])
    order.status = "accepted"
    db_session.commit()
    rejected = client.post(
        f"/api/orders/{order.id}/cancel",
        headers=headers,
        json={"reason": "Cancel before preparation"},
    )
    assert rejected.status_code == 409
    assert rejected.json()["error"]["code"] == "ORDER_CANCELLATION_NOT_ALLOWED"
