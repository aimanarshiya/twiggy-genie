from __future__ import annotations

from dataclasses import dataclass

VALID_VEG_TYPES = frozenset({"veg", "egg", "nonveg"})


@dataclass(frozen=True)
class DietaryCheckResult:
    ok: bool
    code: str | None = None
    message: str | None = None


def check_dietary_compliance(
    *,
    dish_id: str,
    veg_type: str | None,
    jain_friendly: bool | None,
    profile_diet: str | None,
) -> DietaryCheckResult:
    """Enforce dietary restrictions strictly from authoritative DB fields (never dish names)."""
    if veg_type not in VALID_VEG_TYPES:
        return DietaryCheckResult(
            ok=False,
            code="DIETARY_DATA_UNKNOWN",
            message=f"Dish '{dish_id}' has invalid or missing veg_type '{veg_type}'.",
        )

    if profile_diet is None or profile_diet == "nonveg":
        return DietaryCheckResult(ok=True)

    if profile_diet == "veg":
        if veg_type != "veg":
            return DietaryCheckResult(
                ok=False,
                code="DIETARY_VIOLATION",
                message=f"Dish '{dish_id}' ({veg_type}) violates vegetarian dietary preference.",
            )
        return DietaryCheckResult(ok=True)

    if profile_diet == "jain":
        # Jain-friendly strictly requires BOTH veg_type == 'veg' AND jain_friendly == True.
        if veg_type != "veg" or jain_friendly is not True:
            return DietaryCheckResult(
                ok=False,
                code="DIETARY_VIOLATION",
                message=f"Dish '{dish_id}' is not marked jain_friendly vegetarian in the dataset.",
            )
        return DietaryCheckResult(ok=True)

    if profile_diet == "egg":
        if veg_type not in ("veg", "egg"):
            return DietaryCheckResult(
                ok=False,
                code="DIETARY_VIOLATION",
                message=f"Dish '{dish_id}' ({veg_type}) violates egg-inclusive vegetarian preference.",
            )
        return DietaryCheckResult(ok=True)

    return DietaryCheckResult(
        ok=False,
        code="DIETARY_PROFILE_UNKNOWN",
        message=f"Unsupported dietary preference '{profile_diet}'.",
    )
