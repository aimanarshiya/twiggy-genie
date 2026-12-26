import type { MenuQueryParams, MenuSortOption, VegType } from "@/lib/api/types";
import { DATASET_ALLERGENS, MENU_SORT_OPTIONS, SPICE_LEVEL_RANGE } from "@/lib/catalog/constants";

export const MENU_PAGE_SIZE = 25;
export const DEFAULT_MENU_SORT: MenuSortOption = "rating_desc";

export interface MenuFilterState {
  vegType: "" | VegType;
  jainFriendly: boolean;
  minSpice: string;
  maxSpice: string;
  maxPrice: string;
  excludeAllergens: string[];
  strictAllergenVerification: boolean;
  sortBy: MenuSortOption;
  groupByVegType: boolean;
  page: number;
}

export const INITIAL_MENU_FILTER_STATE: MenuFilterState = {
  vegType: "",
  jainFriendly: false,
  minSpice: "",
  maxSpice: "",
  maxPrice: "",
  excludeAllergens: [],
  strictAllergenVerification: false,
  sortBy: DEFAULT_MENU_SORT,
  groupByVegType: false,
  page: 1,
};

const VALID_VEG_TYPES = new Set<string>(["veg", "egg", "nonveg"]);
const VALID_MENU_SORTS = new Set<string>(MENU_SORT_OPTIONS.map((opt) => opt.value));
const VALID_ALLERGENS = new Set<string>(DATASET_ALLERGENS);

function parseSpiceParam(raw: string | null): string {
  if (!raw) return "";
  const trimmed = raw.trim();
  if (!/^\d+$/.test(trimmed)) return "";
  const num = Number.parseInt(trimmed, 10);
  if (num < SPICE_LEVEL_RANGE.min || num > SPICE_LEVEL_RANGE.max) return "";
  return String(num);
}

export function parseMenuSearchParams(
  searchParams: Pick<URLSearchParams, "get" | "getAll">,
): MenuFilterState {
  const rawVeg = searchParams.get("veg_type")?.trim() || "";
  const vegType: MenuFilterState["vegType"] = VALID_VEG_TYPES.has(rawVeg)
    ? (rawVeg as VegType)
    : searchParams.get("vegetarian_only") === "true"
      ? "veg"
      : "";

  const jainFriendly = searchParams.get("jain_friendly") === "true";
  const minSpice = parseSpiceParam(searchParams.get("min_spice_level"));
  let maxSpice = parseSpiceParam(searchParams.get("max_spice_level"));
  if (minSpice && maxSpice && Number(minSpice) > Number(maxSpice)) {
    maxSpice = minSpice;
  }

  const rawMaxPrice = searchParams.get("max_price")?.trim() || "";
  let maxPrice = "";
  if (/^\d+$/.test(rawMaxPrice)) {
    const parsed = Number.parseInt(rawMaxPrice, 10);
    if (Number.isSafeInteger(parsed) && parsed > 0 && parsed <= 100_000) {
      maxPrice = String(parsed);
    }
  }

  const rawAllergens = searchParams.getAll("exclude_allergens");
  const excludeAllergens: string[] = [];
  const seen = new Set<string>();
  for (const entry of rawAllergens) {
    for (const part of entry.split(",")) {
      const token = part.trim().toLowerCase().replaceAll("-", "_").replaceAll(" ", "_");
      if (token && VALID_ALLERGENS.has(token) && !seen.has(token)) {
        seen.add(token);
        excludeAllergens.push(token);
      }
    }
  }

  const strictAllergenVerification = searchParams.get("strict_allergen_verification") === "true";

  const rawSort = searchParams.get("sort_by")?.trim() || "";
  const sortBy: MenuSortOption = VALID_MENU_SORTS.has(rawSort)
    ? (rawSort as MenuSortOption)
    : DEFAULT_MENU_SORT;

  const groupByVegType = searchParams.get("group") === "veg_type";

  const rawPage = searchParams.get("page")?.trim() || "";
  const parsedPage = Number.parseInt(rawPage, 10);
  const page = Number.isFinite(parsedPage) && parsedPage >= 1 ? parsedPage : 1;

  return {
    vegType,
    jainFriendly,
    minSpice,
    maxSpice,
    maxPrice,
    excludeAllergens,
    strictAllergenVerification,
    sortBy,
    groupByVegType,
    page,
  };
}

export function menuStateToApiParams(state: MenuFilterState): MenuQueryParams {
  const params: MenuQueryParams = {
    sort_by: state.sortBy,
    page: state.page,
    page_size: MENU_PAGE_SIZE,
  };
  if (state.vegType) {
    params.veg_type = state.vegType;
  }
  if (state.jainFriendly) {
    params.jain_friendly = true;
  }
  if (state.minSpice !== "") {
    params.min_spice_level = Number(state.minSpice);
  }
  if (state.maxSpice !== "") {
    params.max_spice_level = Number(state.maxSpice);
  }
  if (state.maxPrice !== "") {
    const parsed = Number.parseInt(state.maxPrice, 10);
    if (Number.isSafeInteger(parsed) && parsed > 0) {
      params.max_price = parsed;
    }
  }
  if (state.excludeAllergens.length > 0) {
    params.exclude_allergens = [...state.excludeAllergens];
  }
  if (state.strictAllergenVerification) {
    params.strict_allergen_verification = true;
  }
  return params;
}

export function menuStateToQueryString(state: MenuFilterState): string {
  const params = new URLSearchParams();
  if (state.vegType) params.set("veg_type", state.vegType);
  if (state.jainFriendly) params.set("jain_friendly", "true");
  if (state.minSpice !== "") params.set("min_spice_level", state.minSpice);
  if (state.maxSpice !== "") params.set("max_spice_level", state.maxSpice);
  if (state.maxPrice !== "") params.set("max_price", state.maxPrice);
  for (const allergen of state.excludeAllergens) {
    params.append("exclude_allergens", allergen);
  }
  if (state.strictAllergenVerification) params.set("strict_allergen_verification", "true");
  if (state.sortBy !== DEFAULT_MENU_SORT) params.set("sort_by", state.sortBy);
  if (state.groupByVegType) params.set("group", "veg_type");
  if (state.page > 1) params.set("page", String(state.page));
  const qs = params.toString();
  return qs ? `?${qs}` : "";
}

/**
 * Updates any menu filter/sort value and always resets pagination to page 1.
 */
export function updateMenuFilter(
  current: MenuFilterState,
  patch: Partial<Omit<MenuFilterState, "page">>,
): MenuFilterState {
  return {
    ...current,
    ...patch,
    page: 1,
  };
}

export function countActiveMenuFilters(state: MenuFilterState): number {
  let count = 0;
  if (state.vegType) count += 1;
  if (state.jainFriendly) count += 1;
  if (state.minSpice !== "") count += 1;
  if (state.maxSpice !== "") count += 1;
  if (state.maxPrice !== "") count += 1;
  if (state.excludeAllergens.length > 0) count += state.excludeAllergens.length;
  if (state.strictAllergenVerification) count += 1;
  return count;
}
