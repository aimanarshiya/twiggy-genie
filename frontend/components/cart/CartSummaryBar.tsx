"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { useCart } from "@/components/cart/CartProvider";
import { useAuth } from "@/components/auth/AuthProvider";
import { MAX_CART_ITEM_QUANTITY } from "@/lib/catalog/constants";
import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { Spinner } from "@/components/ui/Spinner";
import { OrderPreviewModal } from "./OrderPreviewModal";

function CartPanelContent({
  onUpdateQty,
  onRemove,
  onClear,
  onPreviewOrder,
  mutatingDishId,
  clearing,
}: {
  onUpdateQty: (dishId: string, qty: number) => void;
  onRemove: (dishId: string) => void;
  onClear: () => void;
  onPreviewOrder: () => void;
  mutatingDishId: string | null;
  clearing: boolean;
}) {
  const { status: authStatus } = useAuth();
  const { status, cart, error, itemCount, isMutating, refreshCart } = useCart();
  const [confirmClear, setConfirmClear] = useState(false);

  if (authStatus !== "authenticated") {
    return (
      <div className="space-y-3 text-sm text-charcoal-muted">
        <p>Sign in with your email magic link to save items to your cart.</p>
        <Link
          href="/login"
          className="inline-flex h-10 w-full items-center justify-center rounded-xl bg-accent px-4 text-sm font-medium text-white shadow-[var(--shadow-button)] transition-colors hover:bg-accent-hover"
        >
          Sign in to add items
        </Link>
      </div>
    );
  }

  if (status === "loading" && !cart) {
    return (
      <div className="py-6 flex items-center justify-center">
        <Spinner size="sm" className="text-accent" label="Loading cart…" />
      </div>
    );
  }

  if (status === "error" && !cart) {
    return (
      <Alert variant="error" requestId={error?.requestId ?? null}>
        <div className="space-y-2">
          <p>{error?.userMessage || "Could not load your cart."}</p>
          <Button size="sm" variant="secondary" onClick={() => void refreshCart()}>
            Retry
          </Button>
        </div>
      </Alert>
    );
  }

  if (!cart || cart.status === "empty" || cart.items.length === 0) {
    return (
      <div className="py-4 space-y-1.5 text-center">
        <p className="text-sm font-medium text-charcoal">Your cart is empty</p>
        <p className="text-xs text-charcoal-subtle">
          Add dishes from this menu to build your single-restaurant cart.
        </p>
      </div>
    );
  }

  const restaurantClosed = cart.restaurant_is_open === false;

  return (
    <div className="space-y-4 min-w-0">
      {cart.restaurant_id && (
        <div className="flex items-start justify-between gap-2 pb-3 border-b border-border/70 min-w-0">
          <div className="min-w-0">
            <p className="text-[11px] font-medium uppercase tracking-[0.06em] text-charcoal-subtle">
              Ordering from
            </p>
            <Link
              href={`/restaurants/${encodeURIComponent(cart.restaurant_id)}`}
              className="font-display text-sm font-semibold text-charcoal hover:text-accent transition-colors truncate block"
            >
              {cart.restaurant_name || cart.restaurant_id}
            </Link>
          </div>
          <span className="text-xs text-charcoal-subtle shrink-0 tabular-nums">
            {itemCount} {itemCount === 1 ? "item" : "items"}
          </span>
        </div>
      )}

      {/* Items */}
      <ul className="divide-y divide-border/60 max-h-[40vh] lg:max-h-[300px] overflow-y-auto overflow-x-hidden pr-0.5">
        {cart.items.map((item) => {
          const busy = mutatingDishId === item.dish_id || clearing;
          return (
            <li key={item.dish_id} className="py-3 first:pt-0 space-y-2 min-w-0">
              <div className="flex items-start justify-between gap-3 min-w-0">
                <p className="text-sm font-medium text-charcoal leading-snug min-w-0 break-words [overflow-wrap:anywhere]">
                  {item.dish_name}
                </p>
                <span className="text-sm font-semibold text-charcoal shrink-0 tabular-nums">
                  ₹{item.line_total.amount_inr}
                </span>
              </div>

              <div className="flex items-center justify-between gap-2">
                <div className="inline-flex h-9 lg:h-8 items-center rounded-lg border border-border-strong bg-surface-subtle overflow-hidden">
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() =>
                      item.quantity <= 1
                        ? onRemove(item.dish_id)
                        : onUpdateQty(item.dish_id, item.quantity - 1)
                    }
                    aria-label={
                      item.quantity <= 1
                        ? `Remove ${item.dish_name}`
                        : `Decrease ${item.dish_name}`
                    }
                    className="flex h-full w-9 lg:w-8 items-center justify-center text-sm font-semibold text-charcoal hover:bg-ivory-deep disabled:opacity-40 cursor-pointer"
                  >
                    −
                  </button>
                  <span className="min-w-[2rem] lg:min-w-[1.75rem] text-center text-xs font-semibold text-charcoal tabular-nums">
                    {item.quantity}
                  </span>
                  <button
                    type="button"
                    disabled={busy || restaurantClosed || item.quantity >= MAX_CART_ITEM_QUANTITY}
                    onClick={() => onUpdateQty(item.dish_id, item.quantity + 1)}
                    aria-label={`Increase ${item.dish_name}`}
                    className="flex h-full w-9 lg:w-8 items-center justify-center text-sm font-semibold text-charcoal hover:bg-ivory-deep disabled:opacity-40 cursor-pointer"
                  >
                    +
                  </button>
                </div>

                <button
                  type="button"
                  disabled={busy}
                  onClick={() => onRemove(item.dish_id)}
                  className="h-9 lg:h-8 px-2 text-xs font-medium text-charcoal-subtle hover:text-danger transition-colors cursor-pointer disabled:opacity-40"
                >
                  Remove
                </button>
              </div>

              {item.price_changed && (
                <p className="text-[11px] text-warn break-words">
                  Price updated to ₹{item.current_unit_price.amount_inr} (was ₹
                  {item.unit_price_snapshot.amount_inr}).
                </p>
              )}
            </li>
          );
        })}
      </ul>

      {/* Warnings from backend */}
      {cart.warnings.length > 0 && (
        <Alert variant="warning">
          <ul className="space-y-1 text-xs leading-relaxed">
            {cart.warnings.map((warning, idx) => (
              <li key={idx}>{warning}</li>
            ))}
          </ul>
        </Alert>
      )}

      {/* Subtotal (authoritative backend value) */}
      <div className="pt-3 border-t border-border flex items-baseline justify-between gap-3">
        <div className="min-w-0">
          <p className="text-sm font-semibold text-charcoal">Subtotal</p>
          <p className="text-[11px] text-charcoal-subtle">
            Server-calculated · excludes taxes/fees
          </p>
        </div>
        <span className="font-display text-lg font-bold text-charcoal tabular-nums shrink-0">
          ₹{cart.subtotal.amount_inr}
        </span>
      </div>

      {/* Explicit preview & confirmation action */}
      <div className="space-y-2 pt-1">
        <Button
          variant="primary"
          size="md"
          fullWidth
          disabled={isMutating || restaurantClosed}
          onClick={onPreviewOrder}
        >
          {restaurantClosed ? "Restaurant closed (dataset)" : "Preview order"}
        </Button>

        {confirmClear ? (
          <div className="rounded-xl border border-danger-border bg-danger-soft p-3 space-y-2.5">
            <p className="text-xs font-medium text-danger">
              Remove all items from your cart?
            </p>
            <div className="flex gap-2">
              <Button
                variant="secondary"
                size="sm"
                fullWidth
                disabled={clearing}
                onClick={() => setConfirmClear(false)}
              >
                Cancel
              </Button>
              <Button
                variant="danger"
                size="sm"
                fullWidth
                loading={clearing}
                onClick={() => {
                  onClear();
                  setConfirmClear(false);
                }}
              >
                Clear cart
              </Button>
            </div>
          </div>
        ) : (
          <Button
            variant="ghost"
            size="sm"
            fullWidth
            disabled={isMutating}
            onClick={() => setConfirmClear(true)}
            className="text-charcoal-subtle hover:text-danger"
          >
            Clear cart
          </Button>
        )}
      </div>

      <p className="text-[11px] text-center text-charcoal-subtle leading-relaxed">
        Preview validates dietary, allergen, budget, and explicit confirmation rules before
        any order is placed.
      </p>
    </div>
  );
}

