import { apiRequest, type AccessTokenProvider } from "./client";
import type {
  CancelOrderRequest,
  OrderOut,
  OrderPreviewResponse,
  PlaceOrderRequest,
} from "./types";

/** Creates a short-lived authoritative order preview for the active cart. */
export function previewOrder(
  getAccessToken: AccessTokenProvider,
  addressId?: string,
): Promise<OrderPreviewResponse> {
  const query = addressId ? `?address_id=${encodeURIComponent(addressId)}` : "";
  return apiRequest<OrderPreviewResponse>({
    method: "POST",
    path: `/api/orders/preview${query}`,
    auth: "required",
    getAccessToken,
  });
}

/** Places an explicitly confirmed, idempotent order from a valid preview. */
export function placeOrder(
  getAccessToken: AccessTokenProvider,
  payload: PlaceOrderRequest,
): Promise<OrderOut> {
  return apiRequest<OrderOut>({
    method: "POST",
    path: "/api/orders",
    body: payload,
    auth: "required",
    getAccessToken,
  });
}

/** Lists orders owned by the authenticated customer. */
export function listOrders(
  getAccessToken: AccessTokenProvider,
  signal?: AbortSignal,
): Promise<OrderOut[]> {
  return apiRequest<OrderOut[]>({
    method: "GET",
    path: "/api/orders",
    auth: "required",
    getAccessToken,
    signal,
  });
}

/** Reads status details for an owned order (no fabricated GPS/ETA). */
export function trackOrder(
  getAccessToken: AccessTokenProvider,
  orderId: string,
  signal?: AbortSignal,
): Promise<OrderOut> {
  const safeId = encodeURIComponent(orderId.trim());
  return apiRequest<OrderOut>({
    method: "GET",
    path: `/api/orders/${safeId}`,
    auth: "required",
    getAccessToken,
    signal,
  });
}

/** Cancels an owned order when permitted by the backend order state machine. */
export function cancelOrder(
  getAccessToken: AccessTokenProvider,
  orderId: string,
  payload: CancelOrderRequest,
): Promise<OrderOut> {
  const safeId = encodeURIComponent(orderId.trim());
  return apiRequest<OrderOut>({
    method: "POST",
    path: `/api/orders/${safeId}/cancel`,
    body: payload,
    auth: "required",
    getAccessToken,
  });
}
