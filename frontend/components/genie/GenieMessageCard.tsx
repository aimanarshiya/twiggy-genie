"use client";

import { useState } from "react";
import Link from "next/link";
import { useCart } from "@/components/cart/CartProvider";
import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import { getCrossRestaurantConflict, isApiError } from "@/lib/api/errors";
import type {
  DishOut,
  GeniePendingAction,
  GenieToolExecutionSummary,
  OrderOut,
  OrderPreviewResponse,
  RestaurantOut,
} from "@/lib/api/types";
import {
  formatAllergenLabel,
  formatPriceBand,
  getAllergenStatusMeta,
} from "@/lib/catalog/constants";
import { GeniePendingActionCard } from "./GeniePendingActionCard";

export interface GenieRenderMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  deduplicated?: boolean;
  restaurants?: RestaurantOut[];
  dishes?: DishOut[];
  order_preview?: OrderPreviewResponse | null;
  orders?: OrderOut[];
  tool_calls?: GenieToolExecutionSummary[];
  pending_actions?: GeniePendingAction[];
  warnings?: string[];
  prompt_injection_detected?: boolean;
  model?: string | null;
  created_at?: string;
}

function DietaryDot({ vegType }: { vegType: string }) {
  const isVeg = vegType === "veg";
  const isEgg = vegType === "egg";
  const borderClass = isVeg
    ? "border-diet-green"
    : isEgg
      ? "border-warn"
      : "border-charcoal-subtle";
  const dotClass = isVeg
    ? "bg-diet-green"
    : isEgg
      ? "bg-warn"
      : "bg-charcoal-subtle";
  const label = isVeg ? "Vegetarian" : isEgg ? "Contains egg" : "Non-vegetarian";
  return (
    <span
      title={label}
      aria-label={label}
      className={`inline-flex h-3.5 w-3.5 shrink-0 items-center justify-center rounded-[3px] border ${borderClass}`}
    >
      <span className={`h-1.5 w-1.5 rounded-full ${dotClass}`} />
    </span>
  );
}

function ToolStatusBadge({ status }: { status: GenieToolExecutionSummary["status"] }) {
  switch (status) {
    case "ok":
      return (
        <span className="rounded-full border border-diet-green-border bg-diet-green-soft px-2 py-0.5 text-[10px] font-semibold uppercase tracking-[0.04em] text-diet-green">
          ok
        </span>
      );
    case "requires_confirmation":
      return (
        <span className="rounded-full border border-accent-border bg-accent-soft px-2 py-0.5 text-[10px] font-semibold uppercase tracking-[0.04em] text-accent-hover">
          confirm
        </span>
      );
    case "skipped_duplicate":
      return (
        <span className="rounded-full border border-border-strong bg-surface-subtle px-2 py-0.5 text-[10px] font-semibold uppercase tracking-[0.04em] text-charcoal-muted">
          deduped
        </span>
      );
    case "blocked":
    case "error":
    default:
      return (
        <span className="rounded-full border border-danger-border bg-danger-soft px-2 py-0.5 text-[10px] font-semibold uppercase tracking-[0.04em] text-danger">
          {status}
        </span>
      );
  }
}

