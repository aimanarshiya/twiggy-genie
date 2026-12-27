from __future__ import annotations

import hashlib
import re
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError, ValidationAppError
from app.models.genie import GenieConversation, GenieMessage
from app.schemas.auth import AuthenticatedUser
from app.schemas.cart import CartViewResponse
from app.schemas.dish import DishOut
from app.schemas.genie import (
    GenieChatResponse,
    GenieConversationDetailResponse,
    GenieConversationListResponse,
    GenieConversationSummary,
    GenieMessageOut,
    GeniePendingAction,
    GenieToolExecutionSummary,
    GenieUsageMetadata,
)
from app.schemas.order import OrderOut, OrderPreviewResponse
from app.schemas.restaurant import RestaurantOut
from app.services.restaurant_service import build_pagination_meta

GENIE_HISTORY_WINDOW_MESSAGES = 12
GENIE_MAX_PERSISTED_CONTENT_CHARS = 16000
_MAX_TITLE_LENGTH = 80
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]+")


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def compute_message_sha256(message: str, conversation_id: str | None) -> str:
    """Compute a deterministic lowercase 64-hex SHA-256 digest for idempotency checks.

    Canonicalizes valid UUID conversation IDs to lowercase so case differences
    across client retries never trigger false idempotency conflicts.
    """
    canonical_conv = ""
    if conversation_id:
        cleaned = conversation_id.strip()
        try:
            canonical_conv = str(uuid.UUID(cleaned))
        except (ValueError, AttributeError):
            canonical_conv = cleaned
    encoded = f"{canonical_conv}\n{message}".encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _build_safe_title(message: str) -> str | None:
    cleaned = _CONTROL_CHARS.sub(" ", message).strip()
    cleaned = " ".join(cleaned.split())
    if not cleaned:
        return None
    if len(cleaned) <= _MAX_TITLE_LENGTH:
        return cleaned
    return cleaned[: _MAX_TITLE_LENGTH - 1].rstrip() + "…"


def _parse_conversation_uuid(conversation_id: str) -> str:
    cleaned = conversation_id.strip()
    try:
        return str(uuid.UUID(cleaned))
    except (ValueError, AttributeError):
        raise NotFoundError(
            "Conversation was not found.",
            code="CONVERSATION_NOT_FOUND",
        ) from None


def _serialize_conversation_summary(conv: GenieConversation) -> GenieConversationSummary:
    return GenieConversationSummary(
        id=conv.id,
        title=conv.title,
        status=conv.status,  # type: ignore[arg-type]
        message_count=int(conv.message_count),
        last_message_at=conv.last_message_at,
        created_at=conv.created_at,
        updated_at=conv.updated_at,
    )


def _extract_usage_from_message(msg: GenieMessage) -> GenieUsageMetadata | None:
    if (
        msg.input_tokens is None
        and msg.output_tokens is None
        and msg.thought_tokens is None
        and msg.tool_use_tokens is None
        and msg.cached_tokens is None
        and msg.total_tokens is None
        and msg.estimated_cost_usd is None
    ):
        return None
    return GenieUsageMetadata(
        input_tokens=msg.input_tokens,
        output_tokens=msg.output_tokens,
        thought_tokens=msg.thought_tokens,
        tool_use_tokens=msg.tool_use_tokens,
        cached_tokens=msg.cached_tokens,
        total_tokens=msg.total_tokens,
        estimated_cost_usd=float(msg.estimated_cost_usd) if msg.estimated_cost_usd is not None else None,
    )


def _serialize_message(msg: GenieMessage) -> GenieMessageOut:
    return GenieMessageOut(
        id=msg.id,
        conversation_id=msg.conversation_id,
        seq=int(msg.seq),
        role=msg.role,  # type: ignore[arg-type]
        content=msg.content,
        client_message_id=msg.client_message_id,
        in_reply_to_message_id=msg.in_reply_to_message_id,
        cards=msg.cards_json,
        tool_calls=[
            GenieToolExecutionSummary.model_validate(item) for item in (msg.tool_calls_json or [])
        ],
        pending_actions=[
            GeniePendingAction.model_validate(item) for item in (msg.pending_actions_json or [])
        ],
        warnings=list(msg.warnings_json or []),
        prompt_injection_detected=bool(msg.prompt_injection_detected),
        model=msg.model,
        usage=_extract_usage_from_message(msg),
        created_at=msg.created_at,
    )


