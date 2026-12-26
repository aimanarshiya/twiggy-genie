"use client";

import type { DishOut } from "@/lib/api/types";
import {
  MAX_CART_ITEM_QUANTITY,
  formatAllergenLabel,
  getAllergenStatusMeta,
} from "@/lib/catalog/constants";
import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";

function DietarySymbol({ vegType }: { vegType: string }) {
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
      className={`inline-flex h-4 w-4 shrink-0 items-center justify-center rounded-[4px] border ${borderClass}`}
    >
      <span className={`h-2 w-2 rounded-full ${dotClass}`} />
    </span>
  );
}

function SpiceMeter({ level }: { level: number }) {
  const clamped = Math.max(0, Math.min(5, level));
  return (
    <span
      className="inline-flex items-center gap-1 text-xs text-charcoal-muted whitespace-nowrap"
      aria-label={`Spice level ${clamped} out of 5`}
    >
      <span className="inline-flex gap-0.5" aria-hidden="true">
        {[1, 2, 3, 4, 5].map((pip) => (
          <span
            key={pip}
            className={`h-1.5 w-1.5 rounded-full ${
              pip <= clamped ? "bg-accent" : "bg-border-strong/70"
            }`}
          />
        ))}
      </span>
      <span className="tabular-nums">Spice {clamped}/5</span>
    </span>
  );
}

