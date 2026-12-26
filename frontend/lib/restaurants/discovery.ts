import type { RestaurantSearchParams, RestaurantSortOption } from "@/lib/api/types";
import {
  DATASET_CITIES,
  DATASET_CUISINES,
  DATASET_PRICE_BANDS,
  RESTAURANT_SORT_OPTIONS,
} from "@/lib/catalog/constants";

export const DISCOVERY_PAGE_SIZE = 12;
export const DEFAULT_SORT: RestaurantSortOption = "rating_desc";

export interface DiscoveryState {
  name: string;
  city: string;
  cuisine: string;
  minRating: string;
  priceBand: string;
  openFilter: "all" | "open" | "closed";
  sortBy: RestaurantSortOption;
  page: number;
}

export const INITIAL_DISCOVERY_STATE: DiscoveryState = {
  name: "",
  city: "",
  cuisine: "",
  minRating: "",
  priceBand: "",
  openFilter: "all",
  sortBy: DEFAULT_SORT,
  page: 1,
};

const VALID_SORTS = new Set<string>(RESTAURANT_SORT_OPTIONS.map((o) => o.value));
const VALID_CITIES = new Set<string>(DATASET_CITIES);
const VALID_CUISINES = new Set<string>(DATASET_CUISINES);
const VALID_PRICE_BANDS = new Set<string>(DATASET_PRICE_BANDS.map(String));

export function parseDiscoverySearchParams(
  searchParams: Pick<URLSearchParams, "get">,
): DiscoveryState {
  const rawCity = searchParams.get("city")?.trim() || "";
  const city = VALID_CITIES.has(rawCity) ? rawCity : "";

  const rawCuisine = searchParams.get("cuisine")?.trim() || "";
  const cuisine = VALID_CUISINES.has(rawCuisine) ? rawCuisine : "";

  const rawName = searchParams.get("name")?.trim() || "";
  const name = rawName.slice(0, 200);

  const rawMinRating = searchParams.get("min_rating")?.trim() || "";
  const parsedRating = Number(rawMinRating);
  const minRating =
    rawMinRating && Number.isFinite(parsedRating) && parsedRating >= 0 && parsedRating <= 5
      ? String(parsedRating)
      : "";

  const rawPriceBand = searchParams.get("price_band")?.trim() || "";
  const priceBand = VALID_PRICE_BANDS.has(rawPriceBand) ? rawPriceBand : "";

  const rawIsOpen = searchParams.get("is_open")?.trim().toLowerCase() || "";
  const openFilter: DiscoveryState["openFilter"] =
    rawIsOpen === "true" ? "open" : rawIsOpen === "false" ? "closed" : "all";

  const rawSort = searchParams.get("sort_by")?.trim() || "";
  const sortBy: RestaurantSortOption = VALID_SORTS.has(rawSort)
    ? (rawSort as RestaurantSortOption)
    : DEFAULT_SORT;

  const rawPage = searchParams.get("page")?.trim() || "";
  const parsedPage = Number.parseInt(rawPage, 10);
  const page = Number.isFinite(parsedPage) && parsedPage >= 1 ? parsedPage : 1;

  return { name, city, cuisine, minRating, priceBand, openFilter, sortBy, page };
}

export function discoveryStateToApiParams(state: DiscoveryState): RestaurantSearchParams {
  const params: RestaurantSearchParams = {
    sort_by: state.sortBy,
    page: state.page,
    page_size: DISCOVERY_PAGE_SIZE,
  };
  if (state.name.trim()) params.name = state.name.trim();
  if (state.city) params.city = state.city;
  if (state.cuisine) params.cuisine = state.cuisine;
  if (state.minRating) params.min_rating = Number(state.minRating);
  if (state.priceBand) params.price_band = Number(state.priceBand);
  if (state.openFilter === "open") params.is_open = true;
  if (state.openFilter === "closed") params.is_open = false;
  return params;
}

export function discoveryStateToQueryString(state: DiscoveryState): string {
  const params = new URLSearchParams();
  if (state.name.trim()) params.set("name", state.name.trim());
  if (state.city) params.set("city", state.city);
  if (state.cuisine) params.set("cuisine", state.cuisine);
  if (state.minRating) params.set("min_rating", state.minRating);
  if (state.priceBand) params.set("price_band", state.priceBand);
  if (state.openFilter === "open") params.set("is_open", "true");
  if (state.openFilter === "closed") params.set("is_open", "false");
  if (state.sortBy !== DEFAULT_SORT) params.set("sort_by", state.sortBy);
  if (state.page > 1) params.set("page", String(state.page));
  const qs = params.toString();
  return qs ? `?${qs}` : "";
}

/**
 * Applies a partial filter/sort update and always resets pagination to page 1.
 */
export function updateDiscoveryFilter(
  current: DiscoveryState,
  patch: Partial<Omit<DiscoveryState, "page">>,
): DiscoveryState {
  return {
    ...current,
    ...patch,
    page: 1,
  };
}

export function countActiveFilters(state: DiscoveryState): number {
  let count = 0;
  if (state.name.trim()) count += 1;
  if (state.city) count += 1;
  if (state.cuisine) count += 1;
  if (state.minRating) count += 1;
  if (state.priceBand) count += 1;
  if (state.openFilter !== "all") count += 1;
  return count;
}
