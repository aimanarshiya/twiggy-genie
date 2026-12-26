import { apiRequest, type AccessTokenProvider } from "./client";
import type { AddToCartRequest, CartViewResponse, UpdateCartItemRequest } from "./types";

/** Fetches the authenticated customer's active cart (uncached). */
export function getCart(
  getAccessToken: AccessTokenProvider,
  signal?: AbortSignal,
): Promise<CartViewResponse> {
  return apiRequest<CartViewResponse>({
    method: "GET",
    path: "/api/cart",
    auth: "required",
    getAccessToken,
    signal,
  });
}

/**
 * Adds a dish to the authenticated customer's single-restaurant cart.
 * Never sends client-side prices; backend computes authoritative totals.
 */
export function addToCart(
  getAccessToken: AccessTokenProvider,
  payload: AddToCartRequest,
): Promise<CartViewResponse> {
  return apiRequest<CartViewResponse>({
    method: "POST",
    path: "/api/cart/items",
    body: {
      restaurant_id: payload.restaurant_id,
      dish_id: payload.dish_id,
      quantity: payload.quantity ?? 1,
    },
    auth: "required",
    getAccessToken,
  });
}

/** Updates quantity for an existing dish in the authenticated customer's cart. */
export function updateCartItem(
  getAccessToken: AccessTokenProvider,
  dishId: string,
  payload: UpdateCartItemRequest,
): Promise<CartViewResponse> {
  const safeDishId = encodeURIComponent(dishId.trim());
  return apiRequest<CartViewResponse>({
    method: "PATCH",
    path: `/api/cart/items/${safeDishId}`,
    body: { quantity: payload.quantity },
    auth: "required",
    getAccessToken,
  });
}

/** Removes a specific dish from the authenticated customer's active cart. */
export function removeCartItem(
  getAccessToken: AccessTokenProvider,
  dishId: string,
): Promise<CartViewResponse> {
  const safeDishId = encodeURIComponent(dishId.trim());
  return apiRequest<CartViewResponse>({
    method: "DELETE",
    path: `/api/cart/items/${safeDishId}`,
    auth: "required",
    getAccessToken,
  });
}

/** Clears all items from the authenticated customer's active cart idempotently. */
export function clearCart(getAccessToken: AccessTokenProvider): Promise<CartViewResponse> {
  return apiRequest<CartViewResponse>({
    method: "DELETE",
    path: "/api/cart",
    auth: "required",
    getAccessToken,
  });
}
