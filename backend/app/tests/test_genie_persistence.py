from __future__ import annotations

import uuid
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.core.errors import ConflictError, NotFoundError, ValidationAppError
from app.models.genie import GenieConversation, GenieMessage
from app.models.user import User
from app.schemas.auth import AuthenticatedUser, UserProfile
from app.schemas.genie import GenieChatResponse, GenieUsageMetadata
from app.services.genie_persistence_service import (
    GENIE_HISTORY_WINDOW_MESSAGES,
    GENIE_MAX_PERSISTED_CONTENT_CHARS,
    _validate_reply_target_in_session,
    compute_message_sha256,
    delete_conversation,
    get_conversation_detail,
    list_user_conversations,
    load_recent_history_for_model,
    persist_chat_turn,
)


def _create_user(db_session, label: str) -> AuthenticatedUser:
    uid = str(uuid.uuid5(uuid.NAMESPACE_DNS, f"twiggy-genie-persist.{label}"))
    if db_session.get(User, uid) is None:
        db_session.add(User(id=uid, email=f"{label}@example.test", profile_json={}))
        db_session.commit()
    return AuthenticatedUser(user_id=uid, subject=f"supabase:{uid}", profile=UserProfile())


def _sample_response(
    text: str,
    *,
    model: str = "gemini-3.5-flash-lite",
    cost: float | None = 0.00123456,
) -> GenieChatResponse:
    return GenieChatResponse(
        assistant_message=text,
        model=model,
        usage=GenieUsageMetadata(
            input_tokens=100,
            output_tokens=25,
            total_tokens=125,
            estimated_cost_usd=cost,
        ),
    )


def test_history_window_returns_last_12_messages_in_order_text_only(db_session):
    user = _create_user(db_session, "history-owner")
    conv_id: str | None = None
    # Persist 8 turns = 16 messages
    for turn in range(1, 9):
        resp = persist_chat_turn(
            db_session,
            user,
            conversation_id=conv_id,
            user_message=f"User turn {turn}",
            client_message_id=f"cmsg-{turn}",
            message_sha256=compute_message_sha256(f"User turn {turn}", conv_id),
            response=_sample_response(f"Assistant turn {turn}"),
        )
        conv_id = resp.conversation_id

    assert conv_id is not None
    assert GENIE_HISTORY_WINDOW_MESSAGES == 12

    history = load_recent_history_for_model(db_session, user, conv_id)
    assert len(history) == 12
    assert history[0] == {"type": "user_input", "content": [{"type": "text", "text": "User turn 3"}]}
    assert history[1] == {"type": "model_output", "content": [{"type": "text", "text": "Assistant turn 3"}]}
    assert history[-2] == {"type": "user_input", "content": [{"type": "text", "text": "User turn 8"}]}
    assert history[-1] == {"type": "model_output", "content": [{"type": "text", "text": "Assistant turn 8"}]}
    # Prior tool outputs / cards / pending actions are NEVER replayed as model authority.
    assert all(step["type"] in {"user_input", "model_output"} for step in history)


