from __future__ import annotations

import uuid

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Integer, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


def _new_uuid() -> str:
    return str(uuid.uuid4())


class OrderItem(Base):
    """Immutable snapshot of a dish ordered, priced in integer paise."""

    __tablename__ = "order_items"
    __table_args__ = (
        CheckConstraint("quantity >= 1", name="ck_order_items_quantity_positive"),
        CheckConstraint("unit_price_snapshot_paise > 0", name="ck_order_items_unit_price_positive"),
        CheckConstraint(
            "line_total_paise = quantity * unit_price_snapshot_paise",
            name="ck_order_items_line_total_exact",
        ),
    )

    id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False),
        primary_key=True,
        default=_new_uuid,
    )

    order_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False),
        ForeignKey("orders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    dish_id: Mapped[str] = mapped_column(
        String(10),
        ForeignKey("dishes.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    dish_name_snapshot: Mapped[str] = mapped_column(
        String(200),
        nullable=False,
    )

    quantity: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    unit_price_snapshot_paise: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
    )

    line_total_paise: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
    )

    order: Mapped["Order"] = relationship(back_populates="items")
