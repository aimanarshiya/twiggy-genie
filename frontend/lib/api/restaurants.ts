import { apiRequest, type AccessTokenProvider } from "./client";
import type {
  MenuQueryParams,
  MenuResponse,
  RestaurantOut,
  RestaurantSearchParams,
  RestaurantSearchResponse,
} from "./types";

function appendIfDefined(
  params: URLSearchParams,
  key: string,
  value: string | number | boolean | undefined,
): void {
  if (value === undefined) return;
  if (typeof value === "string") {
    const trimmed = value.trim();
    if (!trimmed) return;
    params.set(key, trimmed);
    return;
  }
  params.set(key, String(value));
}

export function buildRestaurantSearchQuery(input: RestaurantSearchParams = {}): string {
  const params = new URLSearchParams();
  appendIfDefined(params, "city", input.city);
  appendIfDefined(params, "cuisine", input.cuisine);
  appendIfDefined(params, "name", input.name);
  appendIfDefined(params, "min_rating", input.min_rating);
  appendIfDefined(params, "max_rating", input.max_rating);
  appendIfDefined(params, "price_band", input.price_band);
  appendIfDefined(params, "max_price_band", input.max_price_band);
  appendIfDefined(params, "is_open", input.is_open);
  appendIfDefined(params, "sort_by", input.sort_by);
  appendIfDefined(params, "page", input.page);
  appendIfDefined(params, "page_size", input.page_size);
  const qs = params.toString();
  return qs ? `?${qs}` : "";
}

export function buildMenuQuery(input: MenuQueryParams = {}): string {
  const params = new URLSearchParams();
  appendIfDefined(params, "veg_type", input.veg_type);
  if (input.vegetarian_only) {
    params.set("vegetarian_only", "true");
  }
  appendIfDefined(params, "jain_friendly", input.jain_friendly);
  appendIfDefined(params, "min_spice_level", input.min_spice_level);
  appendIfDefined(params, "max_spice_level", input.max_spice_level);
  appendIfDefined(params, "max_price", input.max_price);
  if (input.exclude_allergens && input.exclude_allergens.length > 0) {
    const cleaned = input.exclude_allergens
      .map((item) => item.trim().toLowerCase().replaceAll("-", "_").replaceAll(" ", "_"))
      .filter(Boolean);
    for (const allergen of Array.from(new Set(cleaned))) {
      params.append("exclude_allergens", allergen);
    }
  }
  appendIfDefined(params, "strict_allergen_verification", input.strict_allergen_verification);
  appendIfDefined(params, "sort_by", input.sort_by);
  appendIfDefined(params, "page", input.page);
  appendIfDefined(params, "page_size", input.page_size);
  const qs = params.toString();
  return qs ? `?${qs}` : "";
}

/** Public restaurant discovery search (never sends private bearer tokens). */
export function searchRestaurants(
  params: RestaurantSearchParams = {},
  signal?: AbortSignal,
): Promise<RestaurantSearchResponse> {
  return apiRequest<RestaurantSearchResponse>({
    method: "GET",
    path: `/api/restaurants${buildRestaurantSearchQuery(params)}`,
    auth: "none",
    signal,
  });
}

/** Public restaurant details lookup. */
export function getRestaurantById(
  restaurantId: string,
  signal?: AbortSignal,
): Promise<RestaurantOut> {
  const safeId = encodeURIComponent(restaurantId.trim());
  return apiRequest<RestaurantOut>({
    method: "GET",
    path: `/api/restaurants/${safeId}`,
    auth: "none",
    signal,
  });
}

/**
 * Menu retrieval using optional bearer authentication:
 * attaches the customer token whenever signed in so backend dietary & allergen
 * restrictions are enforced authoritatively.
 */
export function getRestaurantMenu(
  restaurantId: string,
  params: MenuQueryParams = {},
  options?: {
    getAccessToken?: AccessTokenProvider;
    signal?: AbortSignal;
  },
): Promise<MenuResponse> {
  const safeId = encodeURIComponent(restaurantId.trim());
  return apiRequest<MenuResponse>({
    method: "GET",
    path: `/api/restaurants/${safeId}/menu${buildMenuQuery(params)}`,
    auth: "optional",
    getAccessToken: options?.getAccessToken,
    signal: options?.signal,
  });
}
