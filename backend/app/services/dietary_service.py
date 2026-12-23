from __future__ import annotations

from dataclasses import dataclass, field

from app.core.config import get_settings
from app.core.errors import GuardrailViolationError
from app.guardrails.allergens import check_allergen_compliance
from app.guardrails.dietary import check_dietary_compliance
from app.models.dish import Dish
from app.schemas.auth import UserProfile
from app.schemas.dish import AllergenDataStatus


@dataclass
class DishComplianceResult:
    diet_ok: bool
    allergen_ok: bool
    allergens: list[str]
    allergen_data_status: AllergenDataStatus
    warnings: list[str] = field(default_factory=list)
    violation_code: str | None = None
    violation_message: str | None = None


def evaluate_dish_compliance(
    dish: Dish,
    profile: UserProfile,
    *,
    strict_allergen_verification: bool | None = None,
) -> DishComplianceResult:
    """Delegate dietary and allergen checks to the canonical guardrail modules."""
    strict = (
        get_settings().strict_allergen_verification
        if strict_allergen_verification is None
        else strict_allergen_verification
    )

    allergen_result = check_allergen_compliance(
        dish_id=dish.id,
        raw_allergens=dish.allergens,
        restricted_allergens=profile.allergens,
        strict_verification=strict,
    )
    diet_result = check_dietary_compliance(
        dish_id=dish.id,
        veg_type=dish.veg_type,
        jain_friendly=bool(dish.jain_friendly),
        profile_diet=profile.diet,
    )

    if not diet_result.ok:
        return DishComplianceResult(
            diet_ok=False,
            allergen_ok=allergen_result.ok,
            allergens=allergen_result.allergens,
            allergen_data_status=allergen_result.status,
            warnings=list(allergen_result.warnings),
            violation_code=diet_result.code,
            violation_message=diet_result.message,
        )

    if not allergen_result.ok:
        return DishComplianceResult(
            diet_ok=True,
            allergen_ok=False,
            allergens=allergen_result.allergens,
            allergen_data_status=allergen_result.status,
            warnings=list(allergen_result.warnings),
            violation_code=allergen_result.code,
            violation_message=allergen_result.message,
        )

    return DishComplianceResult(
        diet_ok=True,
        allergen_ok=True,
        allergens=allergen_result.allergens,
        allergen_data_status=allergen_result.status,
        warnings=list(allergen_result.warnings),
    )


def enforce_dish_for_profile(
    dish: Dish,
    profile: UserProfile,
    *,
    strict_allergen_verification: bool | None = None,
) -> DishComplianceResult:
    result = evaluate_dish_compliance(
        dish,
        profile,
        strict_allergen_verification=strict_allergen_verification,
    )
    if not result.diet_ok or not result.allergen_ok:
        raise GuardrailViolationError(
            code=result.violation_code or "GUARDRAIL_VIOLATION",
            message=result.violation_message or "Dish violates user dietary or allergen restrictions.",
            details={
                "dish_id": dish.id,
                "allergen_data_status": result.allergen_data_status,
            },
        )
    return result
