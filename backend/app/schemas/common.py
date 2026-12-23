from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


def paise_to_rupees_str(amount_paise: int) -> str:
    """Convert integer paise to an exact decimal rupee string without floating-point math."""
    sign = "-" if amount_paise < 0 else ""
    abs_val = abs(amount_paise)
    rupees, paise = divmod(abs_val, 100)
    return f"{sign}{rupees}.{paise:02d}"


class MoneyAmount(BaseModel):
    """Exact monetary representation in integer paise plus string rupee display."""

    amount_paise: int = Field(..., description="Authoritative integer amount in paise (INR * 100).")
    amount_inr: str = Field(..., description="Exact decimal rupee string, e.g. '286.00'.")
    currency: Literal["INR"] = "INR"

    @classmethod
    def from_paise(cls, amount_paise: int) -> "MoneyAmount":
        return cls(
            amount_paise=amount_paise,
            amount_inr=paise_to_rupees_str(amount_paise),
            currency="INR",
        )


class PaginationMeta(BaseModel):
    page: int = Field(..., ge=1)
    page_size: int = Field(..., ge=1, le=100)
    total: int = Field(..., ge=0)
    total_pages: int = Field(..., ge=0)
    has_next: bool
    has_prev: bool


class ErrorDetail(BaseModel):
    code: str
    message: str
    details: dict[str, Any] = Field(default_factory=dict)
    request_id: str | None = None


class ErrorResponse(BaseModel):
    error: ErrorDetail


class ComponentHealth(BaseModel):
    status: Literal["healthy", "unhealthy", "disabled", "unavailable"]
    detail: dict[str, Any] = Field(default_factory=dict)


class HealthResponse(BaseModel):
    status: Literal["healthy", "degraded", "unhealthy"]
    service: str
    version: str
    components: dict[str, ComponentHealth]
