import { apiRequest, type AccessTokenProvider } from "./client";
import type { DeliveryAddress, DeliveryAddressInput } from "./types";

export function listAddresses(getAccessToken: AccessTokenProvider, signal?: AbortSignal) {
  return apiRequest<DeliveryAddress[]>({ method: "GET", path: "/api/addresses", auth: "required", getAccessToken, signal });
}

export function createAddress(getAccessToken: AccessTokenProvider, body: DeliveryAddressInput) {
  return apiRequest<DeliveryAddress>({ method: "POST", path: "/api/addresses", body, auth: "required", getAccessToken });
}

export function updateAddress(
  getAccessToken: AccessTokenProvider,
  addressId: string,
  body: Partial<DeliveryAddressInput>,
) {
  return apiRequest<DeliveryAddress>({
    method: "PATCH",
    path: `/api/addresses/${encodeURIComponent(addressId)}`,
    body,
    auth: "required",
    getAccessToken,
  });
}

export function setDefaultAddress(getAccessToken: AccessTokenProvider, addressId: string) {
  return apiRequest<DeliveryAddress>({
    method: "POST",
    path: `/api/addresses/${encodeURIComponent(addressId)}/default`,
    auth: "required",
    getAccessToken,
  });
}

export function deleteAddress(getAccessToken: AccessTokenProvider, addressId: string) {
  return apiRequest<void>({
    method: "DELETE",
    path: `/api/addresses/${encodeURIComponent(addressId)}`,
    auth: "required",
    getAccessToken,
  });
}
