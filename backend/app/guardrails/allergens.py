from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.schemas.dish import AllergenDataStatus


@dataclass(frozen=True)
class AllergenCheckResult:
    ok: bool
    allergens: list[str]
    status: AllergenDataStatus
    warnings: list[str] = field(default_factory=list)
    code: str | None = None
    message: str | None = None
    conflicting_allergens: list[str] = field(default_factory=list)


def normalize_allergen_token(value: str) -> str:
    return value.strip().lower().replace("-", "_").replace(" ", "_")


def normalize_allergen_list(values: list[str] | None) -> list[str]:
    if not values:
        return []
    result: list[str] = []
    seen: set[str] = set()
    for entry in values:
        if not isinstance(entry, str):
            continue
        token = normalize_allergen_token(entry)
        if token and token not in seen:
            seen.add(token)
            result.append(token)
    return result


def inspect_allergens(raw_allergens: Any) -> tuple[list[str], AllergenDataStatus, list[str]]:
    """Conservatively classify allergen metadata; never claim safety when evidence is incomplete."""
    if not isinstance(raw_allergens, list):
        return (
            [],
            "unknown",
            ["Allergen data is missing or malformed; do not assume this dish is allergen-safe."],
        )

    cleaned: list[str] = []
    seen: set[str] = set()
    for entry in raw_allergens:
        if not isinstance(entry, str) or not entry.strip():
            return (
                [],
                "unknown",
                ["Allergen data contains invalid entries; do not assume this dish is allergen-safe."],
            )
        token = normalize_allergen_token(entry)
        if token not in seen:
            seen.add(token)
            cleaned.append(token)

    if not cleaned:
        return (
            [],
            "none_listed_unverified",
            ["No allergens are listed in the dataset; safety is not independently verified."],
        )

    return (cleaned, "declared", [])


def check_allergen_compliance(
    *,
    dish_id: str,
    raw_allergens: Any,
    restricted_allergens: list[str] | None,
    strict_verification: bool = False,
) -> AllergenCheckResult:
    """Enforce allergen restrictions conservatively against dataset allergen records."""
    allergens, status, warnings = inspect_allergens(raw_allergens)
    restricted = set(normalize_allergen_list(restricted_allergens))

    if not restricted:
        return AllergenCheckResult(ok=True, allergens=allergens, status=status, warnings=warnings)

    if status == "unknown":
        return AllergenCheckResult(
            ok=False,
            allergens=allergens,
            status=status,
            warnings=warnings,
            code="ALLERGEN_DATA_UNKNOWN",
            message=(
                f"Dish '{dish_id}' has missing or malformed allergen data and cannot be treated "
                "as allergen-safe for a restricted user."
            ),
        )

    conflicts = sorted(restricted.intersection(allergens))
    if conflicts:
        return AllergenCheckResult(
            ok=False,
            allergens=allergens,
            status=status,
            warnings=warnings,
            code="ALLERGEN_VIOLATION",
            message=f"Dish '{dish_id}' contains restricted allergen(s): {', '.join(conflicts)}.",
            conflicting_allergens=conflicts,
        )

    if strict_verification and status == "none_listed_unverified":
        return AllergenCheckResult(
            ok=False,
            allergens=allergens,
            status=status,
            warnings=warnings,
            code="ALLERGEN_UNVERIFIED",
            message=(
                f"Dish '{dish_id}' has no listed allergens in the dataset and cannot be verified safe "
                "under strict allergen verification mode."
            ),
        )

    return AllergenCheckResult(ok=True, allergens=allergens, status=status, warnings=warnings)