export function DishCard({
  dish,
  quantityInCart,
  restaurantIsOpen,
  isUpdating,
  itemError,
  onAdd,
  onUpdateQuantity,
  onRemove,
  onDismissError,
}: {
  dish: DishOut;
  quantityInCart: number;
  restaurantIsOpen: boolean;
  isUpdating: boolean;
  itemError?: { message: string; requestId: string | null } | null;
  onAdd: () => void;
  onUpdateQuantity: (nextQty: number) => void;
  onRemove: () => void;
  onDismissError: () => void;
}) {
  const allergenMeta = getAllergenStatusMeta(dish.allergen_data_status);

  return (
    <Card className="min-w-0 p-4 sm:p-5 space-y-3 transition-colors hover:border-border-strong overflow-hidden">
      <div className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-3.5 sm:gap-4 min-w-0">
        <div className="min-w-0 flex-1 space-y-2">
          {/* Top badges: dietary symbol + veg label + Jain + rating */}
          <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
            <DietarySymbol vegType={dish.veg_type} />
            <span className="text-[11px] font-medium uppercase tracking-[0.06em] text-charcoal-subtle">
              {dish.veg_type === "veg"
                ? "Veg"
                : dish.veg_type === "egg"
                  ? "Egg"
                  : dish.veg_type === "nonveg"
                    ? "Non-veg"
                    : dish.veg_type}
            </span>
            {dish.jain_friendly && (
              <span className="inline-flex items-center rounded-full border border-diet-green-border bg-diet-green-soft px-2 py-0.5 text-[11px] font-medium text-diet-green">
                Jain-friendly
              </span>
            )}
            <span
              aria-label={`Rated ${dish.rating.toFixed(1)} out of 5`}
              className="inline-flex items-center gap-0.5 text-xs font-medium text-charcoal-muted"
            >
              <svg
                viewBox="0 0 20 20"
                fill="currentColor"
                className="h-3.5 w-3.5 text-accent"
                aria-hidden="true"
              >
                <path d="M9.049 2.927c.3-.921 1.603-.921 1.902 0l1.286 3.957a1 1 0 00.95.69h4.162c.969 0 1.371 1.24.588 1.81l-3.368 2.448a1 1 0 00-.364 1.118l1.287 3.957c.3.921-.755 1.688-1.54 1.118l-3.368-2.448a1 1 0 00-1.175 0l-3.368 2.448c-.784.57-1.838-.197-1.539-1.118l1.286-3.957a1 1 0 00-.364-1.118L2.063 9.384c-.783-.57-.38-1.81.588-1.81h4.162a1 1 0 00.95-.69l1.286-3.957z" />
              </svg>
              {dish.rating.toFixed(1)}
            </span>
          </div>

          {/* Dish name (strictly escaped plain text with hard wrap for untrusted long strings) */}
          <h3 className="font-display text-base sm:text-[17px] font-semibold tracking-[-0.015em] text-charcoal leading-snug break-words [overflow-wrap:anywhere]">
            {dish.name}
          </h3>

          {/* Price + spice + prep */}
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <span className="font-display text-[15px] font-semibold text-charcoal tabular-nums">
              ₹{dish.price.amount_inr}
            </span>
            <SpiceMeter level={dish.spice_level} />
            <span
              title={dish.prep_minutes_note}
              className="text-xs text-charcoal-muted"
            >
              ~{dish.prep_minutes} min prep (dataset)
            </span>
          </div>

          {/* Allergen metadata & warnings */}
          <div className="flex flex-wrap items-center gap-1.5 pt-0.5 min-w-0">
            {dish.allergen_data_status === "declared" ? (
              <>
                <span className="text-[11px] font-medium text-charcoal-subtle mr-0.5">
                  Allergens:
                </span>
                {dish.allergens.map((token) => (
                  <span
                    key={token}
                    className="inline-flex items-center rounded-full border border-border-strong bg-surface-subtle px-2 py-0.5 text-[11px] font-medium text-charcoal break-words"
                  >
                    {formatAllergenLabel(token)}
                  </span>
                ))}
              </>
            ) : (
              <span
                className={[
                  "inline-flex max-w-full items-center rounded-full border px-2.5 py-0.5 text-[11px] font-medium leading-tight",
                  allergenMeta.tone === "unverified"
                    ? "border-warn-border bg-warn-soft text-warn"
                    : "border-danger-border bg-danger-soft text-danger",
                ].join(" ")}
              >
                {allergenMeta.label}
              </span>
            )}
          </div>

          {dish.allergen_warnings.length > 0 && (
            <ul className="space-y-0.5 text-[11px] text-charcoal-subtle leading-relaxed break-words">
              {dish.allergen_warnings.map((warning, idx) => (
                <li key={idx}>{warning}</li>
              ))}
            </ul>
          )}

          {dish.prompt_injection_detected && (
            <p className="rounded-lg border border-warn-border bg-warn-soft px-2.5 py-1.5 text-[11px] font-medium text-warn break-words">
              Dish name flagged by safety scan — displayed as plain text only.
            </p>
          )}
        </div>

        {/* Cart control column (clean full-width action row on mobile, compact right rail on sm+) */}
        <div className="flex items-center justify-between sm:flex-col sm:items-end gap-2 shrink-0 pt-2 sm:pt-0 border-t border-border/60 sm:border-t-0">
          <span className="font-mono text-[11px] text-charcoal-subtle/80 sm:order-2 sm:text-[10px]">
            {dish.id}
          </span>
          {quantityInCart > 0 ? (
            <div
              role="group"
              aria-label={`Quantity controls for ${dish.name}`}
              className="inline-flex h-10 sm:h-9 items-center rounded-xl border border-accent bg-accent-soft/60 overflow-hidden sm:order-1"
            >
              <button
                type="button"
                disabled={isUpdating}
                onClick={() =>
                  quantityInCart <= 1 ? onRemove() : onUpdateQuantity(quantityInCart - 1)
                }
                aria-label={
                  quantityInCart <= 1
                    ? `Remove ${dish.name} from cart`
                    : `Decrease quantity of ${dish.name}`
                }
                className="flex h-full w-10 sm:w-9 items-center justify-center text-accent-hover text-base font-semibold transition-colors hover:bg-accent/15 disabled:opacity-50 cursor-pointer disabled:cursor-not-allowed"
              >
                −
              </button>
              <span
                aria-live="polite"
                className="min-w-[2.25rem] sm:min-w-[2rem] text-center text-sm font-semibold text-charcoal tabular-nums"
              >
                {quantityInCart}
              </span>
              <button
                type="button"
                disabled={isUpdating || !restaurantIsOpen || quantityInCart >= MAX_CART_ITEM_QUANTITY}
                onClick={() => onUpdateQuantity(quantityInCart + 1)}
                aria-label={`Increase quantity of ${dish.name}`}
                className="flex h-full w-10 sm:w-9 items-center justify-center text-accent-hover text-base font-semibold transition-colors hover:bg-accent/15 disabled:opacity-40 cursor-pointer disabled:cursor-not-allowed"
              >
                +
              </button>
            </div>
          ) : (
            <Button
              size="sm"
              variant={restaurantIsOpen ? "primary" : "secondary"}
              disabled={!restaurantIsOpen}
              loading={isUpdating}
              onClick={onAdd}
              className="h-10 sm:h-9 min-w-[84px] sm:order-1"
            >
              {restaurantIsOpen ? "Add" : "Closed"}
            </Button>
          )}
        </div>
      </div>

      {itemError && (
        <Alert variant="error" requestId={itemError.requestId}>
          <div className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-2">
            <span>{itemError.message}</span>
            <button
              type="button"
              onClick={onDismissError}
              className="self-start text-xs underline underline-offset-2 shrink-0 cursor-pointer"
            >
              Dismiss
            </button>
          </div>
        </Alert>
      )}
    </Card>
  );
}

export function DishCardSkeleton() {
  return (
    <Card className="min-w-0 p-4 sm:p-5 overflow-hidden">
      <div className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-4">
        <div className="flex-1 min-w-0 space-y-2.5">
          <div className="flex gap-2">
            <div className="h-4 w-4 rounded bg-ivory-deep/80 animate-pulse" />
            <div className="h-4 w-16 rounded bg-ivory-deep/80 animate-pulse" />
          </div>
          <div className="h-5 w-3/4 sm:w-1/2 rounded-md bg-ivory-deep/85 animate-pulse" />
          <div className="h-4 w-2/3 rounded-md bg-ivory-deep/70 animate-pulse" />
          <div className="h-5 w-40 rounded-full bg-ivory-deep/60 animate-pulse" />
        </div>
        <div className="h-10 sm:h-9 w-24 sm:w-20 self-end sm:self-auto rounded-xl bg-ivory-deep/80 animate-pulse shrink-0" />
      </div>
    </Card>
  );
}
