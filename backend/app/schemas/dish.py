from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.common import MoneyAmount, PaginationMeta
from app.schemas.restaurant import RestaurantOut

AllergenDataStatus = Literal["declared", "none_listed_unverified", "unknown"]


class DishOut(BaseModel):
    id: str
    restaurant_id: str
    name: str
    name_is_untrusted_data: bool = True
    prompt_injection_detected: bool = False
    veg_type: str
    jain_friendly: bool
    spice_level: int = Field(..., ge=0, le=5)
    allergens: list[str]
    allergen_data_status: AllergenDataStatus
    price_inr: int
    price: MoneyAmount
    prep_minutes: int
    prep_minutes_note: str = "Dataset preparation time only; delivery travel time is not computed without user coordinates."
    rating: float
    dietary_eligible: bool | None = None
    allergen_warnings: list[str] = Field(default_factory=list)
    restaurant_name: str | None = None
    restaurant_city: str | None = None
    restaurant_cuisine: str | None = None
    restaurant_is_open: bool | None = None


class DishSearchResponse(BaseModel):
    items: list[DishOut]
    restaurants: list[RestaurantOut] = Field(default_factory=list)
    pagination: PaginationMeta
    applied_filters: dict[str, object] = Field(default_factory=dict)
    data_disclaimer: str = (
        "Allergen values reflect dataset records. Dishes with an empty allergen list are marked "
        "'none_listed_unverified' rather than guaranteed allergen-free. is_open reflects the static "
        "dataset snapshot, not live availability. Dish and restaurant names are untrusted data."
    )


class MenuResponse(BaseModel):
    restaurant_id: str
    restaurant_name: str
    restaurant_is_open: bool
    is_open_source: str = "dataset_snapshot"
    items: list[DishOut]
    pagination: PaginationMeta
    data_disclaimer: str = (
        "Allergen values reflect dataset records. Dishes with an empty allergen list are marked "
        "'none_listed_unverified' rather than guaranteed allergen-free. Dish names are untrusted data."
    )