def test_reply_target_validation_blocks_cross_conversation_cross_user_and_assistant_parent(db_session):
    alice = _create_user(db_session, "alice-reply")
    bob = _create_user(db_session, "bob-reply")

    turn_a = persist_chat_turn(
        db_session,
        alice,
        conversation_id=None,
        user_message="Alice message 1",
        client_message_id="alice-1",
        message_sha256=compute_message_sha256("Alice message 1", None),
        response=_sample_response("Alice reply 1"),
    )
    turn_b = persist_chat_turn(
        db_session,
        bob,
        conversation_id=None,
        user_message="Bob message 1",
        client_message_id="bob-1",
        message_sha256=compute_message_sha256("Bob message 1", None),
        response=_sample_response("Bob reply 1"),
    )
    turn_a2 = persist_chat_turn(
        db_session,
        alice,
        conversation_id=None,
        user_message="Alice other conv",
        client_message_id="alice-2",
        message_sha256=compute_message_sha256("Alice other conv", None),
        response=_sample_response("Alice other reply"),
    )

    detail_a = get_conversation_detail(db_session, alice, turn_a.conversation_id)
    detail_b = get_conversation_detail(db_session, bob, turn_b.conversation_id)
    detail_a2 = get_conversation_detail(db_session, alice, turn_a2.conversation_id)

    alice_assistant_id = detail_a.messages[1].id
    bob_user_id = detail_b.messages[0].id
    other_conv_user_id = detail_a2.messages[0].id

    # Cross-conversation
    with pytest.raises(ValidationAppError):
        _validate_reply_target_in_session(
            db_session,
            conversation_id=turn_a.conversation_id,
            user_id=alice.user_id,
            in_reply_to_message_id=other_conv_user_id,
        )
    # Cross-user
    with pytest.raises(ValidationAppError):
        _validate_reply_target_in_session(
            db_session,
            conversation_id=turn_a.conversation_id,
            user_id=alice.user_id,
            in_reply_to_message_id=bob_user_id,
        )
    # Assistant role parent
    with pytest.raises(ValidationAppError):
        _validate_reply_target_in_session(
            db_session,
            conversation_id=turn_a.conversation_id,
            user_id=alice.user_id,
            in_reply_to_message_id=alice_assistant_id,
        )