function GenieRestaurantCard({ restaurant }: { restaurant: RestaurantOut }) {
  return (
    <div className="rounded-xl border border-border bg-surface p-3.5 flex flex-col gap-2 min-w-0 hover:border-border-strong transition-colors">
      <div className="flex items-start justify-between gap-2 min-w-0">
        <div className="min-w-0 space-y-0.5">
          <h4 className="font-display text-sm font-semibold text-charcoal leading-snug break-words [overflow-wrap:anywhere]">
            {restaurant.name}
          </h4>
          <p className="text-xs text-charcoal-muted break-words">
            {restaurant.cuisine} · {restaurant.city} · {formatPriceBand(restaurant.price_band)}
          </p>
        </div>
        <span className="inline-flex shrink-0 items-center gap-0.5 rounded-lg border border-border bg-surface-subtle px-1.5 py-0.5 text-xs font-semibold text-charcoal tabular-nums">
          <span className="text-accent" aria-hidden="true">★</span>
          {restaurant.rating.toFixed(1)}
        </span>
      </div>

      {restaurant.description && (
        <p className="text-xs text-charcoal-muted leading-relaxed line-clamp-2 break-words">
          {restaurant.description}
        </p>
      )}

      {restaurant.prompt_injection_detected && (
        <p className="rounded-lg border border-warn-border bg-warn-soft px-2 py-1 text-[11px] font-medium text-warn">
          Listing text flagged by safety scan — shown as plain text only.
        </p>
      )}

      <div className="mt-auto pt-2 border-t border-border/60 flex flex-wrap items-center justify-between gap-2">
        <span
          className={[
            "inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-medium",
            restaurant.is_open
              ? "border-diet-green-border bg-diet-green-soft text-diet-green"
              : "border-border-strong bg-surface-subtle text-charcoal-subtle",
          ].join(" ")}
        >
          <span
            aria-hidden="true"
            className={`h-1.5 w-1.5 rounded-full ${restaurant.is_open ? "bg-diet-green" : "bg-charcoal-subtle"}`}
          />
          {restaurant.is_open ? "Open (dataset)" : "Closed (dataset)"}
        </span>
        <Link
          href={`/restaurants/${encodeURIComponent(restaurant.id)}`}
          className="text-xs font-semibold text-accent hover:text-accent-hover whitespace-nowrap"
        >
          View menu →
        </Link>
      </div>
    </div>
  );
}

function GenieDishCard({ dish }: { dish: DishOut }) {
  const { cart, addItem, isMutating } = useCart();
  const [adding, setAdding] = useState(false);
  const [dishError, setDishError] = useState<{
    message: string;
    requestId: string | null;
    isCrossRestaurant?: boolean;
  } | null>(null);

  const qtyInCart =
    cart?.items.find((item) => item.dish_id === dish.id)?.quantity ?? 0;
  const allergenMeta = getAllergenStatusMeta(dish.allergen_data_status);

  async function handleQuickAdd() {
    setAdding(true);
    setDishError(null);
    try {
      await addItem({
        restaurant_id: dish.restaurant_id,
        dish_id: dish.id,
        quantity: 1,
      });
    } catch (err) {
      const conflict = getCrossRestaurantConflict(err);
      if (conflict) {
        setDishError({
          message:
            "Your cart currently holds items from another restaurant. Open that restaurant or clear your cart explicitly before adding this dish.",
          requestId: isApiError(err) ? err.requestId : null,
          isCrossRestaurant: true,
        });
      } else if (isApiError(err)) {
        setDishError({ message: err.userMessage, requestId: err.requestId });
      } else {
        setDishError({
          message: "Could not add this dish to your cart right now.",
          requestId: null,
        });
      }
    } finally {
      setAdding(false);
    }
  }

  return (
    <div className="rounded-xl border border-border bg-surface p-3.5 space-y-2.5 min-w-0 hover:border-border-strong transition-colors">
      <div className="flex items-start justify-between gap-3 min-w-0">
        <div className="min-w-0 flex-1 space-y-1">
          <div className="flex flex-wrap items-center gap-1.5">
            <DietaryDot vegType={dish.veg_type} />
            <span className="text-[10px] font-semibold uppercase tracking-[0.05em] text-charcoal-subtle">
              {dish.veg_type}
            </span>
            {dish.jain_friendly && (
              <span className="rounded-full border border-diet-green-border bg-diet-green-soft px-1.5 py-0.5 text-[10px] font-medium text-diet-green">
                Jain
              </span>
            )}
            <span className="text-[11px] text-charcoal-muted tabular-nums">
              Spice {dish.spice_level}/5
            </span>
          </div>

          <h4 className="font-display text-sm font-semibold text-charcoal leading-snug break-words [overflow-wrap:anywhere]">
            {dish.name}
          </h4>

          {(dish.restaurant_name || dish.restaurant_cuisine || dish.restaurant_city) && (
            <p className="text-[11px] text-charcoal-muted break-words">
              {[dish.restaurant_name, dish.restaurant_cuisine, dish.restaurant_city]
                .filter(Boolean)
                .join(" · ")}
            </p>
          )}

          <div className="flex flex-wrap items-center gap-x-2.5 gap-y-0.5 text-xs text-charcoal-muted">
            <span className="font-display font-semibold text-charcoal tabular-nums">
              ₹{dish.price.amount_inr}
            </span>
            <span className="tabular-nums">★ {dish.rating.toFixed(1)}</span>
            <span title={dish.prep_minutes_note}>~{dish.prep_minutes}m (dataset)</span>
            {dish.restaurant_is_open === false && (
              <span className="rounded-full border border-border-strong bg-surface-subtle px-1.5 py-0.5 text-[10px] font-medium text-charcoal-subtle">
                Closed (dataset)
              </span>
            )}
          </div>
        </div>

        <Button
          size="sm"
          variant={qtyInCart > 0 ? "secondary" : "primary"}
          loading={adding}
          disabled={isMutating && !adding}
          onClick={handleQuickAdd}
          className="h-9 px-3 shrink-0"
        >
          {qtyInCart > 0 ? `Add (${qtyInCart})` : "Add"}
        </Button>
      </div>

      {/* Honest allergen status */}
      <div className="flex flex-wrap items-center gap-1.5">
        {dish.allergen_data_status === "declared" ? (
          <>
            <span className="text-[11px] text-charcoal-subtle">Allergens:</span>
            {dish.allergens.map((token) => (
              <span
                key={token}
                className="rounded-full border border-border-strong bg-surface-subtle px-2 py-0.5 text-[10px] font-medium text-charcoal"
              >
                {formatAllergenLabel(token)}
              </span>
            ))}
          </>
        ) : (
          <span
            className={[
              "rounded-full border px-2 py-0.5 text-[10px] font-medium",
              allergenMeta.tone === "unverified"
                ? "border-warn-border bg-warn-soft text-warn"
                : "border-danger-border bg-danger-soft text-danger",
            ].join(" ")}
          >
            {allergenMeta.label}
          </span>
        )}
        <Link
          href={`/restaurants/${encodeURIComponent(dish.restaurant_id)}`}
          className="ml-auto text-[11px] font-medium text-accent hover:text-accent-hover whitespace-nowrap"
        >
          Open menu →
        </Link>
      </div>

      {dish.prompt_injection_detected && (
        <p className="rounded-lg border border-warn-border bg-warn-soft px-2 py-1 text-[11px] font-medium text-warn">
          Dish name flagged by safety scan — shown as plain text only.
        </p>
      )}

      {dishError && (
        <Alert variant="error" requestId={dishError.requestId}>
          <div className="space-y-1.5">
            <p className="text-xs">{dishError.message}</p>
            {dishError.isCrossRestaurant && (
              <Link
                href={`/restaurants/${encodeURIComponent(dish.restaurant_id)}`}
                className="inline-block text-xs font-semibold underline underline-offset-2"
              >
                View this restaurant
              </Link>
            )}
          </div>
        </Alert>
      )}
    </div>
  );
}

