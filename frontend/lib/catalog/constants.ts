import type {
  AllergenDataStatus,
  MenuSortOption,
  RestaurantSortOption,
} from "@/lib/api/types";

/** Verified distinct facets from dataset/restaurants.json (120 restaurants). */
export const DATASET_CITIES = [
  "Bengaluru",
  "Chennai",
  "Delhi",
  "Hyderabad",
  "Mumbai",
  "Pune",
] as const;

export const DATASET_CUISINES = [
  "Biryani",
  "Chinese",
  "Desserts",
  "Healthy",
  "North Indian",
  "Seafood",
  "South Indian",
  "Street Food",
] as const;

export const DATASET_PRICE_BANDS = [1, 2, 3] as const;

/** Verified distinct allergen tokens from dataset/dishes.json (3,000 dishes). */
export const DATASET_ALLERGENS = [
  "dairy",
  "egg",
  "gluten",
  "peanut",
  "shellfish",
  "soy",
  "tree_nut",
] as const;

export const SPICE_LEVEL_RANGE = {
  min: 0,
  max: 5,
} as const;

export const MAX_CART_ITEM_QUANTITY = 50;

export const RESTAURANT_SORT_OPTIONS: { value: RestaurantSortOption; label: string }[] = [
  { value: "rating_desc", label: "Highest rated" },
  { value: "rating_asc", label: "Lowest rated" },
  { value: "price_band_asc", label: "Price: low to high" },
  { value: "price_band_desc", label: "Price: high to low" },
  { value: "name_asc", label: "Name: A to Z" },
];

export const MENU_SORT_OPTIONS: { value: MenuSortOption; label: string }[] = [
  { value: "rating_desc", label: "Highest rated" },
  { value: "price_asc", label: "Price: low to high" },
  { value: "price_desc", label: "Price: high to low" },
  { value: "prep_asc", label: "Fastest prep (dataset)" },
  { value: "name_asc", label: "Name: A to Z" },
];

export function formatPriceBand(priceBand: number): string {
  const clamped = Math.max(1, Math.min(4, Math.floor(priceBand)));
  return "₹".repeat(clamped);
}

/**
 * Returns honest allergen status labeling.
 * Empty allergen lists (`none_listed_unverified`) are NEVER presented as allergen-free.
 */
export function getAllergenStatusMeta(status: AllergenDataStatus): {
  label: string;
  tone: "declared" | "unverified" | "unknown";
} {
  switch (status) {
    case "declared":
      return { label: "Declared allergens", tone: "declared" };
    case "none_listed_unverified":
      return { label: "No allergens listed (unverified)", tone: "unverified" };
    case "unknown":
    default:
      return { label: "Allergen data unknown", tone: "unknown" };
  }
}

export function formatAllergenLabel(token: string): string {
  return token
    .split("_")
    .filter(Boolean)
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(" ");
}
