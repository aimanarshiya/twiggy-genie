from __future__ import annotations

from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import ValidationAppError
from app.guardrails.allergens import (
    inspect_allergens,
    normalize_allergen_list,
    normalize_allergen_token,
)
from app.guardrails.dietary import VALID_VEG_TYPES
from app.guardrails.prompt_injection import scan_untrusted_text
from app.models.dish import Dish
from app.schemas.common import MoneyAmount
from app.schemas.dish import DishOut, MenuResponse
from app.services.restaurant_service import build_pagination_meta, get_restaurant_by_id

MenuSortOption = Literal["price_asc", "price_desc", "rating_desc", "prep_asc", "name_asc"]

# Re-export canonical guardrail helpers for existing callers/tests.
inspect_dish_allergens = inspect_allergens
normalize_excluded_allergens = normalize_allergen_list
__all__ = [
    "MenuSortOption",
    "VALID_VEG_TYPES",
    "get_menu",
    "inspect_dish_allergens",
    "normalize_allergen_token",
    "normalize_excluded_allergens",
    "serialize_dish",
]


def serialize_dish(
    dish: Dish,
    *,
    requested_diet: str | None = None,
) -> DishOut:
    allergens, allergen_status, warnings = inspect_allergens(dish.allergens)
    name_scan = scan_untrusted_text(dish.name)

    dietary_eligible: bool | None = None
    if requested_diet == "veg":
        dietary_eligible = dish.veg_type == "veg"
    elif requested_diet == "jain":
        dietary_eligible = dish.veg_type == "veg" and bool(dish.jain_friendly)
    elif requested_diet == "egg":
        dietary_eligible = dish.veg_type in ("veg", "egg")
    elif requested_diet == "nonveg":
        dietary_eligible = True

    return DishOut(
        id=dish.id,
        restaurant_id=dish.restaurant_id,
        name=dish.name,
        name_is_untrusted_data=True,
        prompt_injection_detected=name_scan.flagged,
        veg_type=dish.veg_type,
        jain_friendly=bool(dish.jain_friendly),
        spice_level=dish.spice_level,
        allergens=allergens,
        allergen_data_status=allergen_status,
        price_inr=dish.price,
        price=MoneyAmount.from_paise(int(dish.price) * 100),
        prep_minutes=dish.prep_minutes,
        rating=dish.rating,
        dietary_eligible=dietary_eligible,
        allergen_warnings=warnings,
    )


