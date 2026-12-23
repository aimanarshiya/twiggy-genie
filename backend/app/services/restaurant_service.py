from __future__ import annotations

import math
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError, ValidationAppError
from app.guardrails.prompt_injection import scan_untrusted_text
from app.models.restaurant import Restaurant
from app.schemas.common import PaginationMeta
from app.schemas.restaurant import RestaurantOut, RestaurantSearchResponse

SortOption = Literal["rating_desc", "rating_asc", "price_band_asc", "price_band_desc", "name_asc"]


def _escape_like(value: str) -> str:
    """Escape SQL LIKE wildcards so user input is matched literally."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def build_pagination_meta(page: int, page_size: int, total: int) -> PaginationMeta:
    total_pages = math.ceil(total / page_size) if total > 0 else 0
    return PaginationMeta(
        page=page,
        page_size=page_size,
        total=total,
        total_pages=total_pages,
        has_next=page < total_pages,
        has_prev=page > 1 and total_pages > 0,
    )


def serialize_restaurant(restaurant: Restaurant) -> RestaurantOut:
    name_scan = scan_untrusted_text(restaurant.name)
    desc_scan = scan_untrusted_text(restaurant.description)
    rules = list(dict.fromkeys(name_scan.matched_rules + desc_scan.matched_rules))
    return RestaurantOut(
        id=restaurant.id,
        name=restaurant.name,
        city=restaurant.city,
        cuisine=restaurant.cuisine,
        description=restaurant.description,
        description_is_untrusted_data=True,
        prompt_injection_detected=name_scan.flagged or desc_scan.flagged,
        prompt_injection_rules=rules,
        lat=restaurant.lat,
        lng=restaurant.lng,
        rating=restaurant.rating,
        open_hours=restaurant.open_hours,
        is_open=restaurant.is_open,
        is_open_source="dataset_snapshot",
        price_band=restaurant.price_band,
    )


def get_restaurant_by_id(db: Session, restaurant_id: str) -> Restaurant:
    cleaned = restaurant_id.strip()
    if not cleaned:
        raise ValidationAppError("restaurant_id must not be empty.", code="INVALID_RESTAURANT_ID")
    restaurant = db.get(Restaurant, cleaned)
    if restaurant is None:
        raise NotFoundError(
            f"Restaurant '{cleaned}' was not found.",
            code="RESTAURANT_NOT_FOUND",
            details={"restaurant_id": cleaned},
        )
    return restaurant


def search_restaurants(
    db: Session,
    *,
    city: str | None = None,
    cuisine: str | None = None,
    name: str | None = None,
    min_rating: float | None = None,
    max_rating: float | None = None,
    price_band: int | None = None,
    max_price_band: int | None = None,
    is_open: bool | None = None,
    sort_by: SortOption = "rating_desc",
    page: int = 1,
    page_size: int = 20,
) -> RestaurantSearchResponse:
    """Search restaurants from authoritative database records with safe filtering and pagination."""
    if page < 1:
        raise ValidationAppError("page must be >= 1.", code="INVALID_PAGINATION")
    if page_size < 1 or page_size > 100:
        raise ValidationAppError("page_size must be between 1 and 100.", code="INVALID_PAGINATION")
    if min_rating is not None and not (0.0 <= min_rating <= 5.0):
        raise ValidationAppError("min_rating must be between 0 and 5.", code="INVALID_RATING_FILTER")
    if max_rating is not None and not (0.0 <= max_rating <= 5.0):
        raise ValidationAppError("max_rating must be between 0 and 5.", code="INVALID_RATING_FILTER")
    if min_rating is not None and max_rating is not None and min_rating > max_rating:
        raise ValidationAppError("min_rating cannot exceed max_rating.", code="INVALID_RATING_FILTER")
    if price_band is not None and not (1 <= price_band <= 4):
        raise ValidationAppError("price_band must be between 1 and 4.", code="INVALID_PRICE_BAND")
    if max_price_band is not None and not (1 <= max_price_band <= 4):
        raise ValidationAppError("max_price_band must be between 1 and 4.", code="INVALID_PRICE_BAND")

    stmt = select(Restaurant)

    if city and city.strip():
        stmt = stmt.where(func.lower(Restaurant.city) == city.strip().lower())
    if cuisine and cuisine.strip():
        stmt = stmt.where(func.lower(Restaurant.cuisine) == cuisine.strip().lower())
    if name and name.strip():
        pattern = f"%{_escape_like(name.strip().lower())}%"
        stmt = stmt.where(func.lower(Restaurant.name).like(pattern, escape="\\"))
    if min_rating is not None:
        stmt = stmt.where(Restaurant.rating >= min_rating)
    if max_rating is not None:
        stmt = stmt.where(Restaurant.rating <= max_rating)
    if price_band is not None:
        stmt = stmt.where(Restaurant.price_band == price_band)
    if max_price_band is not None:
        stmt = stmt.where(Restaurant.price_band <= max_price_band)
    if is_open is not None:
        stmt = stmt.where(Restaurant.is_open.is_(is_open))

    count_stmt = select(func.count()).select_from(stmt.subquery())
    total = int(db.scalar(count_stmt) or 0)

    order_map = {
        "rating_desc": (Restaurant.rating.desc(), Restaurant.id.asc()),
        "rating_asc": (Restaurant.rating.asc(), Restaurant.id.asc()),
        "price_band_asc": (Restaurant.price_band.asc(), Restaurant.rating.desc(), Restaurant.id.asc()),
        "price_band_desc": (Restaurant.price_band.desc(), Restaurant.rating.desc(), Restaurant.id.asc()),
        "name_asc": (Restaurant.name.asc(), Restaurant.id.asc()),
    }
    order_clauses = order_map.get(sort_by)
    if order_clauses is None:
        raise ValidationAppError(f"Unsupported sort_by value: '{sort_by}'.", code="INVALID_SORT")

    offset = (page - 1) * page_size
    rows = db.scalars(stmt.order_by(*order_clauses).offset(offset).limit(page_size)).all()

    return RestaurantSearchResponse(
        items=[serialize_restaurant(row) for row in rows],
        pagination=build_pagination_meta(page=page, page_size=page_size, total=total),
    )
