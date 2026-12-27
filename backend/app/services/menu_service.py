from __future__ import annotations

from typing import Literal

from sqlalchemy import func, select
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
from app.models.restaurant import Restaurant
from app.schemas.common import MoneyAmount
from app.schemas.dish import DishOut, DishSearchResponse, MenuResponse
from app.services.restaurant_service import (
    _escape_like,
    build_pagination_meta,
    get_restaurant_by_id,
    serialize_restaurant,
)

MenuSortOption = Literal["price_asc", "price_desc", "rating_desc", "prep_asc", "name_asc"]
DishSearchSortOption = Literal["relevance", "spice_desc", "price_asc", "price_desc", "rating_desc", "prep_asc", "name_asc"]

# Re-export canonical guardrail helpers for existing callers/tests.
inspect_dish_allergens = inspect_allergens
normalize_excluded_allergens = normalize_allergen_list
__all__ = [
    "DishSearchSortOption",
    "MenuSortOption",
    "VALID_VEG_TYPES",
    "get_menu",
    "inspect_dish_allergens",
    "normalize_allergen_token",
    "normalize_excluded_allergens",
    "search_dishes",
    "serialize_dish",
]


def _normalize_search_token(raw: str) -> str:
    cleaned = raw.strip().lower()
    # Simple safe English plural normalization for dish queries (e.g. "prawns" -> "prawn").
    if len(cleaned) > 3 and cleaned.endswith("s") and not cleaned.endswith("ss"):
        return cleaned[:-1]
    return cleaned


