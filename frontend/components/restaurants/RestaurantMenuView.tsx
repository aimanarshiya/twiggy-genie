"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useAuth } from "@/components/auth/AuthProvider";
import { useCart } from "@/components/cart/CartProvider";
import { CartSummaryBar } from "@/components/cart/CartSummaryBar";
import { CrossRestaurantModal } from "@/components/cart/CrossRestaurantModal";
import { getMe } from "@/lib/api/auth";
import { getCrossRestaurantConflict, isApiError } from "@/lib/api/errors";
import { getRestaurantById, getRestaurantMenu } from "@/lib/api/restaurants";
import type { DishOut, MenuResponse, RestaurantOut, UserProfile } from "@/lib/api/types";
import { formatAllergenLabel, formatPriceBand } from "@/lib/catalog/constants";
import {
  INITIAL_MENU_FILTER_STATE,
  countActiveMenuFilters,
  menuStateToApiParams,
  menuStateToQueryString,
  parseMenuSearchParams,
  updateMenuFilter,
  type MenuFilterState,
} from "@/lib/restaurants/menu";
import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { CuisineTile } from "./CuisineTile";
import { DishCard, DishCardSkeleton } from "./DishCard";
import { MenuFilters } from "./MenuFilters";
import { Pagination } from "./Pagination";

const MAX_PRICE_DEBOUNCE_MS = 350;

const DIET_LABELS: Record<string, string> = {
  veg: "Vegetarian",
  jain: "Jain",
  egg: "Eggetarian",
  nonveg: "Non-vegetarian",
};

const VEG_GROUP_ORDER: { key: string; title: string }[] = [
  { key: "veg", title: "Vegetarian" },
  { key: "egg", title: "Contains egg" },
  { key: "nonveg", title: "Non-vegetarian" },
];

