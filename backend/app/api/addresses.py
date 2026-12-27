from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app.api.auth import get_current_supabase_customer
from app.database.connection import get_db
from app.schemas.address import DeliveryAddressCreate, DeliveryAddressOut, DeliveryAddressUpdate
from app.schemas.auth import AuthenticatedUser
from app.services import address_service

router = APIRouter(prefix="/addresses", tags=["delivery addresses"])


@router.get("", response_model=list[DeliveryAddressOut], summary="List the authenticated customer's delivery addresses")
def get_my_addresses(
    user: AuthenticatedUser = Depends(get_current_supabase_customer), db: Session = Depends(get_db)
) -> list[DeliveryAddressOut]:
    return address_service.list_addresses(db, user)


@router.post("", response_model=DeliveryAddressOut, status_code=status.HTTP_201_CREATED)
def create_my_address(
    payload: DeliveryAddressCreate,
    user: AuthenticatedUser = Depends(get_current_supabase_customer),
    db: Session = Depends(get_db),
) -> DeliveryAddressOut:
    return address_service.create_address(db, user, payload)


@router.patch("/{address_id}", response_model=DeliveryAddressOut)
def patch_my_address(
    address_id: UUID,
    payload: DeliveryAddressUpdate,
    user: AuthenticatedUser = Depends(get_current_supabase_customer),
    db: Session = Depends(get_db),
) -> DeliveryAddressOut:
    return address_service.update_address(db, user, str(address_id), payload)


@router.post("/{address_id}/default", response_model=DeliveryAddressOut)
def select_default_address(
    address_id: UUID,
    user: AuthenticatedUser = Depends(get_current_supabase_customer),
    db: Session = Depends(get_db),
) -> DeliveryAddressOut:
    return address_service.set_default_address(db, user, str(address_id))


@router.delete("/{address_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_my_address(
    address_id: UUID,
    user: AuthenticatedUser = Depends(get_current_supabase_customer),
    db: Session = Depends(get_db),
) -> Response:
    address_service.delete_address(db, user, str(address_id))
    return Response(status_code=status.HTTP_204_NO_CONTENT)
