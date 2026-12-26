"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { useAuth } from "@/components/auth/AuthProvider";
import { useCart } from "@/components/cart/CartProvider";
import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import { isApiError } from "@/lib/api/errors";
import { cancelOrder, placeOrder } from "@/lib/api/orders";
import type { GeniePendingAction, OrderOut } from "@/lib/api/types";

function readString(payload: Record<string, unknown>, key: string): string | null {
  const val = payload[key];
  return typeof val === "string" && val.trim() ? val.trim() : null;
}

function readPositiveInt(payload: Record<string, unknown>, key: string): number {
  const val = payload[key];
  if (typeof val === "number" && Number.isInteger(val) && val > 0) {
    return val;
  }
  return 1;
}

function formatExpiry(iso: string | null): { label: string; expired: boolean } | null {
  if (!iso) return null;
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return null;
  const expired = date.getTime() <= Date.now();
  return {
    expired,
    label: date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }),
  };
}

function generateIdempotencyKey(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `tg-${Date.now()}-${Math.random().toString(36).slice(2, 12)}`;
}

export function GeniePendingActionCard({
  action,
  onOrderCompleted,
  onActionSettled,
}: {
  action: GeniePendingAction;
  onOrderCompleted?: (order: OrderOut) => void;
  onActionSettled?: () => void;
}) {
  const { getAccessToken } = useAuth();
  const { clearCart, addItem, refreshCart } = useCart();

  const [reconfirmed, setReconfirmed] = useState(false);
  const [cancelReason, setCancelReason] = useState(
    () => readString(action.payload, "reason") || "",
  );
  const [submitting, setSubmitting] = useState(false);
  const [dismissed, setDismissed] = useState(false);
  const [completedMessage, setCompletedMessage] = useState<string | null>(null);
  const [completedOrder, setCompletedOrder] = useState<OrderOut | null>(null);
  const [error, setError] = useState<{ message: string; requestId: string | null } | null>(null);

  // Stable key per pending action instance so retries never duplicate orders.
  const idempotencyKey = useMemo(() => generateIdempotencyKey(), []);

  if (dismissed) {
    return (
      <div className="rounded-xl border border-border bg-surface-subtle px-3.5 py-2.5 text-xs text-charcoal-subtle">
        Action dismissed: {action.title}. Nothing was changed.
      </div>
    );
  }

  if (completedMessage) {
    return (
      <div className="space-y-2.5">
        <Alert variant="success" title="Confirmed">
          <p>{completedMessage}</p>
        </Alert>
        {completedOrder && (
          <div className="rounded-xl border border-diet-green-border bg-surface p-3.5 text-xs space-y-1.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="font-semibold text-charcoal">
                Order #{completedOrder.id.slice(0, 8)}
              </span>
              <span className="inline-flex items-center rounded-full border border-diet-green-border bg-diet-green-soft px-2 py-0.5 text-[11px] font-medium capitalize text-diet-green">
                {completedOrder.status.replaceAll("_", " ")}
              </span>
            </div>
            <p className="text-charcoal-muted">
              Total:{" "}
              <span className="font-semibold text-charcoal tabular-nums">
                ₹{completedOrder.total.amount_inr}
              </span>
            </p>
            <p className="text-[11px] text-charcoal-subtle leading-relaxed">
              {completedOrder.tracking_note}
            </p>
            <Link
              href="/orders"
              className="inline-block text-xs font-semibold text-accent hover:text-accent-hover underline underline-offset-2 pt-0.5"
            >
              View in order history →
            </Link>
          </div>
        )}
      </div>
    );
  }

  if (action.action_type === "confirm_place_order") {
    const confirmationId = readString(action.payload, "confirmation_id");
    const previewHash = readString(action.payload, "preview_hash");
    const restaurantId = readString(action.payload, "restaurant_id");
    const totalInr = readString(action.payload, "total_inr");
    const expiresAt = readString(action.payload, "expires_at");
    const expiry = formatExpiry(expiresAt);
    const isExpired = Boolean(expiry?.expired);
    const needsThresholdCheck = action.requires_reconfirmation_above_threshold;
    const canSubmit =
      Boolean(confirmationId && previewHash)
      && !isExpired
      && (!needsThresholdCheck || reconfirmed);

    async function handlePlaceOrder() {
      if (!confirmationId || !previewHash) return;
      setSubmitting(true);
      setError(null);
      try {
        const order = await placeOrder(getAccessToken, {
          confirmation_id: confirmationId,
          preview_hash: previewHash,
          explicit_confirmation: true,
          reconfirmed_above_threshold: needsThresholdCheck ? reconfirmed : false,
          idempotency_key: idempotencyKey,
        });
        setCompletedOrder(order);
        setCompletedMessage(
          `Order placed for ₹${order.total.amount_inr}${order.restaurant_name ? ` at ${order.restaurant_name}` : ""}.`,
        );
        await refreshCart();
        onOrderCompleted?.(order);
        onActionSettled?.();
      } catch (err) {
        if (isApiError(err)) {
          setError({ message: err.userMessage, requestId: err.requestId });
        } else {
          setError({
            message: "We could not confirm your order. Please try again.",
            requestId: null,
          });
        }
      } finally {
        setSubmitting(false);
      }
    }

    return (
      <div className="rounded-2xl border border-accent-border bg-accent-soft/50 p-4 space-y-3 min-w-0">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div className="min-w-0 space-y-1">
            <p className="text-xs font-semibold uppercase tracking-[0.06em] text-accent-hover">
              Explicit confirmation required
            </p>
            <h4 className="font-display text-sm font-semibold text-charcoal">
              {action.title}
            </h4>
          </div>
          {totalInr && (
            <span className="font-display text-base font-bold text-charcoal tabular-nums">
              ₹{totalInr}
            </span>
          )}
        </div>

        <p className="text-xs text-charcoal-muted leading-relaxed break-words">
          {action.description}
        </p>

        {expiry && (
          <p className={`text-[11px] font-medium ${isExpired ? "text-danger" : "text-charcoal-subtle"}`}>
            {isExpired
              ? `Preview expired at ${expiry.label}. Ask Genie for a fresh order preview.`
              : `Preview valid until ${expiry.label}`}
          </p>
        )}

        {needsThresholdCheck && !isExpired && (
          <label className="flex items-start gap-2.5 rounded-xl border border-warn-border bg-warn-soft px-3 py-2.5 text-xs text-warn cursor-pointer">
            <input
              type="checkbox"
              checked={reconfirmed}
              onChange={(event) => setReconfirmed(event.target.checked)}
              className="mt-0.5 h-4 w-4 shrink-0 rounded border-warn accent-accent cursor-pointer"
            />
            <span className="leading-snug">
              I explicitly reconfirm placing this order above ₹2,000.00.
            </span>
          </label>
        )}

        {error && (
          <Alert variant="error" requestId={error.requestId}>
            {error.message}
          </Alert>
        )}

        <div className="flex flex-wrap items-center gap-2 pt-1">
          <Button
            size="sm"
            variant="primary"
            loading={submitting}
            disabled={!canSubmit}
            onClick={handlePlaceOrder}
          >
            Confirm &amp; place order
          </Button>
          <Button
            size="sm"
            variant="secondary"
            disabled={submitting}
            onClick={() => setDismissed(true)}
          >
            Not now
          </Button>
          {restaurantId && (
            <Link
              href={`/restaurants/${encodeURIComponent(restaurantId)}`}
              className="text-xs font-medium text-charcoal-muted hover:text-charcoal underline underline-offset-2 ml-auto"
            >
              Review menu
            </Link>
          )}
        </div>
      </div>
    );
  }

  if (action.action_type === "confirm_cart_replace") {
    const requestedRestaurantId = readString(action.payload, "requested_restaurant_id");
    const dishId = readString(action.payload, "dish_id");
    const quantity = readPositiveInt(action.payload, "quantity");

    async function handleReplaceCart() {
      if (!requestedRestaurantId || !dishId) return;
      setSubmitting(true);
      setError(null);
      try {
        await clearCart();
        const updated = await addItem({
          restaurant_id: requestedRestaurantId,
          dish_id: dishId,
          quantity,
        });
        setCompletedMessage(
          `Cart replaced with ${quantity}× ${dishId} from ${updated.restaurant_name || requestedRestaurantId}.`,
        );
        onActionSettled?.();
      } catch (err) {
        if (isApiError(err)) {
          setError({ message: err.userMessage, requestId: err.requestId });
        } else {
          setError({
            message: "We could not replace your cart. Please check your cart and try again.",
            requestId: null,
          });
        }
      } finally {
        setSubmitting(false);
      }
    }

    return (
      <div className="rounded-2xl border border-warn-border bg-warn-soft/75 p-4 space-y-3 min-w-0">
        <div className="space-y-1">
          <p className="text-xs font-semibold uppercase tracking-[0.06em] text-warn">
            Single-restaurant cart
          </p>
          <h4 className="font-display text-sm font-semibold text-charcoal">{action.title}</h4>
        </div>
        <p className="text-xs text-charcoal-muted leading-relaxed break-words">
          {action.description}
        </p>
        {error && (
          <Alert variant="error" requestId={error.requestId}>
            {error.message}
          </Alert>
        )}
        <div className="flex flex-wrap items-center gap-2 pt-1">
          <Button
            size="sm"
            variant="danger"
            loading={submitting}
            disabled={!requestedRestaurantId || !dishId}
            onClick={handleReplaceCart}
          >
            Clear &amp; replace cart
          </Button>
          <Button
            size="sm"
            variant="secondary"
            disabled={submitting}
            onClick={() => setDismissed(true)}
          >
            Keep current cart
          </Button>
        </div>
      </div>
    );
  }

  if (action.action_type === "confirm_clear_cart") {
    async function handleClearCart() {
      setSubmitting(true);
      setError(null);
      try {
        await clearCart();
        setCompletedMessage("Your cart has been cleared.");
        onActionSettled?.();
      } catch (err) {
        if (isApiError(err)) {
          setError({ message: err.userMessage, requestId: err.requestId });
        } else {
          setError({
            message: "We could not clear your cart. Please try again.",
            requestId: null,
          });
        }
      } finally {
        setSubmitting(false);
      }
    }

    return (
      <div className="rounded-2xl border border-warn-border bg-warn-soft/75 p-4 space-y-3 min-w-0">
        <div className="space-y-1">
          <p className="text-xs font-semibold uppercase tracking-[0.06em] text-warn">
            Explicit confirmation required
          </p>
          <h4 className="font-display text-sm font-semibold text-charcoal">{action.title}</h4>
        </div>
        <p className="text-xs text-charcoal-muted leading-relaxed break-words">
          {action.description}
        </p>
        {error && (
          <Alert variant="error" requestId={error.requestId}>
            {error.message}
          </Alert>
        )}
        <div className="flex flex-wrap items-center gap-2 pt-1">
          <Button size="sm" variant="danger" loading={submitting} onClick={handleClearCart}>
            Confirm clear cart
          </Button>
          <Button
            size="sm"
            variant="secondary"
            disabled={submitting}
            onClick={() => setDismissed(true)}
          >
            Keep items
          </Button>
        </div>
      </div>
    );
  }

  // confirm_cancel_order
  const orderId = readString(action.payload, "order_id");
  const trimmedReason = cancelReason.trim();
  const canCancel = Boolean(orderId) && trimmedReason.length >= 3;

  async function handleCancelOrder() {
    if (!orderId || trimmedReason.length < 3) return;
    setSubmitting(true);
    setError(null);
    try {
      const updated = await cancelOrder(getAccessToken, orderId, { reason: trimmedReason });
      setCompletedOrder(updated);
      setCompletedMessage(`Order #${updated.id.slice(0, 8)} has been cancelled.`);
      onOrderCompleted?.(updated);
      onActionSettled?.();
    } catch (err) {
      if (isApiError(err)) {
        setError({ message: err.userMessage, requestId: err.requestId });
      } else {
        setError({
          message: "We could not cancel that order. Please try again.",
          requestId: null,
        });
      }
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="rounded-2xl border border-danger-border bg-danger-soft/60 p-4 space-y-3 min-w-0">
      <div className="space-y-1">
        <p className="text-xs font-semibold uppercase tracking-[0.06em] text-danger">
          Explicit confirmation required
        </p>
        <h4 className="font-display text-sm font-semibold text-charcoal">{action.title}</h4>
      </div>
      <p className="text-xs text-charcoal-muted leading-relaxed break-words">
        {action.description}
      </p>
      <div className="space-y-1">
        <label
          htmlFor={`cancel-reason-${orderId ?? "order"}`}
          className="block text-xs font-medium text-charcoal"
        >
          Cancellation reason
        </label>
        <input
          id={`cancel-reason-${orderId ?? "order"}`}
          type="text"
          value={cancelReason}
          onChange={(event) => setCancelReason(event.target.value)}
          maxLength={500}
          placeholder="At least 3 characters"
          className="w-full h-10 rounded-xl border border-border-strong bg-surface px-3 text-sm text-charcoal placeholder:text-charcoal-subtle/70 focus:outline-none focus:ring-2 focus:ring-accent/35"
        />
      </div>
      {error && (
        <Alert variant="error" requestId={error.requestId}>
          {error.message}
        </Alert>
      )}
      <div className="flex flex-wrap items-center gap-2 pt-1">
        <Button
          size="sm"
          variant="danger"
          loading={submitting}
          disabled={!canCancel}
          onClick={handleCancelOrder}
        >
          Confirm cancellation
        </Button>
        <Button
          size="sm"
          variant="secondary"
          disabled={submitting}
          onClick={() => setDismissed(true)}
        >
          Keep order
        </Button>
      </div>
    </div>
  );
}
