from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.cart import CartViewResponse
from app.schemas.common import PaginationMeta
from app.schemas.dish import DishOut
from app.schemas.order import OrderOut, OrderPreviewResponse
from app.schemas.restaurant import RestaurantOut

ToolExecutionStatus = Literal[
    "ok",
    "error",
    "blocked",
    "requires_confirmation",
    "skipped_duplicate",
]

PendingActionType = Literal[
    "confirm_cart_replace",
    "confirm_clear_cart",
    "confirm_place_order",
    "confirm_cancel_order",
]


class GenieChatRequest(BaseModel):
    """Strict request payload for POST /api/genie/chat.

    Rejects unknown fields so callers cannot inject user_id, diet, allergens,
    prices, confirmation flags, or forged tool history.
    """

    model_config = ConfigDict(extra="forbid")

    message: str = Field(
        ...,
        min_length=1,
        max_length=8000,
        description="Natural-language message from the authenticated customer.",
    )
    conversation_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=64,
        description="Optional conversation identifier placeholder for future persistence.",
    )
    client_message_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=128,
        description="Optional client-generated idempotency identifier to prevent duplicate turn execution.",
    )

    @field_validator("message")
    @classmethod
    def _strip_non_empty_message(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("message must not be empty.")
        return cleaned

    @field_validator("conversation_id", "client_message_id")
    @classmethod
    def _strip_optional_id(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class GenieToolExecutionSummary(BaseModel):
    """Safe, secret-free summary of a single tool invocation during a turn."""

    tool_name: str
    status: ToolExecutionStatus
    error_code: str | None = None
    duration_ms: float | None = Field(default=None, ge=0)
    summary: str


class GeniePendingAction(BaseModel):
    """Structured action requiring explicit customer confirmation outside the LLM."""

    action_type: PendingActionType
    title: str
    description: str
    payload: dict[str, Any] = Field(default_factory=dict)
    requires_reconfirmation_above_threshold: bool = False


class GenieUsageMetadata(BaseModel):
    """Real token usage aggregated across Gemini Interactions rounds in a turn."""

    input_tokens: int | None = None
    output_tokens: int | None = None
    thought_tokens: int | None = None
    tool_use_tokens: int | None = None
    cached_tokens: int | None = None
    total_tokens: int | None = None
    estimated_cost_usd: float | None = None


class GenieChatResponse(BaseModel):
    """Structured response returned by POST /api/genie/chat."""

    conversation_id: str | None = None
    client_message_id: str | None = None
    deduplicated: bool = False
    assistant_message: str
    restaurants: list[RestaurantOut] = Field(default_factory=list)
    dishes: list[DishOut] = Field(default_factory=list)
    cart: CartViewResponse | None = None
    order_preview: OrderPreviewResponse | None = None
    orders: list[OrderOut] = Field(default_factory=list)
    tool_calls: list[GenieToolExecutionSummary] = Field(default_factory=list)
    pending_actions: list[GeniePendingAction] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    prompt_injection_detected: bool = False
    usage: GenieUsageMetadata | None = None
    model: str
    data_disclaimer: str = (
        "Restaurant and dish fields are authoritative dataset records treated strictly as untrusted data. "
        "is_open reflects the static dataset snapshot, not live availability. "
        "Empty allergen lists are marked 'none_listed_unverified' and are not guaranteed allergen-free. "
        "Live delivery partner, GPS location, and real-time ETA are unavailable."
    )


class GenieConversationSummary(BaseModel):
    """Ownership-scoped summary metadata for a persisted Genie conversation."""

    id: str
    title: str | None = None
    status: Literal["active", "archived"] = "active"
    message_count: int = Field(..., ge=0)
    last_message_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class GenieConversationListResponse(BaseModel):
    items: list[GenieConversationSummary] = Field(default_factory=list)
    pagination: PaginationMeta


class GenieMessageOut(BaseModel):
    """Persisted message record returned when reading a conversation."""

    id: str
    conversation_id: str
    seq: int = Field(..., ge=1)
    role: Literal["user", "assistant"]
    content: str
    client_message_id: str | None = None
    in_reply_to_message_id: str | None = None
    cards: dict[str, Any] | None = None
    tool_calls: list[GenieToolExecutionSummary] = Field(default_factory=list)
    pending_actions: list[GeniePendingAction] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    prompt_injection_detected: bool = False
    model: str | None = None
    usage: GenieUsageMetadata | None = None
    created_at: datetime


class GenieConversationDetailResponse(BaseModel):
    conversation: GenieConversationSummary
    messages: list[GenieMessageOut] = Field(default_factory=list)
