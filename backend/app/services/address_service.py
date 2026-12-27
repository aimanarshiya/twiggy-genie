from __future__ import annotations

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError, ValidationAppError
from app.models.delivery_address import DeliveryAddress
from app.models.user import User
from app.schemas.address import DeliveryAddressCreate, DeliveryAddressOut, DeliveryAddressUpdate, DeliveryAddressFields
from app.schemas.auth import AuthenticatedUser


def _get_owned_address(db: Session, user_id: str, address_id: str, *, for_update: bool = False) -> DeliveryAddress:
    stmt = select(DeliveryAddress).where(
        DeliveryAddress.id == address_id.strip(), DeliveryAddress.user_id == user_id
    )
    if for_update:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    address = db.scalar(stmt)
    if address is None:
        raise NotFoundError("Delivery address was not found.", code="ADDRESS_NOT_FOUND")
    return address


def _serialize(address: DeliveryAddress) -> DeliveryAddressOut:
    return DeliveryAddressOut.model_validate(
        {name: getattr(address, name) for name in DeliveryAddressOut.model_fields}
    )


def list_addresses(db: Session, user: AuthenticatedUser) -> list[DeliveryAddressOut]:
    rows = db.scalars(
        select(DeliveryAddress)
        .where(DeliveryAddress.user_id == user.user_id)
        .order_by(DeliveryAddress.is_default.desc(), DeliveryAddress.created_at.asc(), DeliveryAddress.id.asc())
    ).all()
    return [_serialize(row) for row in rows]


def create_address(db: Session, user: AuthenticatedUser, payload: DeliveryAddressCreate) -> DeliveryAddressOut:
    try:
        db.scalar(select(User).where(User.id == user.user_id).with_for_update())
        is_first = db.scalar(
            select(DeliveryAddress.id).where(DeliveryAddress.user_id == user.user_id).limit(1)
        ) is None
        make_default = payload.is_default or is_first
        if make_default:
            db.execute(update(DeliveryAddress).where(DeliveryAddress.user_id == user.user_id).values(is_default=False))
        fields = payload.model_dump(exclude={"is_default"})
        row = DeliveryAddress(user_id=user.user_id, **fields, is_default=make_default)
        db.add(row)
        db.commit()
        db.refresh(row)
        return _serialize(row)
    except Exception:
        db.rollback()
        raise


def update_address(
    db: Session,
    user: AuthenticatedUser,
    address_id: str,
    payload: DeliveryAddressUpdate,
) -> DeliveryAddressOut:
    row = _get_owned_address(db, user.user_id, address_id, for_update=True)
    merged = {name: getattr(row, name) for name in DeliveryAddressFields.model_fields}
    merged.update(payload.model_dump(exclude_unset=True))
    try:
        validated = DeliveryAddressFields.model_validate(merged)
    except Exception as exc:
        raise ValidationAppError("Updated delivery address is invalid.", code="INVALID_ADDRESS") from exc
    for name, value in validated.model_dump().items():
        setattr(row, name, value)
    try:
        db.commit()
        db.refresh(row)
    except Exception:
        db.rollback()
        raise
    return _serialize(row)


def set_default_address(db: Session, user: AuthenticatedUser, address_id: str) -> DeliveryAddressOut:
    try:
        db.scalar(select(User).where(User.id == user.user_id).with_for_update())
        row = _get_owned_address(db, user.user_id, address_id, for_update=True)
        db.execute(update(DeliveryAddress).where(DeliveryAddress.user_id == user.user_id).values(is_default=False))
        row.is_default = True
        db.commit()
        db.refresh(row)
        return _serialize(row)
    except Exception:
        db.rollback()
        raise


def delete_address(db: Session, user: AuthenticatedUser, address_id: str) -> None:
    row = _get_owned_address(db, user.user_id, address_id, for_update=True)
    db.delete(row)
    db.commit()


def get_checkout_address_snapshot(
    db: Session,
    user: AuthenticatedUser,
    address_id: str | None,
) -> dict[str, object] | None:
    if address_id:
        row = _get_owned_address(db, user.user_id, address_id)
    else:
        row = db.scalar(
            select(DeliveryAddress)
            .where(DeliveryAddress.user_id == user.user_id, DeliveryAddress.is_default.is_(True))
            .order_by(DeliveryAddress.created_at.asc())
        )
    if row is None:
        return None
    return {name: getattr(row, name) for name in DeliveryAddressOut.model_fields}
