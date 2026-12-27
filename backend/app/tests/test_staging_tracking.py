from __future__ import annotations

from types import SimpleNamespace

from pydantic import SecretStr
from sqlalchemy import select

from app.core.config import get_settings
from app.models.order import Order
from app.models.order_event import OrderEvent
from app.tests.test_orders import _auth_header, _place_sample_order

SIMULATOR_KEY = "staging-simulator-test-key-" + ("s" * 40)


def _settings(environment: str, enabled: bool):
    return SimpleNamespace(
        environment=environment,
        allow_simulated_tracking=enabled,
        tracking_simulator_api_key=SecretStr(SIMULATOR_KEY),
        simulated_tracking_enabled=environment == "staging" and enabled,
    )


def _configure(client, environment: str, enabled: bool = True):
    client.app.dependency_overrides[get_settings] = lambda: _settings(environment, enabled)


def _advance(client, order_id: str, expected: str, target: str, key: str = SIMULATOR_KEY):
    return client.post(
        f"/api/staging/tracking/orders/{order_id}/advance",
        headers={"X-Tracking-Simulator-Key": key},
        json={"expected_status": expected, "target_status": target},
    )


def test_staging_simulator_advances_existing_order_and_audits_each_transition(client, db_session):
    customer_headers = _auth_header(client, user_id="simulator-u", diet="veg")
    _, created = _place_sample_order(client, customer_headers, idempotency_key="simulator-1")
    order_id = created.json()["id"]
    before_count = db_session.scalar(select(Order).count()) if hasattr(select(Order), "count") else db_session.query(Order).count()
    _configure(client, "staging", True)

    transitions = [
        ("placed", "accepted"),
        ("accepted", "preparing"),
        ("preparing", "out_for_delivery"),
        ("out_for_delivery", "delivered"),
    ]
    for expected, target in transitions:
        response = _advance(client, order_id, expected, target)
        assert response.status_code == 200
        assert response.json()["status"] == target
        assert response.json()["is_simulated_status"] is True
        event = response.json()["events"][-1]
        assert event["from_status"] == expected
        assert event["to_status"] == target
        assert event["event_type"]

    assert db_session.query(Order).count() == before_count
    simulator_events = db_session.query(OrderEvent).filter_by(order_id=order_id).all()
    assert len(simulator_events) == 5
    assert all((event.metadata_json or {}).get("source") in {"customer_checkout", "staging_simulator"} for event in simulator_events)


def test_staging_simulator_rejects_missing_wrong_and_stale_credentials_or_state(client, db_session):
    headers = _auth_header(client, user_id="simulator-auth-u", diet="veg")
    _, created = _place_sample_order(client, headers, idempotency_key="simulator-auth-1")
    order_id = created.json()["id"]
    _configure(client, "staging", True)

    missing = client.post(
        f"/api/staging/tracking/orders/{order_id}/advance",
        json={"expected_status": "placed", "target_status": "accepted"},
    )
    assert missing.status_code == 401
    assert missing.json()["error"]["code"] == "INVALID_SIMULATOR_CREDENTIALS"
    assert _advance(client, order_id, "placed", "accepted", "wrong-key").status_code == 401

    first = _advance(client, order_id, "placed", "accepted")
    assert first.status_code == 200
    stale = _advance(client, order_id, "placed", "accepted")
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "ORDER_STATUS_CONFLICT"
    assert db_session.query(OrderEvent).filter_by(order_id=order_id).count() == 2


def test_simulator_is_blocked_in_production_even_when_flag_is_true(client, db_session):
    headers = _auth_header(client, user_id="simulator-prod-u", diet="veg")
    _, created = _place_sample_order(client, headers, idempotency_key="simulator-prod-1")
    order_id = created.json()["id"]
    _configure(client, "production", True)
    response = _advance(client, order_id, "placed", "accepted")
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "TRACKING_SIMULATOR_DISABLED"
    assert db_session.get(Order, order_id).status == "placed"
    assert db_session.query(OrderEvent).filter_by(order_id=order_id).count() == 1


def test_simulator_requires_flag_in_staging_and_never_uses_customer_auth_for_advancement(client):
    headers = _auth_header(client, user_id="simulator-flag-u", diet="veg")
    _, created = _place_sample_order(client, headers, idempotency_key="simulator-flag-1")
    order_id = created.json()["id"]

    _configure(client, "staging", False)
    disabled = _advance(client, order_id, "placed", "accepted")
    assert disabled.status_code == 403

    _configure(client, "staging", True)
    customer_only = client.post(
        f"/api/staging/tracking/orders/{order_id}/advance",
        headers=headers,
        json={"expected_status": "placed", "target_status": "accepted"},
    )
    assert customer_only.status_code == 401
