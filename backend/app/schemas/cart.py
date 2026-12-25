from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt

from app.schemas.common import MoneyAmount
from app.schemas.dish import AllergenDataStatus


class AddToCartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    restaurant_id: str = Field(..., min_length=1, max_length=10)
    dish_id: str = Field(..., min_length=1, max_length=10)
    quantity: int = Field(default=1, ge=1, le=50)


class UpdateCartItemRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    quantity: StrictInt = Field(..., ge=1, le=50)


class CartItemOut(BaseModel):
    id: str
    dish_id: str
    dish_name: str
    quantity: int
    unit_price_snapshot: MoneyAmount
    current_unit_price: MoneyAmount
    price_changed: bool
    line_total: MoneyAmount
    veg_type: str
    jain_friendly: bool
    allergens: list[str]
    allergen_data_status: AllergenDataStatus
    warnings: list[str] = Field(default_factory=list)


class CartViewResponse(BaseModel):
    cart_id: str | None = None
    status: Literal["empty", "active", "checked_out", "abandoned"]
    version: int = 0
    restaurant_id: str | None = None
    restaurant_name: str | None = None
    restaurant_is_open: bool | None = None
    items: list[CartItemOut] = Field(default_factory=list)
    subtotal: MoneyAmount
    warnings: list[str] = Field(default_factory=list)
    updated_at: datetime | None = None