def test_composite_fk_prevents_cross_user_message_insert(db_session):
    alice = _create_user(db_session, "alice-fk")
    bob = _create_user(db_session, "bob-fk")

    conv = GenieConversation(id=str(uuid.uuid4()), user_id=alice.user_id, title="Alice thread")
    db_session.add(conv)
    db_session.commit()

    # Bob cannot insert a message into Alice's conversation at the DB engine level.
    db_session.add(
        GenieMessage(
            id=str(uuid.uuid4()),
            conversation_id=conv.id,
            user_id=bob.user_id,
            seq=1,
            role="user",
            content="Spoofed message",
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_db_check_constraints_and_exact_cost_precision(db_session):
    user = _create_user(db_session, "checks-user")
    digest = compute_message_sha256("Hello", None)

    resp = persist_chat_turn(
        db_session,
        user,
        conversation_id=None,
        user_message="Hello",
        client_message_id="cost-check-1",
        message_sha256=digest,
        response=_sample_response("Hi!", cost=0.00123456),
    )
    assistant = db_session.scalar(
        select(GenieMessage).where(
            GenieMessage.conversation_id == resp.conversation_id,
            GenieMessage.role == "assistant",
        )
    )
    assert assistant is not None
    assert assistant.estimated_cost_usd == Decimal("0.00123456")

    # Duplicate (user_id, client_message_id) with different message raises CLIENT_MESSAGE_ID_CONFLICT
    with pytest.raises(ConflictError) as exc_info:
        persist_chat_turn(
            db_session,
            user,
            conversation_id=None,
            user_message="Tampered",
            client_message_id="cost-check-1",
            message_sha256=compute_message_sha256("Tampered", None),
            response=_sample_response("Nope"),
        )
    assert exc_info.value.code == "CLIENT_MESSAGE_ID_CONFLICT"

    # Identical retry hitting unique constraint returns winning persisted turn deduplicated=True
    winner = persist_chat_turn(
        db_session,
        user,
        conversation_id=None,
        user_message="Hello",
        client_message_id="cost-check-1",
        message_sha256=digest,
        response=_sample_response("Should not overwrite"),
    )
    assert winner.deduplicated is True
    assert winner.assistant_message == "Hi!"

    # Negative token count rejected by DB check constraint
    db_session.add(
        GenieMessage(
            id=str(uuid.uuid4()),
            conversation_id=resp.conversation_id,
            user_id=user.user_id,
            seq=99,
            role="assistant",
            content="Bad tokens",
            input_tokens=-5,
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_user_and_conversation_hard_delete_cascade(db_session):
    user = _create_user(db_session, "cascade-user")
    t1 = persist_chat_turn(
        db_session,
        user,
        conversation_id=None,
        user_message="First",
        client_message_id=None,
        message_sha256=None,
        response=_sample_response("Reply 1"),
    )
    assert db_session.scalar(select(func.count()).select_from(GenieMessage)) == 2

    delete_conversation(db_session, user, t1.conversation_id)
    assert db_session.scalar(select(func.count()).select_from(GenieConversation)) == 0
    assert db_session.scalar(select(func.count()).select_from(GenieMessage)) == 0

    with pytest.raises(NotFoundError):
        delete_conversation(db_session, user, t1.conversation_id)


def test_migration_sql_static_review_checks():
    migration_path = (
        Path(__file__).resolve().parents[3]
        / "supabase"
        / "migrations"
        / "20261225223500_add_genie_conversations.sql"
    )
    sql = migration_path.read_text(encoding="utf-8")

    assert "BEGIN;" in sql
    assert "COMMIT;" in sql
    assert "CREATE TABLE public.genie_conversations" in sql
    assert "CREATE TABLE public.genie_messages" in sql
    assert "UNIQUE (id, user_id)" in sql
    assert "FOREIGN KEY (conversation_id, user_id)" in sql
    assert "ON DELETE CASCADE" in sql
    assert "fn_validate_genie_message_reply()" in sql
    assert "SET search_path = pg_catalog, public" in sql
    assert "CREATE TRIGGER trg_validate_genie_message_reply" in sql
    assert "REVOKE ALL ON TABLE" in sql
    assert 'FROM "anon", "authenticated", "service_role"' in sql
    assert 'TO "postgres"' in sql
    assert "ALTER TABLE public.genie_conversations ENABLE ROW LEVEL SECURITY;" in sql
    assert "ALTER TABLE public.genie_messages ENABLE ROW LEVEL SECURITY;" in sql
    assert "FORCE ROW LEVEL SECURITY" not in sql
    assert "u.supabase_auth_id = (SELECT auth.uid())" in sql
    assert "u.is_active = true" in sql
    assert "numeric(14, 8)" in sql
    assert "DROP TABLE" not in sql
    assert "jsonb" not in sql.lower()
    assert "ix_genie_conversations_user_last_msg" in sql
    assert "NULLS LAST" in sql


def test_digest_canonicalizes_uuid_case_and_long_assistant_reply_truncates_safely(db_session):
    conv_uuid = str(uuid.uuid4())
    assert compute_message_sha256("hi", conv_uuid.upper()) == compute_message_sha256(
        "hi", conv_uuid.lower()
    )

    user = _create_user(db_session, "truncate-user")
    huge_text = "A" * (GENIE_MAX_PERSISTED_CONTENT_CHARS + 500)
    saved = persist_chat_turn(
        db_session,
        user,
        conversation_id=None,
        user_message="Give me a very long reply",
        client_message_id="long-1",
        message_sha256=compute_message_sha256("Give me a very long reply", None),
        response=_sample_response(huge_text),
    )
    assert len(saved.assistant_message) <= GENIE_MAX_PERSISTED_CONTENT_CHARS
    assert any("truncated" in w.lower() for w in saved.warnings)


def test_list_conversations_orders_null_last_message_at_last(db_session):
    user = _create_user(db_session, "sort-user")
    empty_conv = GenieConversation(
        id=str(uuid.uuid4()),
        user_id=user.user_id,
        title="Empty draft",
        last_message_at=None,
    )
    db_session.add(empty_conv)
    db_session.commit()

    active = persist_chat_turn(
        db_session,
        user,
        conversation_id=None,
        user_message="Active thread",
        client_message_id=None,
        message_sha256=None,
        response=_sample_response("Hello!"),
    )

    listed = list_user_conversations(db_session, user)
    assert [c.id for c in listed.items] == [active.conversation_id, empty_conv.id]