function GenieOrderPreviewCard({ preview }: { preview: OrderPreviewResponse }) {
  const budgetLabel =
    preview.budget_status === "within_budget"
      ? "Within budget"
      : preview.budget_status === "exceeds_budget"
        ? "Exceeds saved budget"
        : "No budget set";

  return (
    <div className="rounded-xl border border-border-strong bg-surface p-4 space-y-3 min-w-0">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="text-[11px] font-semibold uppercase tracking-[0.06em] text-charcoal-subtle">
            Authoritative order preview
          </p>
          <h4 className="font-display text-sm font-semibold text-charcoal break-words">
            {preview.restaurant_name}
          </h4>
        </div>
        <span className="font-display text-base font-bold text-charcoal tabular-nums">
          ₹{preview.total.amount_inr}
        </span>
      </div>

      <ul className="divide-y divide-border/70 text-xs">
        {preview.items.map((line) => (
          <li
            key={line.dish_id}
            className="flex items-start justify-between gap-3 py-1.5 min-w-0"
          >
            <span className="text-charcoal break-words [overflow-wrap:anywhere]">
              {line.quantity}× {line.dish_name}
            </span>
            <span className="shrink-0 font-medium text-charcoal tabular-nums">
              ₹{line.line_total.amount_inr}
            </span>
          </li>
        ))}
      </ul>

      <div className="flex flex-wrap items-center gap-1.5 pt-1 text-[11px]">
        <span
          className={`rounded-full border px-2 py-0.5 font-medium ${
            preview.dietary_check_passed
              ? "border-diet-green-border bg-diet-green-soft text-diet-green"
              : "border-danger-border bg-danger-soft text-danger"
          }`}
        >
          {preview.dietary_check_passed ? "Dietary check passed" : "Dietary check flagged"}
        </span>
        <span
          className={`rounded-full border px-2 py-0.5 font-medium ${
            preview.allergen_check_passed
              ? "border-diet-green-border bg-diet-green-soft text-diet-green"
              : "border-warn-border bg-warn-soft text-warn"
          }`}
        >
          {preview.allergen_check_passed ? "Allergen check passed" : "Allergen warning"}
        </span>
        <span
          className={`rounded-full border px-2 py-0.5 font-medium ${
            preview.budget_status === "exceeds_budget"
              ? "border-warn-border bg-warn-soft text-warn"
              : "border-border-strong bg-surface-subtle text-charcoal-muted"
          }`}
        >
          {budgetLabel}
        </span>
      </div>
    </div>
  );
}

