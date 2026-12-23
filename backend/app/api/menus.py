from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.auth import get_optional_current_user
from app.database.connection import get_db
from app.schemas.auth import AuthenticatedUser
from app.schemas.dish import MenuResponse
from app.services.menu_service import MenuSortOption, get_menu

router = APIRouter(prefix="/restaurants", tags=["menus"])


def _expand_allergen_params(values: list[str] | None) -> list[str]:
    if not values:
        return []
    expanded: list[str] = []
    for raw in values:
        expanded.extend(part for part in raw.split(",") if part.strip())
    return expanded


@router.get(
    "/{restaurant_id}/menu",
    response_model=MenuResponse,
    summary="Get restaurant menu with dietary and allergen filters",
)
def fetch_menu(
    restaurant_id: str,
    veg_type: str | None = Query(default=None, description="Exact veg_type filter: veg, egg, or nonveg."),
    vegetarian_only: bool = Query(default=False, description="If true, only dishes with veg_type='veg' are returned."),
    jain_friendly: bool | None = Query(default=None, description="Uses actual DB jain_friendly column only."),
    min_spice_level: int | None = Query(default=None, ge=0, le=5, description="Dataset spice level range is 0–5."),
    max_spice_level: int | None = Query(default=None, ge=0, le=5, description="Dataset spice level range is 0–5."),
    max_price: int | None = Query(default=None, gt=0, description="Maximum dish price in integer INR rupees."),
    exclude_allergens: list[str] | None = Query(
        default=None,
        description="Repeatable or comma-separated allergens to exclude (e.g. peanut,dairy).",
    ),
    strict_allergen_verification: bool | None = Query(
        default=None,
        description="If true, dishes with empty allergen lists are also excluded when exclude_allergens is set.",
    ),
    sort_by: MenuSortOption = Query(default="rating_desc"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    current_user: AuthenticatedUser | None = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
) -> MenuResponse:
    allergens = _expand_allergen_params(exclude_allergens)
    return get_menu(
        db,
        restaurant_id,
        veg_type=veg_type,
        vegetarian_only=vegetarian_only,
        jain_friendly=jain_friendly,
        min_spice_level=min_spice_level,
        max_spice_level=max_spice_level,
        max_price=max_price,
        exclude_allergens=allergens,
        profile_allergens=current_user.profile.allergens if current_user else None,
        strict_allergen_verification=strict_allergen_verification,
        requested_diet=current_user.profile.diet if current_user else None,
        sort_by=sort_by,
        page=page,
        page_size=page_size,
    )
