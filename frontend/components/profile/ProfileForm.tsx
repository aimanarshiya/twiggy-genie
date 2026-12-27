"use client";

import { useCallback, useEffect, useMemo, useState, type FormEvent, type KeyboardEvent } from "react";
import { useRouter } from "next/navigation";
import { useAuth } from "@/components/auth/AuthProvider";
import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { Input } from "@/components/ui/Input";
import { Spinner } from "@/components/ui/Spinner";
import { getMe, updateMe } from "@/lib/api/auth";
import { extractValidationFieldMessages, isApiError } from "@/lib/api/errors";
import type { AuthenticatedUser, DietPreference } from "@/lib/api/types";
import {
  MAX_ALLERGEN_LENGTH,
  MAX_ALLERGENS,
  MAX_BUDGET_INR,
  MAX_CITY_LENGTH,
  buildProfilePatch,
  normalizeAllergenToken,
  profileToDraft,
  validateProfileDraft,
  type ProfileFormDraft,
} from "@/lib/profile/diff";

interface DietOptionMeta {
  value: DietPreference;
  label: string;
  description: string;
  badgeTone: "green" | "amber" | "neutral";
}

const DIET_CHOICES: DietOptionMeta[] = [
  {
    value: "veg",
    label: "Vegetarian",
    description: "Plant-based and dairy dishes only.",
    badgeTone: "green",
  },
  {
    value: "jain",
    label: "Jain",
    description: "Strictly jain-friendly vegetarian items.",
    badgeTone: "green",
  },
  {
    value: "egg",
    label: "Eggetarian",
    description: "Vegetarian dishes plus egg items.",
    badgeTone: "amber",
  },
  {
    value: "nonveg",
    label: "Non-vegetarian",
    description: "No dietary exclusion applied.",
    badgeTone: "neutral",
  },
];

const COMMON_ALLERGENS = ["peanut", "tree_nut", "dairy", "gluten", "soy", "egg", "shellfish", "sesame"];

function formatAllergenLabel(token: string): string {
  return token
    .split("_")
    .filter(Boolean)
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(" ");
}

