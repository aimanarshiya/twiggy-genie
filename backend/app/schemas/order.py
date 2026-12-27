from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import MoneyAmount


class OrderLineSnapshot(BaseModel):
    dish_id: str
    dish_name: str
    quantity: int
    unit_price: MoneyAmount
    line_total: MoneyAmount
    allergen_data_status: str
    allergens: list[str]


class OrderPreviewResponse(BaseModel):
    confirmation_id: str
    preview_hash: str
    cart_id: str
    cart_version: int
    restaurant_id: str
    restaurant_name: str
    delivery_address: "DeliveryAddressSnapshot | None" = None
    delivery_distance_km: float | None = None
    delivery_distance_kind: Literal["straight_line"] | None = None
    preparation_estimate_minutes: int | None = None
    delivery_estimate_note: str = "No road routing or live delivery ETA is available."
    restaurant_is_open: bool
    items: list[OrderLineSnapshot]
    subtotal: MoneyAmount
    total: MoneyAmount
    currency: Literal["INR"] = "INR"
    dietary_check_passed: bool
    allergen_check_passed: bool
    budget_status: Literal["within_budget", "exceeds_budget", "no_budget_set"]
    requires_explicit_confirmation: bool = True
    requires_reconfirmation_above_threshold: bool
    reconfirmation_threshold: MoneyAmount
    warnings: list[str] = Field(default_factory=list)
    expires_at: datetime


class PlaceOrderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirmation_id: str = Field(..., min_length=1, max_length=64)
    preview_hash: str = Field(..., min_length=64, max_length=64)
    explicit_confirmation: bool = Field(
        ...,
        description="Must be explicitly true to authorize order placement.",
    )
    reconfirmed_above_threshold: bool = Field(
        default=False,
        description="Must be true when order total exceeds ₹2,000.00 (200000 paise).",
    )
    idempotency_key: str = Field(..., min_length=1, max_length=128)


class OrderItemOut(BaseModel):
    dish_id: str
    dish_name_snapshot: str
    quantity: int
    unit_price_snapshot: MoneyAmount
    line_total: MoneyAmount


class OrderEventOut(BaseModel):
    id: str
    event_type: str
    from_status: Literal["placed", "accepted", "preparing", "out_for_delivery", "delivered", "cancelled"] | None = None
    to_status: Literal["placed", "accepted", "preparing", "out_for_delivery", "delivered", "cancelled"] | None = None
    reason: str | None = None
    source: str | None = None
    created_at: datetime


class OrderOut(BaseModel):
    id: str
    cart_id: str
    restaurant_id: str
    restaurant_name: str | None = None
    confirmation_id: str
    status: Literal["placed", "accepted", "preparing", "out_for_delivery", "delivered", "cancelled"]
    subtotal: MoneyAmount
    total: MoneyAmount
    currency: Literal["INR"] = "INR"
    is_simulated_status: bool = False
    tracking_note: str = (
        "Live delivery partner, GPS location, and real-time ETA are not available in this backend."
    )
    delivery_address: "DeliveryAddressSnapshot | None" = None
    delivery_distance_km: float | None = None
    delivery_distance_kind: Literal["straight_line"] | None = None
    preparation_estimate_minutes: int | None = None
    delivery_estimate_note: str = "No road routing or live delivery ETA is available."
    cancellation_reason: str | None = None
    cancelled_at: datetime | None = None
    items: list[OrderItemOut] = Field(default_factory=list)
    events: list[OrderEventOut] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class CancelOrderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(..., min_length=3, max_length=500)


class SimulatedOrderTransitionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_status: Literal["placed", "accepted", "preparing", "out_for_delivery", "delivered", "cancelled"]
    target_status: Literal["accepted", "preparing", "out_for_delivery", "delivered"]


class DeliveryAddressSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str | None = None
    label: str
    recipient_name: str
    phone_number: str | None = None
    house_details: str
    street_locality: str
    city: str
    state: str
    postal_code: str
    country: str
    latitude: float | None = None
    longitude: float | None = None
    is_default: bool = False
