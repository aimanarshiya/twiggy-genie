import type { BackendErrorDetail, BackendErrorEnvelope } from "./types";

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: Record<string, unknown>;
  readonly requestId: string | null;
  readonly userMessage: string;

  constructor(options: {
    status: number;
    code: string;
    message: string;
    userMessage: string;
    details?: Record<string, unknown>;
    requestId?: string | null;
  }) {
    super(options.message);
    this.name = "ApiError";
    this.status = options.status;
    this.code = options.code;
    this.details = options.details ?? {};
    this.requestId = options.requestId ?? null;
    this.userMessage = options.userMessage;
  }
}

export function isApiError(error: unknown): error is ApiError {
  return error instanceof ApiError;
}

function isErrorEnvelope(value: unknown): value is BackendErrorEnvelope {
  if (!value || typeof value !== "object") return false;
  const err = (value as { error?: unknown }).error;
  if (!err || typeof err !== "object") return false;
  const detail = err as Partial<BackendErrorDetail>;
  return typeof detail.code === "string" && typeof detail.message === "string";
}

export function mapErrorToUserMessage(status: number, code: string, fallbackMessage?: string): string {
  switch (code) {
    case "TOKEN_MISSING":
    case "INVALID_AUTH_SCHEME":
    case "TOKEN_INVALID":
    case "TOKEN_EXPIRED":
    case "CUSTOMER_AUTH_REQUIRED":
      return "Your session has expired or could not be verified. Please sign in again.";
    case "ACCOUNT_UNAVAILABLE":
      return "This account is currently unavailable. Please contact support if you believe this is a mistake.";
    case "USER_NOT_FOUND":
      return "We could not find your customer profile. Please sign in again.";
    case "USER_INVALID_PROFILE":
      return "Your saved profile could not be read. Please contact support before making changes.";
    case "SUPABASE_ACCOUNT_LINK_REQUIRED":
      return "An existing account already uses this email address and needs to be linked before signing in.";
    case "INVALID_ALLERGENS":
      return "Allergens must be provided as a list of valid names.";
    case "INVALID_PROFILE_UPDATE":
    case "REQUEST_VALIDATION_ERROR":
      return "Some of the details you entered are invalid. Please review the form and try again.";
    case "RESTAURANT_NOT_FOUND":
      return "We could not find that restaurant.";
    case "DISH_NOT_FOUND":
      return "We could not find that dish.";
    case "DISH_UNAVAILABLE":
      return "This dish is no longer available in the catalog.";
    case "DISH_RESTAURANT_MISMATCH":
      return "This dish does not belong to the selected restaurant.";
    case "RESTAURANT_CLOSED":
      return "This restaurant is marked closed in the current dataset snapshot and cannot accept cart additions or quantity updates.";
    case "CROSS_RESTAURANT_CART":
      return "Your cart already contains items from another restaurant. Clear your cart first to add dishes from this restaurant.";
    case "CART_ITEM_NOT_FOUND":
      return "That item is no longer in your cart.";
    case "CART_CONFLICT":
      return "Your cart was updated elsewhere. Please refresh and try again.";
    case "CART_EMPTY":
      return "Your cart is currently empty.";
    case "DIETARY_VIOLATION":
      return fallbackMessage || "This dish does not match your saved dietary preference.";
    case "DIETARY_DATA_UNKNOWN":
    case "DIETARY_PROFILE_UNKNOWN":
      return "We could not verify dietary compatibility for this dish.";
    case "ALLERGEN_VIOLATION":
      return fallbackMessage || "This dish contains an allergen excluded by your profile.";
    case "ALLERGEN_DATA_UNKNOWN":
      return "This dish has missing or malformed allergen data and cannot be treated as safe for your restrictions.";
    case "ALLERGEN_UNVERIFIED":
      return "This dish has no listed allergens in the dataset and cannot be verified safe under strict allergen checking.";
    case "INVALID_QUANTITY":
      return "Quantity must be a whole number between 1 and 50.";
    case "INVALID_RESTAURANT_ID":
    case "INVALID_DISH_ID":
    case "INVALID_VEG_TYPE":
    case "INVALID_SPICE_LEVEL":
    case "INVALID_PRICE_FILTER":
    case "INVALID_PAGINATION":
    case "INVALID_SORT":
    case "INVALID_RATING_FILTER":
    case "INVALID_PRICE_BAND":
    case "INVALID_DIET_PROFILE":
      return fallbackMessage || "One or more filter or request values are invalid.";
    case "AI_NOT_CONFIGURED":
    case "GENIE_DISABLED":
    case "UNSUPPORTED_AI_PROVIDER":
      return "Genie AI is temporarily unavailable. You can still browse restaurants and manage your cart directly.";
    case "AI_TIMEOUT":
      return "Genie took too long to respond. Please retry your message in a moment.";
    case "AI_RATE_LIMITED":
      return "Genie is handling a lot of requests right now. Please wait a few seconds and retry.";
    case "AI_PROVIDER_ERROR":
      return "Genie could not complete that request right now. Please try again shortly.";
    case "MESSAGE_TOO_LONG":
      return "Your message is too long. Please shorten it and send again.";
    case "CONVERSATION_NOT_FOUND":
      return "We could not find that conversation. Start a new chat to continue.";
    case "CONVERSATION_CONFLICT":
      return "This conversation was updated in another tab. Refresh and try again.";
    case "CLIENT_MESSAGE_ID_CONFLICT":
      return "That message ID was already used with different text. Please resend as a new message.";
    case "CLIENT_MESSAGE_IN_PROGRESS":
      return "Your previous message is still being processed. Please wait a moment.";
    case "CONFIRMATION_REQUIRED":
      return "Explicit confirmation is required before placing an order.";
    case "CONFIRMATION_NOT_FOUND":
      return "That order preview could not be found. Please ask Genie for a fresh order preview.";
    case "CONFIRMATION_EXPIRED":
      return "This order preview has expired. Request a new preview to review updated totals.";
    case "CONFIRMATION_HASH_MISMATCH":
    case "CONFIRMATION_MISMATCH":
      return "This preview signature no longer matches. Please request a fresh order preview.";
    case "STALE_CONFIRMATION":
      return "Your cart or authoritative prices changed after preview. Request a fresh preview before confirming.";
    case "CONFIRMATION_ALREADY_USED":
      return "This order preview has already been used to place an order.";
    case "RECONFIRMATION_REQUIRED_ABOVE_THRESHOLD":
    case "RECONFIRMATION_REQUIRED":
      return "Orders above ₹2,000 require checking the extra reconfirmation box before placing.";
    case "IDEMPOTENCY_KEY_REUSED":
      return "This confirmation attempt conflicted with an earlier order request. Please refresh your orders.";
    case "PROFILE_COMPLIANCE_FAILED":
      return "One or more cart items violate your saved dietary or allergen restrictions.";
    case "ORDER_CONFLICT":
      return "Order placement conflicted with another update. Please check your orders and try again.";
    case "INVALID_ORDER_ID":
      return "That order ID is invalid.";
    case "ORDER_NOT_FOUND":
      return "We could not find that order.";
    case "ORDER_ALREADY_CANCELLED":
      return "This order has already been cancelled.";
    case "ORDER_CANCELLATION_NOT_ALLOWED":
      return "This order can no longer be cancelled in its current status.";
    case "INVALID_REASON":
      return "Please provide a brief cancellation reason (at least 3 characters).";
    case "NETWORK_ERROR":
      return "We could not reach the Twiggy Genie server. Please check your connection and try again.";
    case "CONFIG_MISSING":
      return "The application is missing required API configuration.";
    default:
      break;
  }

  switch (status) {
    case 401:
      return "Please sign in to continue.";
    case 403:
      return "You do not have permission to perform this action.";
    case 404:
      return "The requested resource could not be found.";
    case 409:
      return fallbackMessage || "This request conflicted with the current state. Please refresh and try again.";
    case 422:
      return fallbackMessage || "Please check your entries and try again.";
    default:
      if (status >= 500) {
        return "Something went wrong on our side. Please try again in a moment.";
      }
      return fallbackMessage || "The request could not be completed. Please try again.";
  }
}

