"use client";

import type { MenuSortOption, VegType } from "@/lib/api/types";
import {
  DATASET_ALLERGENS,
  MENU_SORT_OPTIONS,
  formatAllergenLabel,
} from "@/lib/catalog/constants";
import {
  countActiveMenuFilters,
  type MenuFilterState,
} from "@/lib/restaurants/menu";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";

const SELECT_CLASSES =
  "block h-10 sm:h-9 w-full min-w-0 rounded-xl border border-border-strong bg-surface px-2.5 text-sm sm:text-[13px] text-charcoal transition-colors hover:border-charcoal-subtle focus:border-accent";

const SPICE_VALUES = ["0", "1", "2", "3", "4", "5"] as const;

export function MenuFilters({
  state,
  maxPriceInput,
  onMaxPriceChange,
  onFilterChange,
  onToggleGroup,
  onReset,
}: {
  state: MenuFilterState;
  maxPriceInput: string;
  onMaxPriceChange: (value: string) => void;
  onFilterChange: (patch: Partial<Omit<MenuFilterState, "page">>) => void;
  onToggleGroup: (grouped: boolean) => void;
  onReset: () => void;
}) {
  const activeCount = countActiveMenuFilters(state);

  function toggleAllergen(token: string) {
    const exists = state.excludeAllergens.includes(token);
    const next = exists
      ? state.excludeAllergens.filter((item) => item !== token)
      : [...state.excludeAllergens, token];
    onFilterChange({ excludeAllergens: next });
  }

  return (
    <Card className="min-w-0 p-4 sm:p-5 space-y-4">
      {/* Row 1: Dietary quick filters + Jain + Sort */}
      <div className="flex flex-col sm:flex-row sm:flex-wrap lg:flex-nowrap lg:items-center lg:justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2 min-w-0">
          <div
            role="group"
            aria-label="Filter menu by dietary type"
            className="flex flex-wrap items-center gap-1 rounded-xl border border-border bg-surface-subtle p-1 w-full sm:w-auto"
          >
            {(
              [
                { value: "", label: "All" },
                { value: "veg", label: "Veg" },
                { value: "egg", label: "Egg" },
                { value: "nonveg", label: "Non-veg" },
              ] as { value: "" | VegType; label: string }[]
            ).map((opt) => {
              const active = state.vegType === opt.value;
              return (
                <button
                  key={opt.value || "all"}
                  type="button"
                  aria-pressed={active}
                  onClick={() => onFilterChange({ vegType: opt.value })}
                  className={[
                    "flex-1 sm:flex-initial min-h-[34px] rounded-lg px-2.5 py-1 text-xs font-medium transition-colors cursor-pointer whitespace-nowrap",
                    active
                      ? opt.value === "veg"
                        ? "bg-diet-green-soft text-diet-green border border-diet-green-border"
                        : "bg-surface text-charcoal border border-border shadow-xs"
                      : "text-charcoal-muted hover:text-charcoal border border-transparent",
                  ].join(" ")}
                >
                  {opt.label}
                </button>
              );
            })}
          </div>

          <button
            type="button"
            aria-pressed={state.jainFriendly}
            onClick={() => onFilterChange({ jainFriendly: !state.jainFriendly })}
            className={[
              "inline-flex h-10 sm:h-9 items-center gap-1.5 rounded-xl border px-3 text-xs font-medium transition-colors cursor-pointer whitespace-nowrap",
              state.jainFriendly
                ? "border-diet-green bg-diet-green-soft text-diet-green"
                : "border-border-strong bg-surface text-charcoal-muted hover:text-charcoal",
            ].join(" ")}
          >
            <span
              className={[
                "h-1.5 w-1.5 rounded-full",
                state.jainFriendly ? "bg-diet-green" : "bg-charcoal-subtle/60",
              ].join(" ")}
              aria-hidden="true"
            />
            Jain-friendly
          </button>
        </div>

        <div className="w-full sm:w-auto sm:min-w-[170px] shrink-0">
          <label htmlFor="menu-sort" className="text-xs font-medium text-charcoal-subtle sr-only">
            Sort dishes
          </label>
          <select
            id="menu-sort"
            value={state.sortBy}
            onChange={(event) =>
              onFilterChange({ sortBy: event.target.value as MenuSortOption })
            }
            className={SELECT_CLASSES}
          >
            {MENU_SORT_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
        </div>
      </div>

      {/* Row 2: Spice range + Max price + Group toggle */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
        <div className="space-y-1 min-w-0">
          <label htmlFor="menu-min-spice" className="block text-xs font-medium text-charcoal-subtle">
            Min spice (0–5)
          </label>
          <select
            id="menu-min-spice"
            value={state.minSpice}
            onChange={(event) => {
              const nextMin = event.target.value;
              const patch: Partial<Omit<MenuFilterState, "page">> = { minSpice: nextMin };
              if (nextMin !== "" && state.maxSpice !== "" && Number(nextMin) > Number(state.maxSpice)) {
                patch.maxSpice = nextMin;
              }
              onFilterChange(patch);
            }}
            className={SELECT_CLASSES}
          >
            <option value="">Any</option>
            {SPICE_VALUES.map((level) => (
              <option key={level} value={level}>
                Level {level}
              </option>
            ))}
          </select>
        </div>

        <div className="space-y-1 min-w-0">
          <label htmlFor="menu-max-spice" className="block text-xs font-medium text-charcoal-subtle">
            Max spice (0–5)
          </label>
          <select
            id="menu-max-spice"
            value={state.maxSpice}
            onChange={(event) => {
              const nextMax = event.target.value;
              const patch: Partial<Omit<MenuFilterState, "page">> = { maxSpice: nextMax };
              if (nextMax !== "" && state.minSpice !== "" && Number(nextMax) < Number(state.minSpice)) {
                patch.minSpice = nextMax;
              }
              onFilterChange(patch);
            }}
            className={SELECT_CLASSES}
          >
            <option value="">Any</option>
            {SPICE_VALUES.map((level) => (
              <option key={level} value={level}>
                Level {level}
              </option>
            ))}
          </select>
        </div>

        <div className="space-y-1 min-w-0">
          <label htmlFor="menu-max-price" className="block text-xs font-medium text-charcoal-subtle">
            Max price (INR)
          </label>
          <input
            id="menu-max-price"
            type="text"
            inputMode="numeric"
            placeholder="e.g. 350"
            value={maxPriceInput}
            onChange={(event) => onMaxPriceChange(event.target.value)}
            className="block h-10 sm:h-9 w-full min-w-0 rounded-xl border border-border-strong bg-surface px-3 text-sm sm:text-[13px] text-charcoal placeholder:text-charcoal-subtle/75 transition-colors hover:border-charcoal-subtle focus:border-accent"
          />
        </div>

        <div className="space-y-1 min-w-0">
          <span className="block text-xs font-medium text-charcoal-subtle">View</span>
          <button
            type="button"
            aria-pressed={state.groupByVegType}
            onClick={() => onToggleGroup(!state.groupByVegType)}
            className={[
              "flex min-h-[40px] sm:min-h-[36px] w-full items-center justify-center rounded-xl border px-2 py-1 text-center text-xs font-medium leading-tight transition-colors cursor-pointer",
              state.groupByVegType
                ? "border-accent bg-accent-soft text-accent-hover"
                : "border-border-strong bg-surface text-charcoal-muted hover:text-charcoal",
            ].join(" ")}
          >
            {state.groupByVegType ? "Grouped" : "Group by veg"}
          </button>
        </div>
      </div>

      {/* Row 3: Exclude allergens + Strict verification + Reset */}
      <div className="space-y-2.5 pt-2 border-t border-border/60">
        <div className="flex flex-col sm:flex-row sm:flex-wrap sm:items-center sm:justify-between gap-2">
          <span className="text-xs font-medium text-charcoal-subtle">
            Exclude allergens (added to your profile rules)
          </span>
          <label className="inline-flex items-center gap-2 text-xs text-charcoal-muted cursor-pointer select-none min-w-0">
            <input
              type="checkbox"
              checked={state.strictAllergenVerification}
              onChange={(event) =>
                onFilterChange({ strictAllergenVerification: event.target.checked })
              }
              className="h-4 w-4 shrink-0 rounded border-border-strong accent-accent cursor-pointer"
            />
            <span>Hide unverified allergen records</span>
          </label>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          {DATASET_ALLERGENS.map((allergen) => {
            const active = state.excludeAllergens.includes(allergen);
            return (
              <button
                key={allergen}
                type="button"
                aria-pressed={active}
                onClick={() => toggleAllergen(allergen)}
                className={[
                  "min-h-[34px] rounded-full border px-3 py-1 text-xs font-medium transition-colors cursor-pointer",
                  active
                    ? "border-accent bg-accent-soft text-accent-hover"
                    : "border-border bg-surface-subtle text-charcoal-muted hover:border-border-strong hover:text-charcoal",
                ].join(" ")}
              >
                {active ? "× " : ""}
                {formatAllergenLabel(allergen)}
              </button>
            );
          })}

          {activeCount > 0 && (
            <Button
              variant="ghost"
              size="sm"
              onClick={onReset}
              className="sm:ml-auto h-8 px-2.5 text-xs"
            >
              Reset filters ({activeCount})
            </Button>
          )}
        </div>
      </div>
    </Card>
  );
}
