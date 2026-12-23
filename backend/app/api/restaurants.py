from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.schemas.restaurant import RestaurantOut, RestaurantSearchResponse
from app.services.restaurant_service import (
    SortOption,
    get_restaurant_by_id,
    search_restaurants,
    serialize_restaurant,
)

router = APIRouter(prefix="/restaurants", tags=["restaurants"])


@router.get("", response_model=RestaurantSearchResponse, summary="Search restaurants")
def list_restaurants(
    city: str | None = Query(default=None, max_length=100, description="Filter by city (case-insensitive)."),
    cuisine: str | None = Query(default=None, max_length=100, description="Filter by cuisine (case-insensitive)."),
    name: str | None = Query(default=None, max_length=200, description="Substring search on restaurant name."),
    min_rating: float | None = Query(default=None, ge=0.0, le=5.0),
    max_rating: float | None = Query(default=None, ge=0.0, le=5.0),
    price_band: int | None = Query(default=None, ge=1, le=4),
    max_price_band: int | None = Query(default=None, ge=1, le=4),
    is_open: bool | None = Query(default=None, description="Filter by static dataset is_open value."),
    sort_by: SortOption = Query(default="rating_desc"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> RestaurantSearchResponse:
    return search_restaurants(
        db,
        city=city,
        cuisine=cuisine,
        name=name,
        min_rating=min_rating,
        max_rating=max_rating,
        price_band=price_band,
        max_price_band=max_price_band,
        is_open=is_open,
        sort_by=sort_by,
        page=page,
        page_size=page_size,
    )


@router.get("/{restaurant_id}", response_model=RestaurantOut, summary="Get restaurant details")
def get_restaurant(
    restaurant_id: str,
    db: Session = Depends(get_db),
) -> RestaurantOut:
    restaurant = get_restaurant_by_id(db, restaurant_id)
    return serialize_restaurant(restaurant)