def _rebuild_chat_response_from_pair(
    user_msg: GenieMessage,
    assistant_msg: GenieMessage,
) -> GenieChatResponse:
    cards = assistant_msg.cards_json or {}
    restaurants = [RestaurantOut.model_validate(r) for r in cards.get("restaurants", [])]
    dishes = [DishOut.model_validate(d) for d in cards.get("dishes", [])]
    cart = CartViewResponse.model_validate(cards["cart"]) if cards.get("cart") is not None else None
    order_preview = (
        OrderPreviewResponse.model_validate(cards["order_preview"])
        if cards.get("order_preview") is not None
        else None
    )
    orders = [OrderOut.model_validate(o) for o in cards.get("orders", [])]
    return GenieChatResponse(
        conversation_id=assistant_msg.conversation_id,
        client_message_id=user_msg.client_message_id,
        deduplicated=True,
        assistant_message=assistant_msg.content,
        restaurants=restaurants,
        dishes=dishes,
        cart=cart,
        order_preview=order_preview,
        orders=orders,
        tool_calls=[
            GenieToolExecutionSummary.model_validate(tc)
            for tc in (assistant_msg.tool_calls_json or [])
        ],
        pending_actions=[
            GeniePendingAction.model_validate(pa)
            for pa in (assistant_msg.pending_actions_json or [])
        ],
        warnings=list(assistant_msg.warnings_json or []),
        prompt_injection_detected=bool(assistant_msg.prompt_injection_detected),
        usage=_extract_usage_from_message(assistant_msg),
        model=assistant_msg.model or "gemini-3.5-flash-lite",
    )


def _validate_reply_target_in_session(
    db: Session,
    *,
    conversation_id: str,
    user_id: str,
    in_reply_to_message_id: str,
) -> None:
    """Service-layer mirror of PostgreSQL trigger fn_validate_genie_message_reply().

    Guarantees same-conversation, same-user, role='user' enforcement across SQLite
    and PostgreSQL alike.
    """
    parent = db.get(GenieMessage, in_reply_to_message_id)
    if parent is None:
        raise ValidationAppError(
            "Referenced reply message does not exist.",
            code="INVALID_REPLY_TARGET",
        )
    if parent.conversation_id != conversation_id:
        raise ValidationAppError(
            "in_reply_to_message_id must belong to the same conversation.",
            code="INVALID_REPLY_TARGET",
        )
    if parent.user_id != user_id:
        raise ValidationAppError(
            "in_reply_to_message_id must belong to the same user.",
            code="INVALID_REPLY_TARGET",
        )
    if parent.role != "user":
        raise ValidationAppError(
            "in_reply_to_message_id must reference a user message.",
            code="INVALID_REPLY_TARGET",
        )


def get_owned_conversation(
    db: Session,
    user: AuthenticatedUser,
    conversation_id: str,
    *,
    for_update: bool = False,
) -> GenieConversation:
    """Fetch a conversation strictly owned by `user`; never discloses foreign IDs."""
    parsed_id = _parse_conversation_uuid(conversation_id)
    stmt = select(GenieConversation).where(
        GenieConversation.id == parsed_id,
        GenieConversation.user_id == user.user_id,
    )
    if for_update:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    conv = db.scalar(stmt)
    if conv is None:
        raise NotFoundError(
            "Conversation was not found.",
            code="CONVERSATION_NOT_FOUND",
        )
    return conv


