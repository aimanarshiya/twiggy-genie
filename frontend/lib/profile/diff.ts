import type { DietPreference, ProfileUpdateRequest, UserProfile } from "@/lib/api/types";

export const MAX_ALLERGENS = 20;
export const MAX_ALLERGEN_LENGTH = 50;
export const MAX_CITY_LENGTH = 100;
export const MAX_BUDGET_INR = 100_000;

export function normalizeAllergenToken(raw: string): string {
  return raw.trim().toLowerCase().replaceAll("-", "_").replaceAll(" ", "_");
}

export function normalizeAllergenList(values: string[]): string[] {
  const result: string[] = [];
  const seen = new Set<string>();
  for (const raw of values) {
    const token = normalizeAllergenToken(raw);
    if (!token || seen.has(token)) continue;
    seen.add(token);
    result.push(token);
  }
  return result;
}

export interface ProfileFormDraft {
  diet: DietPreference | null;
  allergens: string[];
  city: string;
  budget: string;
}

export function profileToDraft(profile: UserProfile): ProfileFormDraft {
  return {
    diet: profile.diet ?? null,
    allergens: normalizeAllergenList(profile.allergens ?? []),
    city: profile.city ?? "",
    budget: profile.budget !== null && profile.budget !== undefined ? String(profile.budget) : "",
  };
}

export function validateProfileDraft(draft: ProfileFormDraft): {
  valid: boolean;
  fieldErrors: Partial<Record<keyof ProfileFormDraft, string>>;
  parsedCity: string | null;
  parsedBudget: number | null;
  normalizedAllergens: string[];
} {
  const fieldErrors: Partial<Record<keyof ProfileFormDraft, string>> = {};

  const trimmedCity = draft.city.trim();
  const parsedCity = trimmedCity.length > 0 ? trimmedCity : null;
  if (parsedCity && parsedCity.length > MAX_CITY_LENGTH) {
    fieldErrors.city = `City must be ${MAX_CITY_LENGTH} characters or fewer.`;
  }

  const trimmedBudget = draft.budget.trim();
  let parsedBudget: number | null = null;
  if (trimmedBudget.length > 0) {
    if (!/^\d+$/.test(trimmedBudget)) {
      fieldErrors.budget = "Budget must be a whole number in INR.";
    } else {
      const numeric = Number(trimmedBudget);
      if (!Number.isSafeInteger(numeric) || numeric < 1 || numeric > MAX_BUDGET_INR) {
        fieldErrors.budget = `Budget must be between ₹1 and ₹${MAX_BUDGET_INR.toLocaleString("en-IN")}.`;
      } else {
        parsedBudget = numeric;
      }
    }
  }

  const normalizedAllergens = normalizeAllergenList(draft.allergens);
  if (normalizedAllergens.length > MAX_ALLERGENS) {
    fieldErrors.allergens = `You can list up to ${MAX_ALLERGENS} allergens.`;
  } else if (normalizedAllergens.some((item) => item.length > MAX_ALLERGEN_LENGTH)) {
    fieldErrors.allergens = `Each allergen name must be ${MAX_ALLERGEN_LENGTH} characters or fewer.`;
  }

  return {
    valid: Object.keys(fieldErrors).length === 0,
    fieldErrors,
    parsedCity,
    parsedBudget,
    normalizedAllergens,
  };
}

function areArraysEqual(a: string[], b: string[]): boolean {
  if (a.length !== b.length) return false;
  return a.every((value, idx) => value === b[idx]);
}

/**
 * Builds a minimal PATCH /api/auth/me payload:
 * - Omits unchanged fields.
 * - Uses `null` only to clear diet, city, or budget.
 * - Uses `[]` (never `null`) to clear allergens.
 * - Never includes customer identifiers.
 */
export function buildProfilePatch(
  initial: UserProfile,
  draft: ProfileFormDraft,
): ProfileUpdateRequest {
  const { parsedCity, parsedBudget, normalizedAllergens } = validateProfileDraft(draft);
  const patch: ProfileUpdateRequest = {};

  const initialDiet = initial.diet ?? null;
  if (draft.diet !== initialDiet) {
    patch.diet = draft.diet;
  }

  const initialAllergens = normalizeAllergenList(initial.allergens ?? []);
  if (!areArraysEqual(normalizedAllergens, initialAllergens)) {
    patch.allergens = normalizedAllergens;
  }

  const initialCity = initial.city?.trim() || null;
  if (parsedCity !== initialCity) {
    patch.city = parsedCity;
  }

  const initialBudget = initial.budget ?? null;
  if (parsedBudget !== initialBudget) {
    patch.budget = parsedBudget;
  }

  return patch;
}
