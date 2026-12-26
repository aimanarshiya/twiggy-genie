"use client";

import {
  DATASET_CITIES,
  DATASET_CUISINES,
  DATASET_PRICE_BANDS,
  RESTAURANT_SORT_OPTIONS,
  formatPriceBand,
} from "@/lib/catalog/constants";
import type { RestaurantSortOption } from "@/lib/api/types";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import {
  countActiveFilters,
  type DiscoveryState,
} from "@/lib/restaurants/discovery";

const SELECT_CLASSES =
  "block h-10 w-full rounded-xl border border-border-strong bg-surface px-3 text-sm text-charcoal transition-colors hover:border-charcoal-subtle focus:border-accent";

const RATING_OPTIONS = [
  { value: "", label: "Any rating" },
  { value: "3.5", label: "3.5+ stars" },
  { value: "4", label: "4.0+ stars" },
  { value: "4.5", label: "4.5+ stars" },
];

export function RestaurantFilters({
  searchInput,
  onSearchChange,
  state,
  onFilterChange,
  onReset,
}: {
  searchInput: string;
  onSearchChange: (value: string) => void;
  state: DiscoveryState;
  onFilterChange: (patch: Partial<Omit<DiscoveryState, "page">>) => void;
  onReset: () => void;
}) {
  const activeCount = countActiveFilters({ ...state, name: searchInput });

  return (
    <Card className="p-4 sm:p-5 space-y-4">
      {/* Row 1: Search + Sort */}
      <div className="flex flex-col md:flex-row gap-3">
        <div className="relative flex-1">
          <label htmlFor="restaurant-search" className="sr-only">
            Search restaurants by name
          </label>
          <svg
            viewBox="0 0 20 20"
            fill="none"
            stroke="currentColor"
            strokeWidth="1.8"
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden="true"
            className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-charcoal-subtle"
          >
            <circle cx="9" cy="9" r="5.75" />
            <path d="m13.5 13.5 3.25 3.25" />
          </svg>
          <input
            id="restaurant-search"
            type="search"
            value={searchInput}
            onChange={(event) => onSearchChange(event.target.value)}
            placeholder="Search by restaurant name…"
            maxLength={200}
            className="block h-11 w-full rounded-xl border border-border-strong bg-surface pl-10 pr-4 text-[15px] text-charcoal placeholder:text-charcoal-subtle/80 transition-colors hover:border-charcoal-subtle focus:border-accent"
          />
        </div>

        <div className="flex items-center gap-2.5 md:w-56 shrink-0">
          <label htmlFor="restaurant-sort" className="sr-only">
            Sort restaurants
          </label>
          <select
            id="restaurant-sort"
            value={state.sortBy}
            onChange={(event) =>
              onFilterChange({ sortBy: event.target.value as RestaurantSortOption })
            }
            className={`${SELECT_CLASSES} h-11`}
          >
            {RESTAURANT_SORT_OPTIONS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </div>
      </div>

      {/* Row 2: Facet filters */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <div className="space-y-1">
          <label htmlFor="filter-city" className="block text-xs font-medium text-charcoal-subtle">
            City
          </label>
          <select
            id="filter-city"
            value={state.city}
            onChange={(event) => onFilterChange({ city: event.target.value })}
            className={SELECT_CLASSES}
          >
            <option value="">All cities</option>
            {DATASET_CITIES.map((city) => (
              <option key={city} value={city}>
                {city}
              </option>
            ))}
          </select>
        </div>

        <div className="space-y-1">
          <label htmlFor="filter-cuisine" className="block text-xs font-medium text-charcoal-subtle">
            Cuisine
          </label>
          <select
            id="filter-cuisine"
            value={state.cuisine}
            onChange={(event) => onFilterChange({ cuisine: event.target.value })}
            className={SELECT_CLASSES}
          >
            <option value="">All cuisines</option>
            {DATASET_CUISINES.map((cuisine) => (
              <option key={cuisine} value={cuisine}>
                {cuisine}
              </option>
            ))}
          </select>
        </div>

        <div className="space-y-1">
          <label htmlFor="filter-rating" className="block text-xs font-medium text-charcoal-subtle">
            Minimum rating
          </label>
          <select
            id="filter-rating"
            value={state.minRating}
            onChange={(event) => onFilterChange({ minRating: event.target.value })}
            className={SELECT_CLASSES}
          >
            {RATING_OPTIONS.map((opt) => (
              <option key={opt.value || "any"} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
        </div>

        <div className="space-y-1">
          <label htmlFor="filter-price" className="block text-xs font-medium text-charcoal-subtle">
            Price band
          </label>
          <select
            id="filter-price"
            value={state.priceBand}
            onChange={(event) => onFilterChange({ priceBand: event.target.value })}
            className={SELECT_CLASSES}
          >
            <option value="">Any price band</option>
            {DATASET_PRICE_BANDS.map((band) => (
              <option key={band} value={String(band)}>
                {formatPriceBand(band)} (Band {band})
              </option>
            ))}
          </select>
        </div>
      </div>

      {/* Row 3: Dataset open/closed filter + Reset */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 pt-1">
        <div
          role="group"
          aria-label="Dataset open status filter"
          className="inline-flex items-center gap-1 rounded-xl border border-border bg-surface-subtle p-1 self-start"
        >
          {(
            [
              { value: "all", label: "All" },
              { value: "open", label: "Open (dataset)" },
              { value: "closed", label: "Closed (dataset)" },
            ] as const
          ).map((option) => {
            const active = state.openFilter === option.value;
            return (
              <button
                key={option.value}
                type="button"
                aria-pressed={active}
                onClick={() => onFilterChange({ openFilter: option.value })}
                className={[
                  "rounded-lg px-3 py-1.5 text-xs font-medium transition-colors cursor-pointer",
                  active
                    ? "bg-surface text-charcoal shadow-xs border border-border"
                    : "text-charcoal-muted hover:text-charcoal border border-transparent",
                ].join(" ")}
              >
                {option.label}
              </button>
            );
          })}
        </div>

        {activeCount > 0 && (
          <Button variant="ghost" size="sm" onClick={onReset} className="self-start sm:self-auto">
            Reset filters ({activeCount})
          </Button>
        )}
      </div>
    </Card>
  );
}
