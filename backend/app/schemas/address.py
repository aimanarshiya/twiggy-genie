from __future__ import annotations

import re
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

ShortText = Annotated[str, Field(min_length=1, max_length=200)]


class DeliveryAddressFields(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str = Field(min_length=1, max_length=40)
    recipient_name: str = Field(min_length=1, max_length=100)
    phone_number: str | None = Field(default=None, max_length=20)
    house_details: str = Field(min_length=1, max_length=200)
    street_locality: str = Field(min_length=1, max_length=200)
    city: str = Field(min_length=1, max_length=100)
    state: str = Field(min_length=1, max_length=100)
    postal_code: str = Field(min_length=6, max_length=6)
    country: str = Field(default="India", min_length=1, max_length=80)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)

    @field_validator("label", "recipient_name", "house_details", "street_locality", "city", "state", "country")
    @classmethod
    def _strip_required_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("This field must not be blank.")
        return cleaned

    @field_validator("postal_code")
    @classmethod
    def _validate_indian_postal_code(cls, value: str) -> str:
        cleaned = value.strip()
        if not re.fullmatch(r"[1-9][0-9]{5}", cleaned):
            raise ValueError("Postal code must be a valid six digit Indian PIN code.")
        return cleaned

    @field_validator("country")
    @classmethod
    def _validate_supported_country(cls, value: str) -> str:
        if value.strip().casefold() != "india":
            raise ValueError("Delivery addresses are currently supported in India only.")
        return "India"

    @field_validator("phone_number")
    @classmethod
    def _validate_phone(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        cleaned = value.strip()
        if not re.fullmatch(r"(?:\+91[ -]?)?[6-9][0-9]{9}", cleaned):
            raise ValueError("Phone number must be a valid Indian mobile number.")
        return cleaned

    @model_validator(mode="after")
    def _coordinates_paired(self) -> "DeliveryAddressFields":
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("Latitude and longitude must be provided together.")
        return self


class DeliveryAddressCreate(DeliveryAddressFields):
    is_default: bool = False


class DeliveryAddressUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str | None = Field(default=None, min_length=1, max_length=40)
    recipient_name: str | None = Field(default=None, min_length=1, max_length=100)
    phone_number: str | None = Field(default=None, max_length=20)
    house_details: str | None = Field(default=None, min_length=1, max_length=200)
    street_locality: str | None = Field(default=None, min_length=1, max_length=200)
    city: str | None = Field(default=None, min_length=1, max_length=100)
    state: str | None = Field(default=None, min_length=1, max_length=100)
    postal_code: str | None = Field(default=None, min_length=6, max_length=6)
    country: str | None = Field(default=None, min_length=1, max_length=80)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)

    @model_validator(mode="after")
    def _coordinates_paired(self) -> "DeliveryAddressUpdate":
        fields = self.model_fields_set
        if ("latitude" in fields) != ("longitude" in fields):
            raise ValueError("Latitude and longitude must be updated together.")
        if "latitude" in fields and (self.latitude is None) != (self.longitude is None):
            raise ValueError("Latitude and longitude must be cleared or provided together.")
        return self


class DeliveryAddressOut(DeliveryAddressFields):
    id: str
    is_default: bool
