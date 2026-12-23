from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    JSON,
    String,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _new_uuid() -> str:
    return str(uuid.uuid4())


class OrderConfirmation(Base):
    """Short-lived preview confirmation bound to user, cart version, hash, and total."""

    __tablename__ = "order_confirmations"
    __table_args__ = (
        CheckConstraint("cart_version >= 1", name="ck_order_confirmations_cart_version"),
        CheckConstraint("subtotal_paise >= 0", name="ck_order_confirmations_subtotal_nonneg"),
        CheckConstraint("total_paise >= 0", name="ck_order_confirmations_total_nonneg"),
        CheckConstraint("currency = 'INR'", name="ck_order_confirmations_currency"),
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
        index=True,
    )

    cart_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False),
        ForeignKey("carts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    restaurant_id: Mapped[str] = mapped_column(
        String(10),
        ForeignKey("restaurants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    cart_version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    preview_hash: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        index=True,
    )

    subtotal_paise: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
    )

    total_paise: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
    )

    currency: Mapped[str] = mapped_column(
        String(3),
        nullable=False,
        default="INR",
    )

    requires_reconfirmation: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
    )

    reconfirmed_above_threshold: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
    )

    snapshot_json: Mapped[dict[str, Any]] = mapped_column(
        JSON,
        nullable=False,
    )

    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        index=True,
    )

    consumed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
    )
