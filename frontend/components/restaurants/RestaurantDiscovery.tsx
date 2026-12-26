"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { searchRestaurants } from "@/lib/api/restaurants";
import { isApiError } from "@/lib/api/errors";
import type { RestaurantSearchResponse } from "@/lib/api/types";
import {
  DISCOVERY_PAGE_SIZE,
  INITIAL_DISCOVERY_STATE,
  countActiveFilters,
  discoveryStateToApiParams,
  discoveryStateToQueryString,
  parseDiscoverySearchParams,
  updateDiscoveryFilter,
  type DiscoveryState,
} from "@/lib/restaurants/discovery";
import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { Pagination } from "./Pagination";
import { RestaurantCard, RestaurantCardSkeleton } from "./RestaurantCard";
import { RestaurantFilters } from "./RestaurantFilters";

const SEARCH_DEBOUNCE_MS = 300;

export function RestaurantDiscovery() {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();

  const searchParamsKey = searchParams.toString();
  const state = useMemo(
    () => parseDiscoverySearchParams(new URLSearchParams(searchParamsKey)),
    [searchParamsKey],
  );

  // Local search input kept responsive while debouncing URL/API updates by ~300ms.
  const [searchInput, setSearchInput] = useState(state.name);
  const debounceTimerRef = useRef<number | null>(null);
  const lastCommittedNameRef = useRef(state.name);

  // Keep search input synchronized when user navigates Back/Forward or resets filters.
  useEffect(() => {
    if (state.name !== lastCommittedNameRef.current) {
      lastCommittedNameRef.current = state.name;
      const timer = window.setTimeout(() => setSearchInput(state.name), 0);
      return () => window.clearTimeout(timer);
    }
  }, [state.name]);

  const [data, setData] = useState<RestaurantSearchResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<{ message: string; requestId: string | null } | null>(null);
  const [reloadNonce, setReloadNonce] = useState(0);

  const commitStateToUrl = useCallback(
    (nextState: DiscoveryState, { replace = false }: { replace?: boolean } = {}) => {
      const qs = discoveryStateToQueryString(nextState);
      const target = `${pathname}${qs}`;
      if (replace) {
        router.replace(target, { scroll: false });
      } else {
        router.push(target, { scroll: false });
      }
    },
    [pathname, router],
  );

  const handleFilterChange = useCallback(
    (patch: Partial<Omit<DiscoveryState, "page">>) => {
      const next = updateDiscoveryFilter(state, patch);
      commitStateToUrl(next, { replace: true });
    },
    [state, commitStateToUrl],
  );

  const handleSearchChange = useCallback(
    (value: string) => {
      setSearchInput(value);
      if (debounceTimerRef.current !== null) {
        window.clearTimeout(debounceTimerRef.current);
      }
      debounceTimerRef.current = window.setTimeout(() => {
        const trimmed = value.trim();
        if (trimmed === state.name) return;
        lastCommittedNameRef.current = trimmed;
        const next = updateDiscoveryFilter(state, { name: trimmed });
        commitStateToUrl(next, { replace: true });
      }, SEARCH_DEBOUNCE_MS);
    },
    [state, commitStateToUrl],
  );

  useEffect(() => {
    return () => {
      if (debounceTimerRef.current !== null) {
        window.clearTimeout(debounceTimerRef.current);
      }
    };
  }, []);

  const handlePageChange = useCallback(
    (nextPage: number) => {
      const next: DiscoveryState = { ...state, page: Math.max(1, nextPage) };
      commitStateToUrl(next, { replace: false });
      window.scrollTo({ top: 0, behavior: "smooth" });
    },
    [state, commitStateToUrl],
  );

  const handleReset = useCallback(() => {
    if (debounceTimerRef.current !== null) {
      window.clearTimeout(debounceTimerRef.current);
    }
    setSearchInput("");
    lastCommittedNameRef.current = "";
    commitStateToUrl(INITIAL_DISCOVERY_STATE, { replace: true });
  }, [commitStateToUrl]);

  const handleRetry = useCallback(() => {
    setReloadNonce((n) => n + 1);
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    let active = true;

    const apiParams = discoveryStateToApiParams(state);

    void Promise.resolve().then(() => {
      if (!active || controller.signal.aborted) return;
      setLoading(true);
      setError(null);
    });

    searchRestaurants(apiParams, controller.signal)
      .then((response) => {
        if (!active || controller.signal.aborted) return;
        setData(response);
        setError(null);
      })
      .catch((err: unknown) => {
        if (!active || (err instanceof DOMException && err.name === "AbortError")) return;
        if (isApiError(err)) {
          setError({ message: err.userMessage, requestId: err.requestId });
        } else {
          setError({
            message: "Unable to load restaurants right now. Please try again.",
            requestId: null,
          });
        }
      })
      .finally(() => {
        if (active && !controller.signal.aborted) {
          setLoading(false);
        }
      });

    return () => {
      active = false;
      controller.abort();
    };
  }, [state, reloadNonce]);

  const hasFilters = countActiveFilters(state) > 0;
  const total = data?.pagination.total ?? 0;

  return (
    <div className="space-y-6">
      <RestaurantFilters
        searchInput={searchInput}
        onSearchChange={handleSearchChange}
        state={state}
        onFilterChange={handleFilterChange}
        onReset={handleReset}
      />

      {/* Result count + static snapshot notice */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2 text-xs text-charcoal-subtle">
        <p aria-live="polite">
          {loading && !data
            ? "Loading restaurants…"
            : `${total} ${total === 1 ? "restaurant" : "restaurants"} found`}
        </p>
        <p className="inline-flex items-center gap-1.5">
          <span className="h-1.5 w-1.5 rounded-full bg-charcoal-subtle/60" aria-hidden="true" />
          Open/closed status reflects the static dataset snapshot, not live availability.
        </p>
      </div>

      {/* Error state */}
      {error && (
        <Alert variant="error" title="Could not load restaurants" requestId={error.requestId}>
          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 mt-1">
            <span>{error.message}</span>
            <Button variant="secondary" size="sm" onClick={handleRetry} className="self-start">
              Retry
            </Button>
          </div>
        </Alert>
      )}

      {/* Loading skeletons */}
      {loading && (
        <div
          aria-busy="true"
          aria-label="Loading restaurants"
          className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5"
        >
          {Array.from({ length: DISCOVERY_PAGE_SIZE }).map((_, index) => (
            <RestaurantCardSkeleton key={index} />
          ))}
        </div>
      )}

      {/* Results grid */}
      {!loading && !error && data && data.items.length > 0 && (
        <>
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
            {data.items.map((restaurant) => (
              <RestaurantCard key={restaurant.id} restaurant={restaurant} />
            ))}
          </div>

          <Pagination
            pagination={data.pagination}
            onPageChange={handlePageChange}
            disabled={loading}
          />
        </>
      )}

      {/* Empty state */}
      {!loading && !error && data && data.items.length === 0 && (
        <Card className="p-8 sm:p-12 text-center space-y-4">
          <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl border border-border bg-ivory-deep/70 text-charcoal-subtle">
            <svg
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.7"
              strokeLinecap="round"
              strokeLinejoin="round"
              className="h-5 w-5"
              aria-hidden="true"
            >
              <circle cx="11" cy="11" r="7" />
              <path d="m16.5 16.5 4 4" />
            </svg>
          </div>
          <div className="space-y-1 max-w-sm mx-auto">
            <h2 className="font-display text-lg font-semibold text-charcoal">
              No matching restaurants
            </h2>
            <p className="text-sm text-charcoal-muted leading-relaxed">
              {hasFilters
                ? "Try loosening your city, cuisine, rating, price, or search filters to see more options."
                : "No restaurants were returned from the catalog."}
            </p>
          </div>
          {hasFilters && (
            <Button variant="secondary" onClick={handleReset}>
              Reset all filters
            </Button>
          )}
        </Card>
      )}

      {/* Authoritative backend disclaimer */}
      {data?.data_disclaimer && (
        <p className="text-xs text-charcoal-subtle leading-relaxed border-t border-border/60 pt-4">
          {data.data_disclaimer}
        </p>
      )}
    </div>
  );
}
