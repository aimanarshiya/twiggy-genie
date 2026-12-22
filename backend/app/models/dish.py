
from sqlalchemy import (
    String,
    Integer,
    Boolean,
    Float,
    ForeignKey,
    JSON
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


class Dish(Base):

    __tablename__ = "dishes"

    id: Mapped[str] = mapped_column(
        String(10),
        primary_key=True
    )

    restaurant_id: Mapped[str] = mapped_column(
        String(10),
        ForeignKey("restaurants.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )

    name: Mapped[str] = mapped_column(
        String(200),
        nullable=False
    )

    veg_type: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        index=True
    )

    jain_friendly: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        index=True
    )

    spice_level: Mapped[int] = mapped_column(
        Integer,
        nullable=False
    )

    allergens: Mapped[list] = mapped_column(
        JSON,
        nullable=False,
        default=list
    )

    price: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        index=True
    )

    prep_minutes: Mapped[int] = mapped_column(
        Integer,
        nullable=False
    )

    rating: Mapped[float] = mapped_column(
        Float,
        nullable=False
    )

    restaurant: Mapped["Restaurant"] = relationship(
        back_populates="dishes"
    )
