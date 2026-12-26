from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.api.auth import get_current_supabase_customer
from app.database.connection import get_db
from app.schemas.auth import AuthenticatedUser
from app.schemas.genie import (
    GenieChatRequest,
    GenieChatResponse,
    GenieConversationDetailResponse,
    GenieConversationListResponse,
)
from app.services.genie_persistence_service import (
    delete_conversation,
    get_conversation_detail,
    list_user_conversations,
)
from app.services.genie_service import run_genie_chat

router = APIRouter(prefix="/genie", tags=["genie"])


@router.post(
    "/chat",
    response_model=GenieChatResponse,
    summary="Send a message to the Genie AI food-commerce orchestrator",
)
def genie_chat(
    payload: GenieChatRequest,
    request: Request,
    current_user: AuthenticatedUser = Depends(get_current_supabase_customer),
    db: Session = Depends(get_db),
) -> GenieChatResponse:
    """Authenticate strictly via Supabase customer JWT and run a persistent, sandboxed Genie turn."""
    request_id = getattr(request.state, "request_id", None) or request.headers.get("X-Request-ID")
    return run_genie_chat(db, current_user, payload, request_id=request_id)


@router.get(
    "/conversations",
    response_model=GenieConversationListResponse,
    summary="List persisted Genie conversations owned by the authenticated customer",
)
def get_genie_conversations(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: AuthenticatedUser = Depends(get_current_supabase_customer),
    db: Session = Depends(get_db),
) -> GenieConversationListResponse:
    return list_user_conversations(db, current_user, page=page, page_size=page_size)


@router.get(
    "/conversations/{conversation_id}",
    response_model=GenieConversationDetailResponse,
    summary="Read an owned Genie conversation and its ordered message transcript",
)
def get_genie_conversation(
    conversation_id: str,
    limit: int = Query(default=100, ge=1, le=200),
    current_user: AuthenticatedUser = Depends(get_current_supabase_customer),
    db: Session = Depends(get_db),
) -> GenieConversationDetailResponse:
    return get_conversation_detail(db, current_user, conversation_id, limit=limit)


@router.delete(
    "/conversations/{conversation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Hard-delete an owned Genie conversation and cascade-delete its messages",
)
def remove_genie_conversation(
    conversation_id: str,
    current_user: AuthenticatedUser = Depends(get_current_supabase_customer),
    db: Session = Depends(get_db),
) -> Response:
    delete_conversation(db, current_user, conversation_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