function GenieOrderStatusCard({ order }: { order: OrderOut }) {
  return (
    <div className="rounded-xl border border-border bg-surface p-3.5 space-y-2 min-w-0">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="min-w-0">
          <p className="font-display text-sm font-semibold text-charcoal break-words">
            {order.restaurant_name || order.restaurant_id}
          </p>
          <p className="font-mono text-[11px] text-charcoal-subtle">
            Order #{order.id.slice(0, 8)}
          </p>
        </div>
        <div className="text-right shrink-0">
          <span className="inline-flex items-center rounded-full border border-border-strong bg-surface-subtle px-2 py-0.5 text-[11px] font-medium capitalize text-charcoal">
            {order.status.replaceAll("_", " ")}
          </span>
          <p className="mt-1 font-display text-sm font-semibold text-charcoal tabular-nums">
            ₹{order.total.amount_inr}
          </p>
        </div>
      </div>

      {order.items.length > 0 && (
        <ul className="text-xs text-charcoal-muted space-y-0.5">
          {order.items.map((item) => (
            <li key={`${order.id}-${item.dish_id}`} className="break-words">
              {item.quantity}× {item.dish_name_snapshot} — ₹{item.line_total.amount_inr}
            </li>
          ))}
        </ul>
      )}

      <p className="rounded-lg bg-surface-subtle border border-border/70 px-2.5 py-1.5 text-[11px] text-charcoal-subtle leading-relaxed">
        {order.tracking_note}
      </p>
    </div>
  );
}