def list_user_conversations(
    db: Session,
    user: AuthenticatedUser,
    *,
    page: int = 1,
    page_size: int = 20,
) -> GenieConversationListResponse:
    """Return paginated conversation summaries scoped strictly to the authenticated customer."""
    if page < 1:
        raise ValidationAppError("page must be >= 1.", code="INVALID_PAGINATION")
    if page_size < 1 or page_size > 100:
        raise ValidationAppError("page_size must be between 1 and 100.", code="INVALID_PAGINATION")

    total = (
        db.scalar(
            select(func.count())
            .select_from(GenieConversation)
            .where(GenieConversation.user_id == user.user_id)
        )
        or 0
    )
    rows = db.scalars(
        select(GenieConversation)
        .where(GenieConversation.user_id == user.user_id)
        .order_by(
            GenieConversation.last_message_at.desc().nulls_last(),
            GenieConversation.created_at.desc(),
            GenieConversation.id.desc(),
        )
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()

    return GenieConversationListResponse(
        items=[_serialize_conversation_summary(row) for row in rows],
        pagination=build_pagination_meta(page, page_size, int(total)),
    )


def get_conversation_detail(
    db: Session,
    user: AuthenticatedUser,
    conversation_id: str,
    *,
    limit: int = 100,
) -> GenieConversationDetailResponse:
    """Return an owned conversation and its ordered message transcript."""
    if limit < 1 or limit > 200:
        raise ValidationAppError("limit must be between 1 and 200.", code="INVALID_PAGINATION")

    conv = get_owned_conversation(db, user, conversation_id)
    messages = db.scalars(
        select(GenieMessage)
        .where(
            GenieMessage.conversation_id == conv.id,
            GenieMessage.user_id == user.user_id,
        )
        .order_by(GenieMessage.seq.asc())
        .limit(limit)
    ).all()

    return GenieConversationDetailResponse(
        conversation=_serialize_conversation_summary(conv),
        messages=[_serialize_message(msg) for msg in messages],
    )


def delete_conversation(
    db: Session,
    user: AuthenticatedUser,
    conversation_id: str,
) -> None:
    """Hard-delete an owned conversation, cascading to all its persisted messages."""
    parsed_id = _parse_conversation_uuid(conversation_id)
    try:
        result = db.execute(
            delete(GenieConversation).where(
                GenieConversation.id == parsed_id,
                GenieConversation.user_id == user.user_id,
            )
        )
        if result.rowcount != 1:
            db.rollback()
            raise NotFoundError(
                "Conversation was not found.",
                code="CONVERSATION_NOT_FOUND",
            )
        db.commit()
    except NotFoundError:
        raise
    except Exception:
        db.rollback()
        raise


def load_recent_history_for_model(
    db: Session,
    user: AuthenticatedUser,
    conversation_id: str,
    *,
    max_messages: int = GENIE_HISTORY_WINDOW_MESSAGES,
) -> list[dict[str, Any]]:
    """Load the last `max_messages` messages strictly as passive text steps for Gemini.

    Never replays prior tool outputs, prices, or pending actions as authoritative state.
    """
    conv = get_owned_conversation(db, user, conversation_id)
    rows = list(
        db.scalars(
            select(GenieMessage)
            .where(
                GenieMessage.conversation_id == conv.id,
                GenieMessage.user_id == user.user_id,
            )
            .order_by(GenieMessage.seq.desc())
            .limit(max_messages)
        ).all()
    )
    rows.reverse()

    steps: list[dict[str, Any]] = []
    for row in rows:
        step_type = "user_input" if row.role == "user" else "model_output"
        steps.append(
            {
                "type": step_type,
                "content": [{"type": "text", "text": row.content}],
            }
        )
    return steps


def find_persisted_idempotent_turn(
    db: Session,
    user: AuthenticatedUser,
    *,
    client_message_id: str,
    message_sha256: str,
) -> GenieChatResponse | None:
    """Return a previously persisted turn matching `(user_id, client_message_id)` if present."""
    user_msg = db.scalar(
        select(GenieMessage).where(
            GenieMessage.user_id == user.user_id,
            GenieMessage.client_message_id == client_message_id,
            GenieMessage.role == "user",
        )
    )
    if user_msg is None:
        return None
    if user_msg.message_sha256 != message_sha256:
        raise ConflictError(
            "client_message_id was already used with a different message.",
            code="CLIENT_MESSAGE_ID_CONFLICT",
        )
    assistant_msg = db.scalar(
        select(GenieMessage).where(
            GenieMessage.conversation_id == user_msg.conversation_id,
            GenieMessage.user_id == user.user_id,
            GenieMessage.in_reply_to_message_id == user_msg.id,
            GenieMessage.role == "assistant",
        )
    )
    if assistant_msg is None:
        raise ConflictError(
            "A turn with this client_message_id is already being processed; please retry.",
            code="CLIENT_MESSAGE_IN_PROGRESS",
        )
    return _rebuild_chat_response_from_pair(user_msg, assistant_msg)


def load_active_context(
    db: Session,
    user: AuthenticatedUser,
    conversation_id: str,
) -> dict[str, Any] | None:
    """Load the latest persisted conversational result-set marker (dishes vs restaurants)."""
    conv = get_owned_conversation(db, user, conversation_id)
    latest_assistant = db.scalars(
        select(GenieMessage)
        .where(
            GenieMessage.conversation_id == conv.id,
            GenieMessage.user_id == user.user_id,
            GenieMessage.role == "assistant",
        )
        .order_by(GenieMessage.seq.desc())
        .limit(6)
    ).all()

    for row in latest_assistant:
        cards = row.cards_json or {}
        active = cards.get("active_context")
        if isinstance(active, dict) and active.get("result_type") in {
            "dishes",
            "restaurants",
            "orders",
            "cart",
        }:
            return active
    return None


def persist_chat_turn(
    db: Session,
    user: AuthenticatedUser,
    *,
    conversation_id: str | None,
    user_message: str,
    client_message_id: str | None,
    message_sha256: str | None,
    response: GenieChatResponse,
    active_context: dict[str, Any] | None = None,
) -> GenieChatResponse:
    """Persist user + assistant messages atomically and return the updated response.

    If a concurrent duplicate request with the same `(user_id, client_message_id)`
    commits first, rolls back and returns the winning persisted turn with `deduplicated=True`.
    """
    now = _utc_now()
    cards_payload: dict[str, Any] = {
        "restaurants": [r.model_dump(mode="json") for r in response.restaurants],
        "dishes": [d.model_dump(mode="json") for d in response.dishes],
        "cart": response.cart.model_dump(mode="json") if response.cart is not None else None,
        "order_preview": (
            response.order_preview.model_dump(mode="json")
            if response.order_preview is not None
            else None
        ),
        "orders": [o.model_dump(mode="json") for o in response.orders],
    }
    if active_context is not None:
        cards_payload["active_context"] = active_context
    usage = response.usage
    cost_decimal: Decimal | None = None
    if usage is not None and usage.estimated_cost_usd is not None:
        raw_cost = usage.estimated_cost_usd
        if raw_cost < 0:
            raise ValidationAppError(
                "estimated_cost_usd must be non-negative.",
                code="INVALID_USAGE_METADATA",
            )
        cost_decimal = Decimal(f"{raw_cost:.8f}")

    assistant_content = response.assistant_message
    warnings_list = list(response.warnings)
    if len(assistant_content) > GENIE_MAX_PERSISTED_CONTENT_CHARS:
        assistant_content = assistant_content[: GENIE_MAX_PERSISTED_CONTENT_CHARS - 1].rstrip() + "…"
        trunc_note = "Assistant response was truncated to fit the persisted message size limit."
        if trunc_note not in warnings_list:
            warnings_list.append(trunc_note)

    try:
        if conversation_id is None:
            conv = GenieConversation(
                id=str(uuid.uuid4()),
                user_id=user.user_id,
                title=_build_safe_title(user_message),
                status="active",
                message_count=0,
                created_at=now,
                updated_at=now,
            )
            db.add(conv)
            db.flush()
            next_seq = 1
        else:
            conv = get_owned_conversation(db, user, conversation_id, for_update=True)
            max_seq = db.scalar(
                select(func.max(GenieMessage.seq)).where(GenieMessage.conversation_id == conv.id)
            )
            next_seq = int(max_seq or 0) + 1

        user_msg_id = str(uuid.uuid4())
        user_row = GenieMessage(
            id=user_msg_id,
            conversation_id=conv.id,
            user_id=user.user_id,
            seq=next_seq,
            role="user",
            content=user_message,
            client_message_id=client_message_id,
            message_sha256=message_sha256 if client_message_id is not None else None,
            prompt_injection_detected=False,
            created_at=now,
        )
        db.add(user_row)
        db.flush()

        _validate_reply_target_in_session(
            db,
            conversation_id=conv.id,
            user_id=user.user_id,
            in_reply_to_message_id=user_row.id,
        )

        assistant_row = GenieMessage(
            id=str(uuid.uuid4()),
            conversation_id=conv.id,
            user_id=user.user_id,
            seq=next_seq + 1,
            role="assistant",
            content=assistant_content,
            in_reply_to_message_id=user_row.id,
            cards_json=cards_payload,
            tool_calls_json=[tc.model_dump(mode="json") for tc in response.tool_calls],
            pending_actions_json=[pa.model_dump(mode="json") for pa in response.pending_actions],
            warnings_json=warnings_list,
            prompt_injection_detected=bool(response.prompt_injection_detected),
            model=response.model,
            input_tokens=usage.input_tokens if usage is not None else None,
            output_tokens=usage.output_tokens if usage is not None else None,
            thought_tokens=usage.thought_tokens if usage is not None else None,
            tool_use_tokens=usage.tool_use_tokens if usage is not None else None,
            cached_tokens=usage.cached_tokens if usage is not None else None,
            total_tokens=usage.total_tokens if usage is not None else None,
            estimated_cost_usd=cost_decimal,
            created_at=now,
        )
        db.add(assistant_row)

        update_values: dict[str, Any] = {
            "message_count": next_seq + 1,
            "last_message_at": now,
            "updated_at": now,
        }
        if not conv.title:
            update_values["title"] = _build_safe_title(user_message)

        db.execute(
            update(GenieConversation)
            .where(
                GenieConversation.id == conv.id,
                GenieConversation.user_id == user.user_id,
            )
            .values(**update_values)
        )
        db.commit()
        return response.model_copy(
            update={
                "conversation_id": conv.id,
                "client_message_id": client_message_id,
                "deduplicated": False,
                "assistant_message": assistant_content,
                "warnings": warnings_list,
            }
        )
    except IntegrityError:
        db.rollback()
        if client_message_id is not None and message_sha256 is not None:
            existing = find_persisted_idempotent_turn(
                db,
                user,
                client_message_id=client_message_id,
                message_sha256=message_sha256,
            )
            if existing is not None:
                return existing
        raise ConflictError(
            "Conversation was updated concurrently; please retry.",
            code="CONVERSATION_CONFLICT",
        ) from None
    except Exception:
        db.rollback()
        raise