export function ProfileForm() {
  const { status: authStatus, user, getAccessToken, refreshSession, signOut } = useAuth();
  const activeUserId = authStatus === "authenticated" ? (user?.id ?? null) : null;
  const router = useRouter();

  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [loadError, setLoadError] = useState<{
    message: string;
    requestId: string | null;
    requiresReauth: boolean;
  } | null>(null);
  const [saveError, setSaveError] = useState<{
    message: string;
    requestId: string | null;
    requiresReauth: boolean;
  } | null>(null);
  const [saveSuccess, setSaveSuccess] = useState<string | null>(null);

  const [account, setAccount] = useState<AuthenticatedUser | null>(null);
  const [draft, setDraft] = useState<ProfileFormDraft>({
    diet: null,
    allergens: [],
    city: "",
    budget: "",
  });
  const [allergenInput, setAllergenInput] = useState("");
  const [allergenInputError, setAllergenInputError] = useState<string | null>(null);
  const [fieldErrors, setFieldErrors] = useState<Partial<Record<keyof ProfileFormDraft, string>>>({});

  const fetchProfile = useCallback(
    async (signal?: AbortSignal) => {
      try {
        const result = await getMe(getAccessToken, signal);
        if (signal?.aborted) return;
        setAccount(result);
        setDraft(profileToDraft(result.profile));
        setFieldErrors({});
        setLoadError(null);
      } catch (err) {
        if (err instanceof DOMException && err.name === "AbortError") return;
        if (isApiError(err)) {
          setLoadError({
            message: err.userMessage,
            requestId: err.requestId,
            requiresReauth: err.status === 401,
          });
        } else {
          setLoadError({
            message: "Unable to load your preferences right now. Please try again.",
            requestId: null,
            requiresReauth: false,
          });
        }
      } finally {
        if (!signal?.aborted) {
          setLoading(false);
        }
      }
    },
    [getAccessToken],
  );

  const loadProfile = useCallback(async () => {
    setLoading(true);
    setLoadError(null);
    setSaveError(null);
    setSaveSuccess(null);
    await fetchProfile();
  }, [fetchProfile]);

  useEffect(() => {
    if (!activeUserId) {
      return;
    }

    const controller = new AbortController();
    let active = true;

    async function loadWithRetry() {
      // Allow a single automatic retry for transient first-login races (cold start / session sync).
      for (let attempt = 0; attempt < 2; attempt += 1) {
        try {
          const result = await getMe(getAccessToken, controller.signal);
          if (!active || controller.signal.aborted) return;
          setAccount(result);
          setDraft(profileToDraft(result.profile));
          setFieldErrors({});
          setLoadError(null);
          setLoading(false);
          return;
        } catch (err: unknown) {
          if (!active || controller.signal.aborted) return;
          if (err instanceof DOMException && err.name === "AbortError") return;

          const transient =
            isApiError(err)
            && (err.code === "NETWORK_ERROR"
              || err.code === "TOKEN_MISSING"
              || err.status >= 500);

          if (attempt === 0 && transient) {
            if (isApiError(err) && err.code === "TOKEN_MISSING") {
              await refreshSession();
            }
            await new Promise((resolve) => window.setTimeout(resolve, 650));
            if (!active || controller.signal.aborted) return;
            continue;
          }

          if (isApiError(err)) {
            setLoadError({
              message: err.userMessage,
              requestId: err.requestId,
              requiresReauth: err.status === 401,
            });
          } else {
            setLoadError({
              message: "Unable to load your preferences right now. Please try again.",
              requestId: null,
              requiresReauth: false,
            });
          }
          setLoading(false);
          return;
        }
      }
    }

    void Promise.resolve().then(() => {
      if (!active || controller.signal.aborted) return;
      setLoading(true);
      setLoadError(null);
      void loadWithRetry();
    });

    return () => {
      active = false;
      controller.abort();
    };
  }, [activeUserId, getAccessToken, refreshSession]);

  const pendingPatch = useMemo(() => {
    if (!account) return {};
    return buildProfilePatch(account.profile, draft);
  }, [account, draft]);

  const hasChanges = Object.keys(pendingPatch).length > 0;

  function addAllergen(rawValue: string) {
    setAllergenInputError(null);
    setSaveSuccess(null);
    const token = normalizeAllergenToken(rawValue);
    if (!token) return;
    if (token.length > MAX_ALLERGEN_LENGTH) {
      setAllergenInputError(`Each allergen must be ${MAX_ALLERGEN_LENGTH} characters or fewer.`);
      return;
    }
    if (draft.allergens.includes(token)) {
      setAllergenInput("");
      return;
    }
    if (draft.allergens.length >= MAX_ALLERGENS) {
      setAllergenInputError(`You can add up to ${MAX_ALLERGENS} allergens.`);
      return;
    }
    setDraft((prev) => ({ ...prev, allergens: [...prev.allergens, token] }));
    setAllergenInput("");
    setFieldErrors((prev) => ({ ...prev, allergens: undefined }));
  }

  function removeAllergen(token: string) {
    setSaveSuccess(null);
    setAllergenInputError(null);
    setDraft((prev) => ({
      ...prev,
      allergens: prev.allergens.filter((item) => item !== token),
    }));
    setFieldErrors((prev) => ({ ...prev, allergens: undefined }));
  }

  function handleAllergenKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === "Enter" || event.key === ",") {
      event.preventDefault();
      addAllergen(allergenInput);
    }
  }

  function handleReset() {
    if (!account) return;
    setDraft(profileToDraft(account.profile));
    setAllergenInput("");
    setAllergenInputError(null);
    setFieldErrors({});
    setSaveError(null);
    setSaveSuccess(null);
  }

  async function handleReauth() {
    await signOut();
    router.replace("/login?reason=expired&next=%2Fprofile");
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!account) return;

    setSaveError(null);
    setSaveSuccess(null);

    const validation = validateProfileDraft(draft);
    if (!validation.valid) {
      setFieldErrors(validation.fieldErrors);
      return;
    }
    setFieldErrors({});

    const patch = buildProfilePatch(account.profile, draft);
    if (Object.keys(patch).length === 0) {
      setSaveSuccess("No changes to save.");
      return;
    }

    setSaving(true);
    try {
      const updated = await updateMe(getAccessToken, patch);
      setAccount(updated);
      setDraft(profileToDraft(updated.profile));
      setSaveSuccess("Your preferences have been saved.");
    } catch (err) {
      if (isApiError(err)) {
        const backendFieldErrors = extractValidationFieldMessages(err);
        if (Object.keys(backendFieldErrors).length > 0) {
          setFieldErrors({
            diet: backendFieldErrors.diet,
            allergens: backendFieldErrors.allergens,
            city: backendFieldErrors.city,
            budget: backendFieldErrors.budget ?? backendFieldErrors.budget_inr,
          });
        }
        setSaveError({
          message: err.userMessage,
          requestId: err.requestId,
          requiresReauth: err.status === 401,
        });
      } else {
        setSaveError({
          message: "Unable to save your preferences right now. Please try again.",
          requestId: null,
          requiresReauth: false,
        });
      }
    } finally {
      setSaving(false);
    }
  }

  if (loading) {
    return (
      <Card className="p-8 sm:p-10 flex items-center justify-center min-h-[260px]">
        <Spinner size="md" className="text-accent" label="Loading your preferences…" />
      </Card>
    );
  }

  if (loadError) {
    return (
      <Card className="p-6 sm:p-8 space-y-5">
        <Alert
          variant="error"
          title="Could not load preferences"
          requestId={loadError.requestId}
        >
          {loadError.message}
        </Alert>
        <div className="flex flex-wrap gap-3">
          {loadError.requiresReauth ? (
            <Button onClick={handleReauth}>Sign in again</Button>
          ) : (
            <Button onClick={() => void loadProfile()}>Try again</Button>
          )}
        </div>
      </Card>
    );
  }

  return (
    <form onSubmit={handleSubmit} noValidate className="space-y-6">
      {/* Account summary strip */}
      <Card className="p-5 sm:p-6 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div className="space-y-0.5 min-w-0">
          <p className="text-xs font-medium uppercase tracking-[0.08em] text-charcoal-subtle">
            Signed-in account
          </p>
          <p className="font-display text-base font-semibold text-charcoal truncate">
            {user?.email || "Authenticated customer"}
          </p>
        </div>
        {account?.profile.diet && (
          <span
            className={[
              "inline-flex self-start sm:self-center items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-medium",
              account.profile.diet === "veg" || account.profile.diet === "jain"
                ? "bg-diet-green-soft border-diet-green-border text-diet-green"
                : "bg-ivory-deep border-border text-charcoal-muted",
            ].join(" ")}
          >
            <span
              className={[
                "h-1.5 w-1.5 rounded-full",
                account.profile.diet === "veg" || account.profile.diet === "jain"
                  ? "bg-diet-green"
                  : "bg-charcoal-subtle",
              ].join(" ")}
              aria-hidden="true"
            />
            {DIET_CHOICES.find((choice) => choice.value === account.profile.diet)?.label ??
              account.profile.diet}
          </span>
        )}
      </Card>

      {saveSuccess && <Alert variant="success">{saveSuccess}</Alert>}

      {saveError && (
        <Alert
          variant="error"
          title="Could not save preferences"
          requestId={saveError.requestId}
        >
          <p>{saveError.message}</p>
          {saveError.requiresReauth && (
            <button
              type="button"
              onClick={handleReauth}
              className="mt-2 font-semibold underline underline-offset-2 cursor-pointer"
            >
              Sign in again
            </button>
          )}
        </Alert>
      )}

      {/* Dietary preference */}
      <Card className="p-6 sm:p-8 space-y-5">
        <div className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-2">
          <div className="space-y-1">
            <h2 className="font-display text-lg font-semibold tracking-[-0.015em] text-charcoal">
              Dietary preference
            </h2>
            <p className="text-sm text-charcoal-muted leading-relaxed">
              Used strictly as an upper boundary when filtering menus and validating items.
            </p>
          </div>
          {draft.diet !== null && (
            <button
              type="button"
              onClick={() => {
                setSaveSuccess(null);
                setDraft((prev) => ({ ...prev, diet: null }));
              }}
              className="self-start text-xs font-medium text-charcoal-subtle hover:text-charcoal underline underline-offset-2 cursor-pointer"
            >
              Clear selection
            </button>
          )}
        </div>

        <fieldset className="space-y-2">
          <legend className="sr-only">Choose dietary preference</legend>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            {DIET_CHOICES.map((option) => {
              const selected = draft.diet === option.value;
              const isGreen = option.badgeTone === "green";
              return (
                <label
                  key={option.value}
                  className={[
                    "relative flex items-start gap-3 rounded-xl border p-4 cursor-pointer transition-all duration-150",
                    selected
                      ? isGreen
                        ? "border-diet-green bg-diet-green-soft/65 shadow-[0_0_0_1px_var(--diet-green)]"
                        : "border-accent bg-accent-soft/55 shadow-[0_0_0_1px_var(--accent)]"
                      : "border-border bg-surface hover:border-border-strong hover:bg-surface-subtle",
                  ].join(" ")}
                >
                  <input
                    type="radio"
                    name="diet"
                    value={option.value}
                    checked={selected}
                    onChange={() => {
                      setSaveSuccess(null);
                      setDraft((prev) => ({ ...prev, diet: option.value }));
                      setFieldErrors((prev) => ({ ...prev, diet: undefined }));
                    }}
                    className="sr-only"
                  />
                  <span
                    aria-hidden="true"
                    className={[
                      "mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded-sm border",
                      isGreen
                        ? "border-diet-green"
                        : option.badgeTone === "amber"
                          ? "border-warn"
                          : "border-charcoal-subtle",
                    ].join(" ")}
                  >
                    <span
                      className={[
                        "h-2 w-2 rounded-full",
                        isGreen
                          ? "bg-diet-green"
                          : option.badgeTone === "amber"
                            ? "bg-warn"
                            : "bg-charcoal-subtle",
                      ].join(" ")}
                    />
                  </span>
                  <span className="space-y-0.5 min-w-0">
                    <span className="block text-sm font-semibold text-charcoal">
                      {option.label}
                    </span>
                    <span className="block text-xs text-charcoal-muted leading-relaxed">
                      {option.description}
                    </span>
                  </span>
                </label>
              );
            })}
          </div>
          {fieldErrors.diet && (
            <p role="alert" className="text-xs font-medium text-danger">
              {fieldErrors.diet}
            </p>
          )}
        </fieldset>
      </Card>

      {/* Allergens */}
      <Card className="p-6 sm:p-8 space-y-5">
        <div className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-2">
          <div className="space-y-1">
            <h2 className="font-display text-lg font-semibold tracking-[-0.015em] text-charcoal">
              Allergens to avoid
            </h2>
            <p className="text-sm text-charcoal-muted leading-relaxed">
              Dishes containing listed allergens or unknown allergen records are blocked when
              checking out.
            </p>
          </div>
          {draft.allergens.length > 0 && (
            <button
              type="button"
              onClick={() => {
                setSaveSuccess(null);
                setAllergenInputError(null);
                setDraft((prev) => ({ ...prev, allergens: [] }));
              }}
              className="self-start text-xs font-medium text-charcoal-subtle hover:text-charcoal underline underline-offset-2 cursor-pointer"
            >
              Clear all
            </button>
          )}
        </div>

        <div className="flex flex-col sm:flex-row gap-2.5">
          <div className="flex-1">
            <Input
              label="Add an allergen"
              hideLabel
              placeholder="e.g. peanut, dairy, gluten"
              value={allergenInput}
              onChange={(event) => {
                setAllergenInput(event.target.value);
                if (allergenInputError) setAllergenInputError(null);
              }}
              onKeyDown={handleAllergenKeyDown}
              error={allergenInputError ?? fieldErrors.allergens}
              maxLength={MAX_ALLERGEN_LENGTH}
            />
          </div>
          <Button
            type="button"
            variant="secondary"
            className="shrink-0"
            onClick={() => addAllergen(allergenInput)}
          >
            Add allergen
          </Button>
        </div>

        {draft.allergens.length > 0 ? (
          <div className="flex flex-wrap gap-2" aria-label="Selected allergens">
            {draft.allergens.map((token) => (
              <span
                key={token}
                className="inline-flex items-center gap-1.5 rounded-full border border-accent-border bg-accent-soft px-3 py-1.5 text-xs font-medium text-accent-hover"
              >
                {formatAllergenLabel(token)}
                <button
                  type="button"
                  onClick={() => removeAllergen(token)}
                  aria-label={`Remove ${formatAllergenLabel(token)}`}
                  className="inline-flex h-4 w-4 items-center justify-center rounded-full hover:bg-accent/15 cursor-pointer"
                >
                  ×
                </button>
              </span>
            ))}
          </div>
        ) : (
          <p className="text-xs text-charcoal-subtle">No allergen exclusions saved.</p>
        )}

        <div className="space-y-2 pt-1">
          <p className="text-xs font-medium text-charcoal-subtle">Common allergens</p>
          <div className="flex flex-wrap gap-1.5">
            {COMMON_ALLERGENS.filter((item) => !draft.allergens.includes(item)).map((item) => (
              <button
                key={item}
                type="button"
                onClick={() => addAllergen(item)}
                className="rounded-full border border-border bg-surface-subtle px-3 py-1 text-xs text-charcoal-muted transition-colors hover:border-border-strong hover:text-charcoal cursor-pointer"
              >
                + {formatAllergenLabel(item)}
              </button>
            ))}
          </div>
        </div>

        <Alert variant="info">
          Note: Empty allergen lists in the restaurant dataset are marked{" "}
          <span className="font-medium text-charcoal">unverified</span> rather than guaranteed
          allergen-free.
        </Alert>
      </Card>

      {/* City & Budget */}
      <Card className="p-6 sm:p-8 space-y-5">
        <div className="space-y-1">
          <h2 className="font-display text-lg font-semibold tracking-[-0.015em] text-charcoal">
            Location &amp; budget
          </h2>
          <p className="text-sm text-charcoal-muted leading-relaxed">
            Optional defaults for restaurant discovery and budget warnings. Leave blank to clear.
          </p>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-5">
          <Input
            label="Preferred city"
            name="city"
            placeholder="e.g. Bengaluru, Mumbai, Pune"
            value={draft.city}
            maxLength={MAX_CITY_LENGTH}
            onChange={(event) => {
              setSaveSuccess(null);
              setDraft((prev) => ({ ...prev, city: event.target.value }));
              setFieldErrors((prev) => ({ ...prev, city: undefined }));
            }}
            error={fieldErrors.city}
            hint="Leave blank to clear your saved city."
          />

          <Input
            label="Order budget ceiling (INR)"
            name="budget"
            type="text"
            inputMode="numeric"
            placeholder="e.g. 600"
            value={draft.budget}
            onChange={(event) => {
              setSaveSuccess(null);
              setDraft((prev) => ({ ...prev, budget: event.target.value }));
              setFieldErrors((prev) => ({ ...prev, budget: undefined }));
            }}
            error={fieldErrors.budget}
            hint={`Whole rupees between ₹1 and ₹${MAX_BUDGET_INR.toLocaleString("en-IN")}. Leave blank to clear.`}
          />
        </div>
      </Card>

      {/* Save bar */}
      <div className="flex flex-col-reverse sm:flex-row sm:items-center sm:justify-between gap-3 pt-1 pb-6">
        <p className="text-xs text-charcoal-subtle">
          {hasChanges
            ? "You have unsaved preference changes."
            : "All preferences are up to date."}
        </p>
        <div className="flex items-center gap-2.5">
          <Button
            type="button"
            variant="secondary"
            disabled={!hasChanges || saving}
            onClick={handleReset}
          >
            Discard
          </Button>
          <Button
            type="submit"
            loading={saving}
            disabled={!hasChanges}
          >
            Save preferences
          </Button>
        </div>
      </div>
    </form>
  );
}