export function GenieMessageCard({
  message,
  onOrderCompleted,
}: {
  message: GenieRenderMessage;
  onOrderCompleted?: (order: OrderOut) => void;
}) {
  const [toolsExpanded, setToolsExpanded] = useState(false);

  if (message.role === "user") {
    return (
      <div className="flex justify-end">
        <div className="max-w-[88%] sm:max-w-[76%] rounded-2xl rounded-br-md bg-charcoal px-4 py-3 text-sm leading-relaxed text-ivory whitespace-pre-wrap break-words [overflow-wrap:anywhere] shadow-xs">
          {message.content}
        </div>
      </div>
    );
  }

  const restaurants = message.restaurants ?? [];
  const dishes = message.dishes ?? [];
  const orders = message.orders ?? [];
  const toolCalls = message.tool_calls ?? [];
  const pendingActions = message.pending_actions ?? [];
  const warnings = message.warnings ?? [];

  return (
    <div className="flex justify-start min-w-0">
      <div className="w-full max-w-full lg:max-w-[92%] space-y-3 min-w-0">
        {/* Main assistant bubble */}
        <div className="surface-card rounded-2xl rounded-bl-md p-4 sm:p-5 space-y-3 min-w-0">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <span
                aria-hidden="true"
                className="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-lg bg-accent-soft border border-accent-border text-[11px] font-bold text-accent"
              >
                G
              </span>
              <span className="font-display text-xs font-semibold text-charcoal">
                Twiggy Genie
              </span>
              {message.deduplicated && (
                <span className="rounded-full border border-border-strong bg-surface-subtle px-2 py-0.5 text-[10px] font-medium text-charcoal-subtle">
                  Recovered response
                </span>
              )}
            </div>
            {message.model && (
              <span className="font-mono text-[10px] text-charcoal-subtle">
                {message.model}
              </span>
            )}
          </div>

          {message.prompt_injection_detected && (
            <Alert variant="warning" title="Safety notice">
              Instruction-like text was detected in external restaurant or dish data and
              treated strictly as untrusted data. No unauthorized actions were taken.
            </Alert>
          )}

          {/* Escaped plain-text rendering — zero dangerouslySetInnerHTML */}
          <div className="text-sm leading-relaxed text-charcoal whitespace-pre-wrap break-words [overflow-wrap:anywhere]">
            {message.content}
          </div>

          {warnings.length > 0 && (
            <div className="rounded-xl border border-warn-border bg-warn-soft/75 px-3 py-2.5 space-y-1">
              <p className="text-[11px] font-semibold text-warn">Data &amp; safety notes</p>
              <ul className="list-disc pl-4 space-y-0.5 text-[11px] text-charcoal-muted leading-relaxed break-words">
                {warnings.map((warning, idx) => (
                  <li key={idx}>{warning}</li>
                ))}
              </ul>
            </div>
          )}

          {/* Collapsible real tool execution log */}
          {toolCalls.length > 0 && (
            <div className="pt-1 border-t border-border/60">
              <button
                type="button"
                aria-expanded={toolsExpanded}
                onClick={() => setToolsExpanded((prev) => !prev)}
                className="inline-flex items-center gap-1.5 text-[11px] font-medium text-charcoal-subtle hover:text-charcoal cursor-pointer"
              >
                <span>
                  {toolsExpanded ? "Hide" : "Show"} {toolCalls.length} verified tool{" "}
                  {toolCalls.length === 1 ? "call" : "calls"}
                </span>
                <span aria-hidden="true">{toolsExpanded ? "▴" : "▾"}</span>
              </button>

              {toolsExpanded && (
                <ul className="mt-2 space-y-1.5">
                  {toolCalls.map((tc, idx) => (
                    <li
                      key={`${tc.tool_name}-${idx}`}
                      className="rounded-lg border border-border bg-surface-subtle px-2.5 py-2 text-[11px] space-y-0.5 min-w-0"
                    >
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="font-mono font-semibold text-charcoal break-all">
                          {tc.tool_name}
                        </span>
                        <ToolStatusBadge status={tc.status} />
                        {typeof tc.duration_ms === "number" && (
                          <span className="ml-auto text-charcoal-subtle tabular-nums">
                            {Math.round(tc.duration_ms)} ms
                          </span>
                        )}
                      </div>
                      <p className="text-charcoal-muted break-words">{tc.summary}</p>
                      {tc.error_code && (
                        <p className="font-mono text-[10px] text-danger">
                          Code: {tc.error_code}
                        </p>
                      )}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </div>

        {/* Grounded restaurant cards */}
        {restaurants.length > 0 && (
          <div className="space-y-2">
            <p className="text-[11px] font-semibold uppercase tracking-[0.06em] text-charcoal-subtle px-1">
              Restaurants ({restaurants.length})
            </p>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
              {restaurants.map((restaurant) => (
                <GenieRestaurantCard key={restaurant.id} restaurant={restaurant} />
              ))}
            </div>
          </div>
        )}

        {/* Grounded dish cards */}
        {dishes.length > 0 && (
          <div className="space-y-2">
            <p className="text-[11px] font-semibold uppercase tracking-[0.06em] text-charcoal-subtle px-1">
              Dishes ({dishes.length})
            </p>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
              {dishes.map((dish) => (
                <GenieDishCard key={dish.id} dish={dish} />
              ))}
            </div>
          </div>
        )}

        {/* Authoritative order preview */}
        {message.order_preview && (
          <GenieOrderPreviewCard preview={message.order_preview} />
        )}

        {/* Order status cards */}
        {orders.length > 0 && (
          <div className="space-y-2">
            <p className="text-[11px] font-semibold uppercase tracking-[0.06em] text-charcoal-subtle px-1">
              Orders ({orders.length})
            </p>
            <div className="space-y-2">
              {orders.map((order) => (
                <GenieOrderStatusCard key={order.id} order={order} />
              ))}
            </div>
          </div>
        )}

        {/* Explicit customer confirmation cards */}
        {pendingActions.length > 0 && (
          <div className="space-y-2.5">
            {pendingActions.map((action, idx) => (
              <GeniePendingActionCard
                key={`${action.action_type}-${idx}`}
                action={action}
                onOrderCompleted={onOrderCompleted}
              />
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