export async function parseApiError(response: Response): Promise<ApiError> {
  const headerRequestId = response.headers.get("X-Request-ID");
  let code = `HTTP_${response.status}`;
  let message = response.statusText || "Request failed.";
  let details: Record<string, unknown> = {};
  let requestId: string | null = headerRequestId;

  const contentType = response.headers.get("content-type") || "";
  if (contentType.includes("application/json")) {
    try {
      const payload: unknown = await response.json();
      if (isErrorEnvelope(payload)) {
        code = payload.error.code;
        message = payload.error.message;
        details = payload.error.details ?? {};
        requestId = payload.error.request_id ?? headerRequestId;
      }
    } catch {
      // Keep safe default error envelope if JSON body cannot be parsed.
    }
  }

  return new ApiError({
    status: response.status,
    code,
    message,
    details,
    requestId,
    userMessage: mapErrorToUserMessage(response.status, code, message),
  });
}

export function extractValidationFieldMessages(error: ApiError): Record<string, string> {
  const rawErrors = error.details.errors;
  if (!Array.isArray(rawErrors)) return {};

  const messages: Record<string, string> = {};
  for (const entry of rawErrors) {
    if (!entry || typeof entry !== "object") continue;
    const loc = (entry as { loc?: unknown }).loc;
    const msg = (entry as { msg?: unknown }).msg;
    if (!Array.isArray(loc) || typeof msg !== "string") continue;

    const field = [...loc]
      .reverse()
      .find((part) => typeof part === "string" && part !== "body");
    if (typeof field === "string" && !messages[field]) {
      messages[field] = msg;
    }
  }
  return messages;
}

export interface CrossRestaurantConflict {
  currentRestaurantId: string | null;
  requestedRestaurantId: string | null;
}

export function getCrossRestaurantConflict(error: unknown): CrossRestaurantConflict | null {
  if (!isApiError(error) || error.code !== "CROSS_RESTAURANT_CART") {
    return null;
  }
  const current = error.details.current_restaurant_id;
  const requested = error.details.requested_restaurant_id;
  return {
    currentRestaurantId: typeof current === "string" ? current : null,
    requestedRestaurantId: typeof requested === "string" ? requested : null,
  };
}
