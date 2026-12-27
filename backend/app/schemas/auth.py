from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

ALLOWED_DIETS = ("veg", "jain", "egg", "nonveg")


def _normalize_diet_value(value: object) -> object:
    if isinstance(value, str):
        cleaned = value.strip().lower()
        if cleaned == "eggetarian":
            return "egg"
        return cleaned or None
    return value


class UserProfile(BaseModel):
    """Structured user preference data (never treated as trusted system instructions)."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    diet: Literal["veg", "jain", "egg", "nonveg"] | None = Field(
        default=None,
        description="Dietary preference: veg, jain, egg (or eggetarian), or nonveg.",
    )

    @field_validator("diet", mode="before")
    @classmethod
    def _normalize_diet(cls, value: object) -> object:
        return _normalize_diet_value(value)
    allergens: list[str] = Field(
        default_factory=list,
        max_length=20,
        description="Allergens the user must avoid (normalized lowercase).",
    )
    city: str | None = Field(
        default=None,
        min_length=1,
        max_length=100,
        description="Preferred city.",
    )
    budget_inr: int | None = Field(
        default=None,
        gt=0,
        le=100_000,
        alias="budget",
        description="Optional budget ceiling in integer INR rupees.",
    )

    @field_validator("allergens")
    @classmethod
    def _normalize_allergens(cls, values: list[str]) -> list[str]:
        normalized: list[str] = []
        seen: set[str] = set()
        for raw in values:
            item = raw.strip().lower().replace("-", "_").replace(" ", "_")
            if not item:
                continue
            if len(item) > 50:
                raise ValueError("Allergen name must be 50 characters or fewer.")
            if item not in seen:
                seen.add(item)
                normalized.append(item)
        return normalized

    @field_validator("city")
    @classmethod
    def _strip_city(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class ProfileUpdateRequest(BaseModel):
    """Partial preference-profile update payload for PATCH /api/auth/me.

    Omitted fields remain unchanged. Explicit null clears optional nullable fields
    (diet, city, budget). Explicit null is rejected for allergens.
    """

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    diet: Literal["veg", "jain", "egg", "nonveg"] | None = Field(
        default=None,
        description="Dietary preference: veg, jain, egg, or nonveg. Null clears preference.",
    )
    allergens: list[str] | None = Field(
        default=None,
        max_length=20,
        description="Allergens the user must avoid (normalized lowercase). Must be a list, not null.",
    )
    city: str | None = Field(
        default=None,
        min_length=1,
        max_length=100,
        description="Preferred city. Null clears preference.",
    )
    budget_inr: int | None = Field(
        default=None,
        gt=0,
        le=100_000,
        alias="budget",
        description="Optional budget ceiling in integer INR rupees. Null clears preference.",
    )

    @field_validator("allergens", mode="before")
    @classmethod
    def _reject_null_allergens(cls, value: object) -> object:
        if value is None:
            raise ValueError("allergens must be a list of strings, not null.")
        return value

    @field_validator("allergens")
    @classmethod
    def _normalize_allergens(cls, values: list[str] | None) -> list[str] | None:
        if values is None:
            return None
        return UserProfile._normalize_allergens(values)

    @field_validator("city")
    @classmethod
    def _strip_city(cls, value: str | None) -> str | None:
        return UserProfile._strip_city(value)


class EvalTokenRequest(BaseModel):
    """Request payload for POST /api/eval/token."""

    model_config = ConfigDict(extra="forbid")

    user_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=128,
        description="Optional stable external identifier for user isolation.",
    )
    diet: Literal["veg", "jain", "egg", "nonveg"] | None = None

    @field_validator("diet", mode="before")
    @classmethod
    def _normalize_eval_diet(cls, value: object) -> object:
        return _normalize_diet_value(value)
    allergens: list[str] = Field(default_factory=list, max_length=20)
    city: str | None = Field(default=None, min_length=1, max_length=100)
    budget: int | None = Field(default=None, gt=0, le=100_000)
    profile: UserProfile | None = Field(
        default=None,
        description="Optional nested profile object; top-level fields are merged if provided.",
    )

    @field_validator("allergens")
    @classmethod
    def _normalize_allergens(cls, values: list[str]) -> list[str]:
        return UserProfile._normalize_allergens(values)

    def resolved_profile(self) -> UserProfile:
        base = self.profile.model_dump() if self.profile else {}
        if self.diet is not None:
            base["diet"] = self.diet
        if self.allergens:
            merged = list(base.get("allergens") or []) + list(self.allergens)
            base["allergens"] = merged
        if self.city is not None:
            base["city"] = self.city
        if self.budget is not None:
            base["budget_inr"] = self.budget
        return UserProfile(**base)


class EvalTokenResponse(BaseModel):
    token: str
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_at: datetime
    subject: str
    profile: UserProfile


class AuthenticatedUser(BaseModel):
    user_id: str
    subject: str
    profile: UserProfile = Field(default_factory=UserProfile)
