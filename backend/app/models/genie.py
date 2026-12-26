from __future__ import annotations

import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    desc,
    text,
)
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql.elements import ColumnElement

from app.database.base import Base


class _DescNullsLast(ColumnElement[datetime | None]):
    """Render `col DESC NULLS LAST` on PostgreSQL and `col DESC` on SQLite."""

    inherit_cache = True
    type = DateTime(timezone=True)

    def __init__(self, column_name: str) -> None:
        self.column_name = column_name


@compiles(_DescNullsLast, "postgresql")
def _compile_desc_nulls_last_postgresql(element: _DescNullsLast, compiler: Any, **kw: Any) -> str:
    return f"{compiler.preparer.quote_identifier(element.column_name)} DESC NULLS LAST"


@compiles(_DescNullsLast)
def _compile_desc_nulls_last_default(element: _DescNullsLast, compiler: Any, **kw: Any) -> str:
    return f"{compiler.preparer.quote_identifier(element.column_name)} DESC"


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _new_uuid() -> str:
    return str(uuid.uuid4())


class GenieConversation(Base):
    """Customer-owned Genie AI conversation thread."""

    __tablename__ = "genie_conversations"
    __table_args__ = (
        UniqueConstraint("id", "user_id", name="uq_genie_conversations_id_user"),
        CheckConstraint("status IN ('active', 'archived')", name="ck_genie_conversations_status"),
        CheckConstraint("message_count >= 0", name="ck_genie_conversations_message_count_nonneg"),
        CheckConstraint(
            "title IS NULL OR length(trim(title)) > 0",
            name="ck_genie_conversations_title_nonempty",
        ),
        Index(
            "ix_genie_conversations_user_last_msg",
            "user_id",
            _DescNullsLast("last_message_at"),
            desc("created_at"),
            desc("id"),
            postgresql_using="btree",
        ),
        Index(
            "ix_genie_conversations_user_status_last_msg",
            "user_id",
            "status",
            _DescNullsLast("last_message_at"),
            desc("created_at"),
            postgresql_using="btree",
        ),
    )

    id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False),
        primary_key=True,
        default=_new_uuid,
    )

    user_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )

    title: Mapped[str | None] = mapped_column(
        String(160),
        nullable=True,
    )

    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="active",
        server_default=text("'active'"),
    )

    message_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )

    last_message_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
        onupdate=_utc_now,
    )

    messages: Mapped[list["GenieMessage"]] = relationship(
        back_populates="conversation",
        order_by="GenieMessage.seq.asc()",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class GenieMessage(Base):
    """Append-only Genie conversation message (user or assistant role)."""

    __tablename__ = "genie_messages"
    __table_args__ = (
        ForeignKeyConstraint(
            ["conversation_id", "user_id"],
            ["genie_conversations.id", "genie_conversations.user_id"],
            name="genie_messages_conversation_user_fkey",
            ondelete="CASCADE",
        ),
        UniqueConstraint("conversation_id", "seq", name="uq_genie_messages_conversation_seq"),
        CheckConstraint("seq >= 1", name="ck_genie_messages_seq_positive"),
        CheckConstraint("role IN ('user', 'assistant')", name="ck_genie_messages_role"),
        CheckConstraint(
            "length(trim(content)) >= 1 AND length(content) <= 16000",
            name="ck_genie_messages_content_length",
        ),
        CheckConstraint(
            "client_message_id IS NULL OR role = 'user'",
            name="ck_genie_messages_client_msg_role",
        ),
        CheckConstraint(
            "client_message_id IS NULL OR length(trim(client_message_id)) >= 1",
            name="ck_genie_messages_client_msg_nonempty",
        ),
        CheckConstraint(
            "(client_message_id IS NULL AND message_sha256 IS NULL) OR "
            "(client_message_id IS NOT NULL AND message_sha256 IS NOT NULL AND length(message_sha256) = 64)",
            name="ck_genie_messages_sha_pairing",
        ),
        CheckConstraint(
            "in_reply_to_message_id IS NULL OR role = 'assistant'",
            name="ck_genie_messages_reply_role",
        ),
        CheckConstraint(
            "in_reply_to_message_id IS NULL OR in_reply_to_message_id <> id",
            name="ck_genie_messages_no_self_reply",
        ),
        CheckConstraint(
            "prompt_injection_detected = false OR role = 'assistant'",
            name="ck_genie_messages_prompt_injection_role",
        ),
        CheckConstraint(
            "model IS NULL OR role = 'assistant'",
            name="ck_genie_messages_model_role",
        ),
        CheckConstraint("input_tokens IS NULL OR input_tokens >= 0", name="ck_genie_messages_input_tokens_nonneg"),
        CheckConstraint("output_tokens IS NULL OR output_tokens >= 0", name="ck_genie_messages_output_tokens_nonneg"),
        CheckConstraint("thought_tokens IS NULL OR thought_tokens >= 0", name="ck_genie_messages_thought_tokens_nonneg"),
        CheckConstraint("tool_use_tokens IS NULL OR tool_use_tokens >= 0", name="ck_genie_messages_tool_use_tokens_nonneg"),
        CheckConstraint("cached_tokens IS NULL OR cached_tokens >= 0", name="ck_genie_messages_cached_tokens_nonneg"),
        CheckConstraint("total_tokens IS NULL OR total_tokens >= 0", name="ck_genie_messages_total_tokens_nonneg"),
        CheckConstraint("estimated_cost_usd IS NULL OR estimated_cost_usd >= 0", name="ck_genie_messages_cost_nonneg"),
        Index("ix_genie_messages_conversation_seq", "conversation_id", "seq"),
        Index(
            "uq_genie_messages_user_client_msg_id",
            "user_id",
            "client_message_id",
            unique=True,
            postgresql_where=text("client_message_id IS NOT NULL AND role = 'user'"),
            sqlite_where=text("client_message_id IS NOT NULL AND role = 'user'"),
        ),
        Index(
            "uq_genie_messages_in_reply_to",
            "in_reply_to_message_id",
            unique=True,
            postgresql_where=text("in_reply_to_message_id IS NOT NULL"),
            sqlite_where=text("in_reply_to_message_id IS NOT NULL"),
        ),
    )

    id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False),
        primary_key=True,
        default=_new_uuid,
    )

    conversation_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False),
        nullable=False,
    )

    user_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    seq: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    role: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )

    content: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    client_message_id: Mapped[str | None] = mapped_column(
        String(128),
        nullable=True,
    )

    message_sha256: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
    )

    in_reply_to_message_id: Mapped[str | None] = mapped_column(
        Uuid(as_uuid=False),
        ForeignKey("genie_messages.id", ondelete="SET NULL"),
        nullable=True,
    )

    cards_json: Mapped[dict[str, Any] | None] = mapped_column(
        JSON,
        nullable=True,
    )

    tool_calls_json: Mapped[list[dict[str, Any]] | None] = mapped_column(
        JSON,
        nullable=True,
    )

    pending_actions_json: Mapped[list[dict[str, Any]] | None] = mapped_column(
        JSON,
        nullable=True,
    )

    warnings_json: Mapped[list[str] | None] = mapped_column(
        JSON,
        nullable=True,
    )

    prompt_injection_detected: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )

    model: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )

    input_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    thought_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    tool_use_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cached_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)

    estimated_cost_usd: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 8),
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
        index=True,
    )

    conversation: Mapped["GenieConversation"] = relationship(
        back_populates="messages",
    )