def serialize_dish(
    dish: Dish,
    *,
    requested_diet: str | None = None,
    restaurant: Restaurant | None = None,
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
        restaurant_name=restaurant.name if restaurant is not None else None,
        restaurant_city=restaurant.city if restaurant is not None else None,
        restaurant_cuisine=restaurant.cuisine if restaurant is not None else None,
        restaurant_is_open=restaurant.is_open if restaurant is not None else None,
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


def search_dishes(
    db: Session,
    *,
    query: str | None = None,
    city: str | None = None,
    cuisine: str | None = None,
    exclude_cuisines: list[str] | None = None,
    deprioritize_cuisines: list[str] | None = None,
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
    open_only: bool = True,
    sort_by: DishSearchSortOption = "relevance",
    page: int = 1,
    page_size: int = 10,
) -> DishSearchResponse:
    """Cross-restaurant authoritative dish search joining Dish and Restaurant in SQL.

    Guarantees:
      - Intersects `requested_diet` with caller filters (`veg_type`, `vegetarian_only`, `jain_friendly`).
      - Merges `profile_allergens` and `exclude_allergens` centrally.
      - Always excludes confirmed allergen matches and `unknown` allergen records.
      - Ranks `declared` allergen records ahead of `none_listed_unverified` (and excludes
        `none_listed_unverified` when `strict_allergen_verification` is True).
      - Applies multi-token matching for `query` (e.g., "prawns biryani" requires BOTH tokens).
      - Never silently relaxes dietary, allergen, city, or budget filters to inflate results.
    """
    if page < 1:
        raise ValidationAppError("page must be >= 1.", code="INVALID_PAGINATION")
    if page_size < 1 or page_size > 50:
        raise ValidationAppError("page_size must be between 1 and 50.", code="INVALID_PAGINATION")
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

    valid_sorts = {"relevance", "spice_desc", "price_asc", "price_desc", "rating_desc", "prep_asc", "name_asc"}
    if sort_by not in valid_sorts:
        raise ValidationAppError(f"Unsupported sort_by value: '{sort_by}'.", code="INVALID_SORT")

    stmt = select(Dish, Restaurant).join(Restaurant, Dish.restaurant_id == Restaurant.id)

    if open_only:
        stmt = stmt.where(Restaurant.is_open.is_(True))
    if city and city.strip():
        stmt = stmt.where(func.lower(Restaurant.city) == city.strip().lower())
    if cuisine and cuisine.strip():
        stmt = stmt.where(func.lower(Restaurant.cuisine) == cuisine.strip().lower())
    excluded_cuisines_norm = {
        c.strip().lower() for c in (exclude_cuisines or []) if c and c.strip()
    }
    if excluded_cuisines_norm:
        stmt = stmt.where(func.lower(Restaurant.cuisine).notin_(sorted(excluded_cuisines_norm)))
    deprioritized_cuisines_norm = {
        c.strip().lower() for c in (deprioritize_cuisines or []) if c and c.strip()
    }

    tokens: list[str] = []
    if query and query.strip():
        raw_tokens = [tok for tok in query.strip().split() if tok.strip()]
        tokens = [_normalize_search_token(tok) for tok in raw_tokens if _normalize_search_token(tok)]
        for tok in tokens:
            pattern = f"%{_escape_like(tok)}%"
            stmt = stmt.where(func.lower(Dish.name).like(pattern, escape="\\"))

    # 1. Authenticated / profile dietary ceiling (always enforced independently).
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

    # 2. Caller filters can ONLY narrow eligibility (never widen).
    if vegetarian_only:
        stmt = stmt.where(Dish.veg_type == "veg")
    if veg_type is not None:
        stmt = stmt.where(Dish.veg_type == veg_type)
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

    rows = db.execute(stmt).all()

    filtered_pairs: list[tuple[DishOut, Restaurant]] = []
    for dish, restaurant in rows:
        dish_out = serialize_dish(dish, requested_diet=requested_diet, restaurant=restaurant)
        if excluded:
            if dish_out.allergen_data_status == "unknown":
                continue
            if strict_mode and dish_out.allergen_data_status == "none_listed_unverified":
                continue
            if excluded.intersection(dish_out.allergens):
                continue
        filtered_pairs.append((dish_out, restaurant))

    # Prioritize declared allergen metadata when allergen exclusions are active so
    # clearly verified records appear ahead of unverified empty lists, and rank
    # deprioritized cuisines (e.g. Desserts on generic searches) behind meals.
    def _rank_prefix(d: DishOut) -> tuple[int, int]:
        unverified = 0
        if excluded and d.allergen_data_status != "declared":
            unverified = 1
        deprioritized = 0
        if deprioritized_cuisines_norm and (d.restaurant_cuisine or "").lower() in deprioritized_cuisines_norm:
            deprioritized = 1
        return (deprioritized, unverified)

    if sort_by == "price_asc":
        filtered_pairs.sort(key=lambda p: (*_rank_prefix(p[0]), p[0].price_inr, -p[0].rating, p[0].id))
    elif sort_by == "price_desc":
        filtered_pairs.sort(key=lambda p: (*_rank_prefix(p[0]), -p[0].price_inr, -p[0].rating, p[0].id))
    elif sort_by == "prep_asc":
        filtered_pairs.sort(key=lambda p: (*_rank_prefix(p[0]), p[0].prep_minutes, -p[0].rating, p[0].id))
    elif sort_by == "name_asc":
        filtered_pairs.sort(key=lambda p: (*_rank_prefix(p[0]), p[0].name.lower(), p[0].id))
    elif sort_by == "rating_desc":
        filtered_pairs.sort(key=lambda p: (*_rank_prefix(p[0]), -p[0].rating, p[0].price_inr, p[0].id))
    elif sort_by == "spice_desc" or (sort_by == "relevance" and min_spice_level is not None and min_spice_level >= 3):
        filtered_pairs.sort(
            key=lambda p: (*_rank_prefix(p[0]), -p[0].spice_level, -p[0].rating, p[0].price_inr, p[0].id)
        )
    else:
        filtered_pairs.sort(key=lambda p: (*_rank_prefix(p[0]), -p[0].rating, p[0].price_inr, p[0].id))

    total = len(filtered_pairs)
    start = (page - 1) * page_size
    page_pairs = filtered_pairs[start : start + page_size]

    page_items = [pair[0] for pair in page_pairs]
    seen_rests: dict[str, Restaurant] = {}
    for _, restaurant in page_pairs:
        if restaurant.id not in seen_rests:
            seen_rests[restaurant.id] = restaurant

    applied_filters: dict[str, object] = {
        "query": query.strip() if query and query.strip() else None,
        "city": city.strip() if city and city.strip() else None,
        "cuisine": cuisine.strip() if cuisine and cuisine.strip() else None,
        "exclude_cuisines": sorted(excluded_cuisines_norm),
        "requested_diet": requested_diet,
        "veg_type": veg_type,
        "vegetarian_only": vegetarian_only or None,
        "jain_friendly": jain_friendly,
        "min_spice_level": min_spice_level,
        "max_spice_level": max_spice_level,
        "max_price": max_price,
        "exclude_allergens": sorted(excluded),
        "strict_allergen_verification": strict_mode,
        "open_only": open_only,
        "sort_by": sort_by,
    }
    applied_filters = {k: v for k, v in applied_filters.items() if v is not None and v != []}

    return DishSearchResponse(
        items=page_items,
        restaurants=[serialize_restaurant(r) for r in seen_rests.values()],
        pagination=build_pagination_meta(page=page, page_size=page_size, total=total),
        applied_filters=applied_filters,
    )