export function RestaurantMenuView({ restaurantId }: { restaurantId: string }) {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const { status: authStatus, getAccessToken } = useAuth();
  const { cart, addItem, updateItem, removeItem, clearCart, refreshCart } = useCart();

  const searchParamsKey = searchParams.toString();
  const filterState = useMemo(
    () => parseMenuSearchParams(new URLSearchParams(searchParamsKey)),
    [searchParamsKey],
  );

  // Max price input debounced cleanly into URL query params
  const [maxPriceInput, setMaxPriceInput] = useState(filterState.maxPrice);
  const priceTimerRef = useRef<number | null>(null);
  const lastCommittedPriceRef = useRef(filterState.maxPrice);

  useEffect(() => {
    if (filterState.maxPrice !== lastCommittedPriceRef.current) {
      lastCommittedPriceRef.current = filterState.maxPrice;
      const t = window.setTimeout(() => setMaxPriceInput(filterState.maxPrice), 0);
      return () => window.clearTimeout(t);
    }
  }, [filterState.maxPrice]);

  useEffect(() => {
    return () => {
      if (priceTimerRef.current !== null) {
        window.clearTimeout(priceTimerRef.current);
      }
    };
  }, []);

  // Restaurant detail state
  const [restaurant, setRestaurant] = useState<RestaurantOut | null>(null);
  const [restaurantLoading, setRestaurantLoading] = useState(true);
  const [restaurantError, setRestaurantError] = useState<{
    status: number;
    message: string;
    requestId: string | null;
  } | null>(null);

  // Saved customer profile summary (when signed in)
  const [profile, setProfile] = useState<UserProfile | null>(null);

  // Menu state
  const [menu, setMenu] = useState<MenuResponse | null>(null);
  const [menuLoading, setMenuLoading] = useState(true);
  const [menuError, setMenuError] = useState<{ message: string; requestId: string | null } | null>(
    null,
  );
  const [reloadNonce, setReloadNonce] = useState(0);

  // Per-dish cart mutation & feedback state
  const [mutatingDishId, setMutatingDishId] = useState<string | null>(null);
  const [clearingCart, setClearingCart] = useState(false);
  const [dishErrors, setDishErrors] = useState<
    Record<string, { message: string; requestId: string | null }>
  >({});
  const [cartNotice, setCartNotice] = useState<{
    variant: "success" | "error";
    message: string;
    requestId?: string | null;
  } | null>(null);

  // Explicit cross-restaurant confirmation modal state
  const [conflictDish, setConflictDish] = useState<{
    dish: DishOut;
    currentRestaurantId: string | null;
  } | null>(null);
  const [conflictLoading, setConflictLoading] = useState(false);
  const [conflictError, setConflictError] = useState<{
    message: string;
    requestId: string | null;
  } | null>(null);

  const commitFilters = useCallback(
    (next: MenuFilterState, { replace = true }: { replace?: boolean } = {}) => {
      const qs = menuStateToQueryString(next);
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
    (patch: Partial<Omit<MenuFilterState, "page">>) => {
      commitFilters(updateMenuFilter(filterState, patch));
    },
    [filterState, commitFilters],
  );

  const handleToggleGroup = useCallback(
    (grouped: boolean) => {
      commitFilters({ ...filterState, groupByVegType: grouped });
    },
    [filterState, commitFilters],
  );

  const handleMaxPriceChange = useCallback(
    (rawValue: string) => {
      setMaxPriceInput(rawValue);
      if (priceTimerRef.current !== null) {
        window.clearTimeout(priceTimerRef.current);
      }
      priceTimerRef.current = window.setTimeout(() => {
        const digits = rawValue.trim();
        const sanitized = /^\d+$/.test(digits) && Number(digits) > 0 ? digits : "";
        if (sanitized === filterState.maxPrice) return;
        lastCommittedPriceRef.current = sanitized;
        commitFilters(updateMenuFilter(filterState, { maxPrice: sanitized }));
      }, MAX_PRICE_DEBOUNCE_MS);
    },
    [filterState, commitFilters],
  );

  const handleResetFilters = useCallback(() => {
    if (priceTimerRef.current !== null) {
      window.clearTimeout(priceTimerRef.current);
    }
    setMaxPriceInput("");
    lastCommittedPriceRef.current = "";
    commitFilters(INITIAL_MENU_FILTER_STATE);
  }, [commitFilters]);

  const handlePageChange = useCallback(
    (nextPage: number) => {
      commitFilters({ ...filterState, page: Math.max(1, nextPage) }, { replace: false });
      window.scrollTo({ top: 0, behavior: "smooth" });
    },
    [filterState, commitFilters],
  );

  // 1. Load restaurant details (public)
  useEffect(() => {
    const controller = new AbortController();
    let active = true;

    void Promise.resolve().then(() => {
      if (!active || controller.signal.aborted) return;
      setRestaurantLoading(true);
      setRestaurantError(null);
    });

    getRestaurantById(restaurantId, controller.signal)
      .then((result) => {
        if (!active || controller.signal.aborted) return;
        setRestaurant(result);
        setRestaurantError(null);
      })
      .catch((err: unknown) => {
        if (!active || (err instanceof DOMException && err.name === "AbortError")) return;
        if (isApiError(err)) {
          setRestaurantError({
            status: err.status,
            message: err.userMessage,
            requestId: err.requestId,
          });
        } else {
          setRestaurantError({
            status: 0,
            message: "Unable to load restaurant details right now.",
            requestId: null,
          });
        }
      })
      .finally(() => {
        if (active && !controller.signal.aborted) {
          setRestaurantLoading(false);
        }
      });

    return () => {
      active = false;
      controller.abort();
    };
  }, [restaurantId, reloadNonce]);

  // 2. Load customer profile summary when authenticated
  useEffect(() => {
    if (authStatus !== "authenticated") {
      void Promise.resolve().then(() => setProfile(null));
      return;
    }

    const controller = new AbortController();
    let active = true;

    getMe(getAccessToken, controller.signal)
      .then((me) => {
        if (!active || controller.signal.aborted) return;
        setProfile(me.profile);
      })
      .catch(() => {
        if (!active || controller.signal.aborted) return;
        setProfile(null);
      });

    return () => {
      active = false;
      controller.abort();
    };
  }, [authStatus, getAccessToken]);

  // 3. Load menu — MUST wait until authStatus !== "loading" so authenticated requests always carry the token!
  useEffect(() => {
    if (authStatus === "loading") {
      return;
    }

    const controller = new AbortController();
    let active = true;
    const apiParams = menuStateToApiParams(filterState);

    void Promise.resolve().then(() => {
      if (!active || controller.signal.aborted) return;
      setMenuLoading(true);
      setMenuError(null);
    });

    getRestaurantMenu(restaurantId, apiParams, {
      getAccessToken: authStatus === "authenticated" ? getAccessToken : undefined,
      signal: controller.signal,
    })
      .then((response) => {
        if (!active || controller.signal.aborted) return;
        setMenu(response);
        setMenuError(null);
      })
      .catch((err: unknown) => {
        if (!active || (err instanceof DOMException && err.name === "AbortError")) return;
        if (isApiError(err)) {
          setMenuError({ message: err.userMessage, requestId: err.requestId });
        } else {
          setMenuError({
            message: "Unable to load this menu right now. Please try again.",
            requestId: null,
          });
        }
      })
      .finally(() => {
        if (active && !controller.signal.aborted) {
          setMenuLoading(false);
        }
      });

    return () => {
      active = false;
      controller.abort();
    };
  }, [restaurantId, filterState, authStatus, getAccessToken, reloadNonce]);

  // Map dish_id -> quantity currently in the active cart (for THIS restaurant)
  const quantitiesByDish = useMemo(() => {
    const map: Record<string, number> = {};
    if (cart && cart.restaurant_id === restaurantId) {
      for (const item of cart.items) {
        map[item.dish_id] = item.quantity;
      }
    }
    return map;
  }, [cart, restaurantId]);

  const handleAddDish = useCallback(
    async (dish: DishOut) => {
      setCartNotice(null);
      if (authStatus !== "authenticated") {
        const next = encodeURIComponent(`/restaurants/${restaurantId}`);
        router.push(`/login?next=${next}`);
        return;
      }

      setDishErrors((prev) => {
        const next = { ...prev };
        delete next[dish.id];
        return next;
      });
      setMutatingDishId(dish.id);
      try {
        await addItem({ restaurant_id: restaurantId, dish_id: dish.id, quantity: 1 });
        setCartNotice({
          variant: "success",
          message: `Added ${dish.name} to your cart.`,
        });
      } catch (err) {
        const conflict = getCrossRestaurantConflict(err);
        if (conflict) {
          setConflictError(null);
          setConflictDish({ dish, currentRestaurantId: conflict.currentRestaurantId });
          return;
        }
        if (isApiError(err)) {
          setDishErrors((prev) => ({
            ...prev,
            [dish.id]: { message: err.userMessage, requestId: err.requestId },
          }));
        } else {
          setDishErrors((prev) => ({
            ...prev,
            [dish.id]: { message: "Could not add this dish to your cart.", requestId: null },
          }));
        }
      } finally {
        setMutatingDishId(null);
      }
    },
    [authStatus, restaurantId, router, addItem],
  );

  const handleUpdateQty = useCallback(
    async (dishId: string, nextQty: number) => {
      setCartNotice(null);
      setDishErrors((prev) => {
        const next = { ...prev };
        delete next[dishId];
        return next;
      });
      setMutatingDishId(dishId);
      try {
        await updateItem(dishId, nextQty);
      } catch (err) {
        if (isApiError(err)) {
          setDishErrors((prev) => ({
            ...prev,
            [dishId]: { message: err.userMessage, requestId: err.requestId },
          }));
          setCartNotice({
            variant: "error",
            message: err.userMessage,
            requestId: err.requestId,
          });
        }
      } finally {
        setMutatingDishId(null);
      }
    },
    [updateItem],
  );

  const handleRemoveItem = useCallback(
    async (dishId: string) => {
      setCartNotice(null);
      setMutatingDishId(dishId);
      try {
        await removeItem(dishId);
      } catch (err) {
        if (isApiError(err)) {
          setCartNotice({
            variant: "error",
            message: err.userMessage,
            requestId: err.requestId,
          });
        }
      } finally {
        setMutatingDishId(null);
      }
    },
    [removeItem],
  );

  const handleClearCart = useCallback(async () => {
    setCartNotice(null);
    setClearingCart(true);
    try {
      await clearCart();
      setCartNotice({
        variant: "success",
        message: "Your cart has been cleared.",
      });
    } catch (err) {
      if (isApiError(err)) {
        setCartNotice({
          variant: "error",
          message: err.userMessage,
          requestId: err.requestId,
        });
      }
    } finally {
      setClearingCart(false);
    }
  }, [clearCart]);

  const handleConfirmSwitch = useCallback(async () => {
    if (!conflictDish) return;
    const { dish } = conflictDish;
    setConflictLoading(true);
    setConflictError(null);
    setCartNotice(null);

    try {
      await clearCart();
    } catch (err) {
      setConflictLoading(false);
      setConflictError({
        message: isApiError(err) ? err.userMessage : "Could not clear your existing cart.",
        requestId: isApiError(err) ? err.requestId : null,
      });
      return;
    }

    try {
      await addItem({ restaurant_id: restaurantId, dish_id: dish.id, quantity: 1 });
      setConflictDish(null);
      setCartNotice({
        variant: "success",
        message: `Switched cart and added ${dish.name}.`,
      });
    } catch (err) {
      // Cart was cleared but adding the new dish failed -> refresh cart & show actual error!
      await refreshCart();
      const message = isApiError(err)
        ? err.userMessage
        : "Your cart was cleared, but adding the new dish failed.";
      const requestId = isApiError(err) ? err.requestId : null;
      setConflictError({ message, requestId });
      setCartNotice({ variant: "error", message, requestId });
    } finally {
      setConflictLoading(false);
    }
  }, [conflictDish, clearCart, addItem, restaurantId, refreshCart]);

  const hasFilters = countActiveMenuFilters(filterState) > 0;

  // Group dishes ONLY by verified `veg_type` when user enables grouping
  const groupedDishes = useMemo(() => {
    const items = menu?.items ?? [];
    if (!filterState.groupByVegType) return null;
    const groups: { key: string; title: string; items: DishOut[] }[] = [];
    for (const meta of VEG_GROUP_ORDER) {
      const subset = items.filter((d) => d.veg_type === meta.key);
      if (subset.length > 0) {
        groups.push({ key: meta.key, title: meta.title, items: subset });
      }
    }
    const known = new Set(VEG_GROUP_ORDER.map((g) => g.key));
    const others = items.filter((d) => !known.has(d.veg_type));
    if (others.length > 0) {
      groups.push({ key: "other", title: "Other", items: others });
    }
    return groups;
  }, [menu, filterState.groupByVegType]);

  // 404 Not Found state
  if (!restaurantLoading && restaurantError && restaurantError.status === 404) {
    return (
      <div className="mx-auto max-w-2xl py-10">
        <Card className="p-8 sm:p-10 text-center space-y-4">
          <p className="text-xs font-semibold uppercase tracking-[0.1em] text-accent">
            Not found
          </p>
          <h1 className="font-display text-2xl font-bold text-charcoal">
            Restaurant not found
          </h1>
          <p className="text-sm text-charcoal-muted leading-relaxed">
            We couldn&apos;t find a restaurant with ID{" "}
            <span className="font-mono text-xs text-charcoal">{restaurantId}</span> in the
            catalog.
          </p>
          <Link
            href="/restaurants"
            className="inline-flex h-11 items-center justify-center rounded-xl bg-accent px-5 text-sm font-medium text-white shadow-[var(--shadow-button)] transition-colors hover:bg-accent-hover"
          >
            ← Back to restaurants
          </Link>
        </Card>
      </div>
    );
  }

  return (
    <div className="min-w-0 space-y-5 sm:space-y-6 pb-[calc(6.5rem+env(safe-area-inset-bottom))] lg:pb-8">
      <Link
        href="/restaurants"
        className="inline-flex items-center gap-1.5 text-sm font-medium text-charcoal-muted hover:text-charcoal transition-colors"
      >
        ← Back to restaurants
      </Link>

      {/* Non-404 restaurant detail error */}
      {restaurantError && (
        <Alert
          variant="error"
          title="Could not load restaurant details"
          requestId={restaurantError.requestId}
        >
          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 mt-1">
            <span>{restaurantError.message}</span>
            <Button
              size="sm"
              variant="secondary"
              onClick={() => setReloadNonce((n) => n + 1)}
            >
              Retry
            </Button>
          </div>
        </Alert>
      )}

      {/* Restaurant Header Card */}
      {restaurantLoading ? (
        <Card className="p-5 sm:p-7 space-y-4">
          <div className="h-24 rounded-xl bg-ivory-deep/80 animate-pulse" />
          <div className="h-7 w-1/3 rounded-md bg-ivory-deep/85 animate-pulse" />
          <div className="h-4 w-2/3 rounded-md bg-ivory-deep/70 animate-pulse" />
        </Card>
      ) : restaurant ? (
        <Card className="min-w-0 p-4 sm:p-6 lg:p-7 space-y-4 overflow-hidden">
          <CuisineTile cuisine={restaurant.cuisine}>
            <span
              className={[
                "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium bg-surface/95",
                restaurant.is_open
                  ? "border-diet-green-border text-diet-green"
                  : "border-border-strong text-charcoal-subtle",
              ].join(" ")}
            >
              <span
                aria-hidden="true"
                className={`h-1.5 w-1.5 rounded-full ${
                  restaurant.is_open ? "bg-diet-green" : "bg-charcoal-subtle/70"
                }`}
              />
              {restaurant.is_open ? "Open (dataset snapshot)" : "Closed (dataset snapshot)"}
            </span>
          </CuisineTile>

          <div className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-3 min-w-0">
            <div className="space-y-1.5 min-w-0">
              <h1 className="font-display text-2xl sm:text-3xl font-bold tracking-[-0.025em] text-charcoal break-words [overflow-wrap:anywhere]">
                {restaurant.name}
              </h1>
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-charcoal-muted">
                <span className="font-medium text-charcoal">{restaurant.cuisine}</span>
                <span>{restaurant.city}</span>
                <span className="font-medium text-charcoal">
                  {formatPriceBand(restaurant.price_band)}
                </span>
                <span>Hours: {restaurant.open_hours}</span>
              </div>
            </div>

            <span
              aria-label={`Rated ${restaurant.rating.toFixed(1)} out of 5`}
              className="inline-flex self-start items-center gap-1 rounded-xl border border-border bg-surface-subtle px-3 py-1.5 text-sm font-semibold text-charcoal shrink-0"
            >
              <svg
                viewBox="0 0 20 20"
                fill="currentColor"
                className="h-4 w-4 text-accent"
                aria-hidden="true"
              >
                <path d="M9.049 2.927c.3-.921 1.603-.921 1.902 0l1.286 3.957a1 1 0 00.95.69h4.162c.969 0 1.371 1.24.588 1.81l-3.368 2.448a1 1 0 00-.364 1.118l1.287 3.957c.3.921-.755 1.688-1.54 1.118l-3.368-2.448a1 1 0 00-1.175 0l-3.368 2.448c-.784.57-1.838-.197-1.539-1.118l1.286-3.957a1 1 0 00-.364-1.118L2.063 9.384c-.783-.57-.38-1.81.588-1.81h4.162a1 1 0 00.95-.69l1.286-3.957z" />
              </svg>
              {restaurant.rating.toFixed(1)}
            </span>
          </div>

          {restaurant.description && (
            <p className="text-sm sm:text-[15px] text-charcoal-muted leading-relaxed break-words [overflow-wrap:anywhere]">
              {restaurant.description}
            </p>
          )}

          {restaurant.prompt_injection_detected && (
            <Alert variant="warning" title="Content safety notice">
              This restaurant&apos;s listing text was flagged by our safety scan and is shown
              strictly as plain text. It does not affect your preferences or orders.
            </Alert>
          )}

          {!restaurant.is_open && (
            <Alert variant="info" title="Marked closed in dataset snapshot">
              You can browse the full menu below, but adding or increasing items is disabled
              while this restaurant is marked closed.
            </Alert>
          )}
        </Card>
      ) : null}

      {/* Main 12-column menu + sticky cart layout */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 sm:gap-6 items-start min-w-0">
        <div className="lg:col-span-8 min-w-0 space-y-5">
          {/* Saved customer dietary/allergen banner */}
          {authStatus === "authenticated" &&
            profile &&
            (profile.diet || profile.allergens.length > 0) && (
              <div className="rounded-xl border border-diet-green-border bg-diet-green-soft/75 px-4 py-3 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
                <p className="text-xs sm:text-sm text-diet-green leading-relaxed">
                  <span className="font-semibold">Saved profile active:</span>{" "}
                  {[
                    profile.diet ? `${DIET_LABELS[profile.diet] ?? profile.diet} only` : null,
                    profile.allergens.length > 0
                      ? `Excludes ${profile.allergens.map(formatAllergenLabel).join(", ")}`
                      : null,
                  ]
                    .filter(Boolean)
                    .join(" · ")}
                  . Menu filters can narrow results further but never widen these rules.
                </p>
                <Link
                  href="/profile"
                  className="text-xs font-semibold text-diet-green underline underline-offset-2 shrink-0"
                >
                  Edit profile
                </Link>
              </div>
            )}

          {cartNotice && (
            <Alert variant={cartNotice.variant} requestId={cartNotice.requestId ?? null}>
              <div className="flex items-start justify-between gap-3">
                <span>{cartNotice.message}</span>
                <button
                  type="button"
                  onClick={() => setCartNotice(null)}
                  className="text-xs underline underline-offset-2 shrink-0 cursor-pointer"
                >
                  Dismiss
                </button>
              </div>
            </Alert>
          )}

          <MenuFilters
            state={filterState}
            maxPriceInput={maxPriceInput}
            onMaxPriceChange={handleMaxPriceChange}
            onFilterChange={handleFilterChange}
            onToggleGroup={handleToggleGroup}
            onReset={handleResetFilters}
          />

          <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-charcoal-subtle">
            <p aria-live="polite">
              {menuLoading || authStatus === "loading"
                ? "Loading menu…"
                : `${menu?.pagination.total ?? 0} ${
                    menu?.pagination.total === 1 ? "dish" : "dishes"
                  } shown`}
            </p>
            <span>Prep times reflect dataset values only (no live delivery ETA).</span>
          </div>

          {menuError && (
            <Alert variant="error" title="Could not load menu" requestId={menuError.requestId}>
              <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 mt-1">
                <span>{menuError.message}</span>
                <Button
                  size="sm"
                  variant="secondary"
                  onClick={() => setReloadNonce((n) => n + 1)}
                >
                  Retry
                </Button>
              </div>
            </Alert>
          )}

          {(menuLoading || authStatus === "loading") && (
            <div className="space-y-3" aria-busy="true" aria-label="Loading menu dishes">
              {Array.from({ length: 6 }).map((_, idx) => (
                <DishCardSkeleton key={idx} />
              ))}
            </div>
          )}

          {!menuLoading && authStatus !== "loading" && !menuError && menu && menu.items.length > 0 && (
            <>
              {groupedDishes ? (
                <div className="space-y-6">
                  {groupedDishes.map((group) => (
                    <section key={group.key} className="space-y-3">
                      <h2 className="font-display text-sm font-semibold uppercase tracking-[0.08em] text-charcoal-subtle border-b border-border/70 pb-1.5">
                        {group.title} ({group.items.length})
                      </h2>
                      <div className="space-y-3">
                        {group.items.map((dish) => (
                          <DishCard
                            key={dish.id}
                            dish={dish}
                            quantityInCart={quantitiesByDish[dish.id] ?? 0}
                            restaurantIsOpen={restaurant?.is_open ?? menu.restaurant_is_open}
                            isUpdating={mutatingDishId === dish.id}
                            itemError={dishErrors[dish.id] ?? null}
                            onAdd={() => void handleAddDish(dish)}
                            onUpdateQuantity={(qty) => void handleUpdateQty(dish.id, qty)}
                            onRemove={() => void handleRemoveItem(dish.id)}
                            onDismissError={() =>
                              setDishErrors((prev) => {
                                const next = { ...prev };
                                delete next[dish.id];
                                return next;
                              })
                            }
                          />
                        ))}
                      </div>
                    </section>
                  ))}
                </div>
              ) : (
                <div className="space-y-3">
                  {menu.items.map((dish) => (
                    <DishCard
                      key={dish.id}
                      dish={dish}
                      quantityInCart={quantitiesByDish[dish.id] ?? 0}
                      restaurantIsOpen={restaurant?.is_open ?? menu.restaurant_is_open}
                      isUpdating={mutatingDishId === dish.id}
                      itemError={dishErrors[dish.id] ?? null}
                      onAdd={() => void handleAddDish(dish)}
                      onUpdateQuantity={(qty) => void handleUpdateQty(dish.id, qty)}
                      onRemove={() => void handleRemoveItem(dish.id)}
                      onDismissError={() =>
                        setDishErrors((prev) => {
                          const next = { ...prev };
                          delete next[dish.id];
                          return next;
                        })
                      }
                    />
                  ))}
                </div>
              )}

              <Pagination
                pagination={menu.pagination}
                onPageChange={handlePageChange}
                disabled={menuLoading}
              />
            </>
          )}

          {!menuLoading &&
            authStatus !== "loading" &&
            !menuError &&
            menu &&
            menu.items.length === 0 && (
              <Card className="p-8 sm:p-10 text-center space-y-3">
                <h2 className="font-display text-lg font-semibold text-charcoal">
                  No dishes match these filters
                </h2>
                <p className="text-sm text-charcoal-muted leading-relaxed max-w-md mx-auto">
                  {hasFilters
                    ? "Try loosening your menu filters, or check your saved dietary and allergen settings on your profile."
                    : "Your saved profile restrictions may exclude all items at this restaurant."}
                </p>
                <div className="flex flex-wrap items-center justify-center gap-2.5 pt-1">
                  {hasFilters && (
                    <Button variant="secondary" onClick={handleResetFilters}>
                      Reset menu filters
                    </Button>
                  )}
                  {authStatus === "authenticated" && (
                    <Link
                      href="/profile"
                      className="inline-flex h-10 items-center justify-center rounded-xl border border-border-strong bg-surface px-4 text-sm font-medium text-charcoal hover:bg-ivory-deep/70"
                    >
                      View profile rules
                    </Link>
                  )}
                </div>
              </Card>
            )}

          {menu?.data_disclaimer && (
            <p className="text-xs text-charcoal-subtle leading-relaxed border-t border-border/60 pt-4">
              {menu.data_disclaimer}
            </p>
          )}
        </div>

        {/* Sticky cart rail (desktop) + bottom bar (mobile) */}
        <div className="lg:col-span-4 min-w-0">
          <CartSummaryBar
            onUpdateQty={(dishId, qty) => void handleUpdateQty(dishId, qty)}
            onRemove={(dishId) => void handleRemoveItem(dishId)}
            onClear={() => void handleClearCart()}
            mutatingDishId={mutatingDishId}
            clearing={clearingCart}
          />
        </div>
      </div>

      <CrossRestaurantModal
        open={conflictDish !== null}
        currentRestaurantName={cart?.restaurant_name ?? null}
        currentRestaurantId={conflictDish?.currentRestaurantId ?? cart?.restaurant_id ?? null}
        requestedRestaurantName={restaurant?.name ?? menu?.restaurant_name ?? restaurantId}
        requestedDishName={conflictDish?.dish.name ?? "this dish"}
        loading={conflictLoading}
        error={conflictError}
        onKeepCurrent={() => {
          if (conflictLoading) return;
          setConflictDish(null);
          setConflictError(null);
        }}
        onConfirmSwitch={() => void handleConfirmSwitch()}
      />
    </div>
  );
}