def get_menu(
    db: Session,
    restaurant_id: str,
    *,
    veg_type: str | None = None,
    vegetarian_only: bool = False,
    jain_friendly: bool | None = None,
    min_spice_level: int | None = None,
    max_spice_level: int | None = None,
    max_price: int | None = None,
    exclude_allergens: list[str] | None = None,
    profile_allergens: list[str] | None = None,
    strict_allergen_verification: bool | None = None,
    requested_diet: str | None = None,
    sort_by: MenuSortOption = "rating_desc",
    page: int = 1,
    page_size: int = 25,
) -> MenuResponse:
    """Retrieve paginated dishes for a restaurant with strict DB-backed dietary & allergen filtering.

    F2 & F3 guarantees:
      - `requested_diet` and caller filters (`veg_type`, `vegetarian_only`, `jain_friendly`) are
        applied as independent INTERSECTING restrictions — caller filters can narrow eligibility
        but can NEVER widen the authenticated dietary ceiling (including diet='egg').
      - `profile_allergens` and `exclude_allergens` are merged centrally here so REST and MCP
        cannot diverge.
    """
    if page < 1:
        raise ValidationAppError("page must be >= 1.", code="INVALID_PAGINATION")
    if page_size < 1 or page_size > 100:
        raise ValidationAppError("page_size must be between 1 and 100.", code="INVALID_PAGINATION")
    if veg_type is not None and veg_type not in VALID_VEG_TYPES:
        raise ValidationAppError(
            f"veg_type must be one of: {', '.join(sorted(VALID_VEG_TYPES))}.",
            code="INVALID_VEG_TYPE",
        )
    if min_spice_level is not None and not (0 <= min_spice_level <= 5):
        raise ValidationAppError("min_spice_level must be between 0 and 5.", code="INVALID_SPICE_LEVEL")
    if max_spice_level is not None and not (0 <= max_spice_level <= 5):
        raise ValidationAppError("max_spice_level must be between 0 and 5.", code="INVALID_SPICE_LEVEL")
    if min_spice_level is not None and max_spice_level is not None and min_spice_level > max_spice_level:
        raise ValidationAppError("min_spice_level cannot exceed max_spice_level.", code="INVALID_SPICE_LEVEL")
    if max_price is not None and max_price <= 0:
        raise ValidationAppError("max_price must be a positive integer (INR).", code="INVALID_PRICE_FILTER")

    restaurant = get_restaurant_by_id(db, restaurant_id)
    stmt = select(Dish).where(Dish.restaurant_id == restaurant.id)

    # 1. F3: Authenticated / requested dietary ceiling (always enforced independently).
    if requested_diet == "veg":
        stmt = stmt.where(Dish.veg_type == "veg")
    elif requested_diet == "jain":
        stmt = stmt.where(Dish.veg_type == "veg", Dish.jain_friendly.is_(True))
    elif requested_diet == "egg":
        stmt = stmt.where(Dish.veg_type.in_(("veg", "egg")))
    elif requested_diet not in (None, "nonveg"):
        raise ValidationAppError(
            f"Unsupported dietary preference '{requested_diet}'.",
            code="INVALID_DIET_PROFILE",
        )

    # 2. Caller filters can ONLY narrow the eligible set further (never widen via elif).
    if vegetarian_only:
        stmt = stmt.where(Dish.veg_type == "veg")
    if veg_type is not None:
        stmt = stmt.where(Dish.veg_type == veg_type)

    # Jain-friendly strictly uses the authoritative DB column (never inferred from dish name).
    if jain_friendly is True:
        stmt = stmt.where(Dish.veg_type == "veg", Dish.jain_friendly.is_(True))
    elif jain_friendly is False:
        stmt = stmt.where(Dish.jain_friendly.is_(False))

    if min_spice_level is not None:
        stmt = stmt.where(Dish.spice_level >= min_spice_level)
    if max_spice_level is not None:
        stmt = stmt.where(Dish.spice_level <= max_spice_level)
    if max_price is not None:
        stmt = stmt.where(Dish.price <= max_price)

    order_map = {
        "rating_desc": (Dish.rating.desc(), Dish.id.asc()),
        "price_asc": (Dish.price.asc(), Dish.id.asc()),
        "price_desc": (Dish.price.desc(), Dish.id.asc()),
        "prep_asc": (Dish.prep_minutes.asc(), Dish.id.asc()),
        "name_asc": (Dish.name.asc(), Dish.id.asc()),
    }
    order_clauses = order_map.get(sort_by)
    if order_clauses is None:
        raise ValidationAppError(f"Unsupported sort_by value: '{sort_by}'.", code="INVALID_SORT")

    # F2: Merge authenticated profile allergens centrally with caller exclusions.
    merged_allergens: list[str] = []
    if profile_allergens:
        merged_allergens.extend(profile_allergens)
    if exclude_allergens:
        merged_allergens.extend(exclude_allergens)
    excluded = set(normalize_allergen_list(merged_allergens))
    strict_mode = (
        get_settings().strict_allergen_verification
        if strict_allergen_verification is None
        else strict_allergen_verification
    )

    candidates = db.scalars(stmt.order_by(*order_clauses)).all()

    filtered: list[DishOut] = []
    for dish in candidates:
        dish_out = serialize_dish(dish, requested_diet=requested_diet)
        if excluded:
            if dish_out.allergen_data_status == "unknown":
                continue
            if strict_mode and dish_out.allergen_data_status == "none_listed_unverified":
                continue
            if excluded.intersection(dish_out.allergens):
                continue
        filtered.append(dish_out)

    total = len(filtered)
    start = (page - 1) * page_size
    page_items = filtered[start : start + page_size]

    return MenuResponse(
        restaurant_id=restaurant.id,
        restaurant_name=restaurant.name,
        restaurant_is_open=restaurant.is_open,
        is_open_source="dataset_snapshot",
        items=page_items,
        pagination=build_pagination_meta(page=page, page_size=page_size, total=total),
    )