export function CartSummaryBar({
  onUpdateQty,
  onRemove,
  onClear,
  mutatingDishId,
  clearing,
}: {
  onUpdateQty: (dishId: string, qty: number) => void;
  onRemove: (dishId: string) => void;
  onClear: () => void;
  mutatingDishId: string | null;
  clearing: boolean;
}) {
  const { cart, itemCount } = useCart();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [previewOpen, setPreviewOpen] = useState(false);

  // Close mobile drawer on Escape and prevent background scrolling while open
  useEffect(() => {
    if (!mobileOpen) return;

    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";

    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        setMobileOpen(false);
      }
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => {
      document.body.style.overflow = prevOverflow;
      window.removeEventListener("keydown", handleKeyDown);
    };
  }, [mobileOpen]);

  return (
    <>
      {/* Desktop sticky sidebar */}
      <aside aria-label="Cart summary" className="hidden lg:block lg:sticky lg:top-24 min-w-0">
        <Card className="p-5 space-y-4 min-w-0">
          <h2 className="font-display text-base font-semibold tracking-[-0.015em] text-charcoal">
            Your cart
          </h2>
          <CartPanelContent
            onUpdateQty={onUpdateQty}
            onRemove={onRemove}
            onClear={onClear}
            onPreviewOrder={() => setPreviewOpen(true)}
            mutatingDishId={mutatingDishId}
            clearing={clearing}
          />
        </Card>
      </aside>

      {/* Mobile fixed bottom bar + expandable drawer */}
      <div className="lg:hidden">
        {mobileOpen && (
          <div
            className="fixed inset-0 z-40 bg-charcoal/45 backdrop-blur-[2px]"
            onClick={() => setMobileOpen(false)}
            aria-hidden="true"
          />
        )}

        <div
          className={[
            "fixed inset-x-0 bottom-0 z-50 border-t border-border bg-surface shadow-[0_-10px_32px_-12px_rgba(31,29,27,0.22)]",
            "pb-[env(safe-area-inset-bottom)]",
            mobileOpen ? "rounded-t-2xl" : "",
          ]
            .filter(Boolean)
            .join(" ")}
        >
          {mobileOpen && (
            <div
              role="dialog"
              aria-modal="true"
              aria-label="Cart drawer"
              className="max-h-[75dvh] overflow-y-auto overflow-x-hidden px-4 pt-2.5 pb-4 border-b border-border/70"
            >
              <div className="mx-auto mb-3 h-1 w-10 rounded-full bg-border-strong/80" aria-hidden="true" />
              <div className="flex items-center justify-between gap-2 mb-3">
                <h2 className="font-display text-base font-semibold text-charcoal">
                  Your cart
                </h2>
                <button
                  type="button"
                  onClick={() => setMobileOpen(false)}
                  aria-label="Close cart summary"
                  className="inline-flex h-9 w-9 items-center justify-center rounded-xl text-charcoal-muted hover:bg-ivory-deep cursor-pointer"
                >
                  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" className="h-4 w-4" aria-hidden="true">
                    <path d="M6 6l12 12M18 6L6 18" />
                  </svg>
                </button>
              </div>
              <CartPanelContent
                onUpdateQty={onUpdateQty}
                onRemove={onRemove}
                onClear={onClear}
                onPreviewOrder={() => {
                  setMobileOpen(false);
                  setPreviewOpen(true);
                }}
                mutatingDishId={mutatingDishId}
                clearing={clearing}
              />
            </div>
          )}

          <button
            type="button"
            onClick={() => setMobileOpen((prev) => !prev)}
            aria-expanded={mobileOpen}
            className="flex min-h-[60px] w-full items-center justify-between gap-3 px-4 py-3 text-left cursor-pointer"
          >
            <div className="min-w-0 flex-1">
              <p className="text-sm font-semibold text-charcoal truncate">
                {itemCount > 0
                  ? `${itemCount} ${itemCount === 1 ? "item" : "items"} in cart`
                  : "Your cart is empty"}
              </p>
              {cart?.restaurant_name && itemCount > 0 ? (
                <p className="text-xs text-charcoal-subtle truncate">
                  {cart.restaurant_name}
                </p>
              ) : (
                <p className="text-xs text-charcoal-subtle truncate">
                  Tap to open cart summary
                </p>
              )}
            </div>
            <div className="flex items-center gap-2.5 shrink-0">
              {itemCount > 0 && cart && (
                <span className="font-display text-sm font-bold text-charcoal tabular-nums">
                  ₹{cart.subtotal.amount_inr}
                </span>
              )}
              <span className="inline-flex h-9 items-center rounded-xl bg-accent px-3.5 text-xs font-semibold text-white whitespace-nowrap shadow-[var(--shadow-button)]">
                {mobileOpen ? "Hide" : "View cart"}
              </span>
            </div>
          </button>
        </div>
      </div>

      <OrderPreviewModal open={previewOpen} onClose={() => setPreviewOpen(false)} />
    </>
  );
}
