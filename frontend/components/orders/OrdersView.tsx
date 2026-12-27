"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { useAuth } from "@/components/auth/AuthProvider";
import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { Spinner } from "@/components/ui/Spinner";
import { isApiError } from "@/lib/api/errors";
import { cancelOrder, listOrders } from "@/lib/api/orders";
import type { OrderOut } from "@/lib/api/types";

const CANCELLABLE_STATUSES = new Set(["placed", "preparing"]);

function statusTone(status: string): string {
  switch (status) {
    case "placed":
      return "border-diet-green-border bg-diet-green-soft text-diet-green";
    case "preparing":
      return "border-accent-border bg-accent-soft text-accent-hover";
    case "cancelled":
      return "border-danger-border bg-danger-soft text-danger";
    case "delivered":
      return "border-diet-green-border bg-diet-green-soft text-diet-green";
    default:
      return "border-border-strong bg-surface-subtle text-charcoal-muted";
  }
}

function formatDateTime(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString([], {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function OrderHistoryCard({
  order,
  onOrderUpdated,
}: {
  order: OrderOut;
  onOrderUpdated: (updated: OrderOut) => void;
}) {
  const { getAccessToken } = useAuth();
  const [cancellingOpen, setCancellingOpen] = useState(false);
  const [reason, setReason] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<{ message: string; requestId: string | null } | null>(null);

  const canCancel = CANCELLABLE_STATUSES.has(order.status);

  async function handleConfirmCancel() {
    const trimmed = reason.trim();
    if (trimmed.length < 3) return;
    setSubmitting(true);
    setError(null);
    try {
      const updated = await cancelOrder(getAccessToken, order.id, { reason: trimmed });
      setCancellingOpen(false);
      setReason("");
      onOrderUpdated(updated);
    } catch (err) {
      if (isApiError(err)) {
        setError({ message: err.userMessage, requestId: err.requestId });
      } else {
        setError({
          message: "Could not cancel this order right now.",
          requestId: null,
        });
      }
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <Card className="p-4 sm:p-6 space-y-4 min-w-0">
      <div className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-2.5 min-w-0">
        <div className="min-w-0 space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="font-display text-base sm:text-lg font-semibold text-charcoal break-words">
              {order.restaurant_name || order.restaurant_id}
            </h2>
            <span
              className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-[11px] font-semibold capitalize ${statusTone(order.status)}`}
            >
              {order.status.replaceAll("_", " ")}
            </span>
            {order.is_simulated_status && <span className="rounded-full border border-warn-border bg-warn-soft px-2.5 py-0.5 text-[11px] font-semibold text-warn">Simulated status</span>}
          </div>
          <p className="font-mono text-[11px] text-charcoal-subtle break-all">
            Order #{order.id.slice(0, 8)} · Placed {formatDateTime(order.created_at)}
          </p>
        </div>

        <div className="sm:text-right shrink-0">
          <p className="font-display text-lg font-bold text-charcoal tabular-nums">
            ₹{order.total.amount_inr}
          </p>
          <p className="text-[11px] text-charcoal-subtle">
            {order.items.reduce((sum, item) => sum + item.quantity, 0)}{" "}
            {order.items.reduce((sum, item) => sum + item.quantity, 0) === 1 ? "item" : "items"}
          </p>
        </div>
      </div>

      {/* Line items */}
      <ul className="divide-y divide-border/60 text-sm border-y border-border/70">
        {order.items.map((item) => (
          <li
            key={`${order.id}-${item.dish_id}`}
            className="flex items-start justify-between gap-3 py-2 min-w-0"
          >
            <span className="text-charcoal break-words [overflow-wrap:anywhere]">
              {item.quantity}× {item.dish_name_snapshot}
            </span>
            <span className="shrink-0 font-medium text-charcoal tabular-nums">
              ₹{item.line_total.amount_inr}
            </span>
          </li>
        ))}
      </ul>

      {/* Audit event timeline */}
      {order.events.length > 0 && (
        <div className="space-y-1.5">
          <p className="text-[11px] font-semibold uppercase tracking-[0.06em] text-charcoal-subtle">
            Status history
          </p>
          <ul className="space-y-1 text-xs text-charcoal-muted">
            {order.events.map((ev) => (
              <li key={ev.id} className="flex flex-wrap items-baseline justify-between gap-2">
                <span className="capitalize">
                  {ev.event_type.replaceAll("_", " ")}
                  {ev.to_status ? ` → ${ev.to_status.replaceAll("_", " ")}` : ""}
                  {ev.source === "staging_simulator" ? " · staging simulator" : ""}
                  {ev.reason ? ` (${ev.reason})` : ""}
                </span>
                <span className="text-[11px] text-charcoal-subtle tabular-nums shrink-0">
                  {formatDateTime(ev.created_at)}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}

      {order.cancellation_reason && (
        <p className="text-xs text-danger">
          Cancellation reason: {order.cancellation_reason}
        </p>
      )}

      {order.delivery_address && <p className="rounded-xl border border-border/70 bg-surface px-3 py-2 text-xs text-charcoal-muted">
        Delivery to: {order.delivery_address.recipient_name}, {order.delivery_address.house_details}, {order.delivery_address.street_locality}, {order.delivery_address.city}, {order.delivery_address.state} {order.delivery_address.postal_code}
      </p>}
      {(order.delivery_distance_km != null || order.preparation_estimate_minutes != null) && <p className="rounded-xl border border-border/70 bg-surface px-3 py-2 text-xs text-charcoal-muted">
        {order.delivery_distance_km != null ? `Straight-line distance ${order.delivery_distance_km} km. ` : ""}
        {order.preparation_estimate_minutes != null ? `Maximum listed dish preparation estimate ${order.preparation_estimate_minutes} minutes. ` : ""}
        No road travel estimate or live ETA is available.
      </p>}

      <p className="rounded-xl border border-border/80 bg-surface-subtle px-3 py-2 text-[11px] text-charcoal-subtle leading-relaxed">
        {order.tracking_note}
      </p>

      {error && (
        <Alert variant="error" requestId={error.requestId}>
          {error.message}
        </Alert>
      )}

      <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
        <Link
          href={`/restaurants/${encodeURIComponent(order.restaurant_id)}`}
          className="text-xs font-semibold text-accent hover:text-accent-hover"
        >
          View restaurant menu →
        </Link>

        {canCancel && !cancellingOpen && (
          <Button
            size="sm"
            variant="danger"
            onClick={() => {
              setCancellingOpen(true);
              setError(null);
            }}
          >
            Cancel order
          </Button>
        )}
      </div>

      {canCancel && cancellingOpen && (
        <div className="rounded-xl border border-danger-border bg-danger-soft/60 p-3.5 space-y-2.5">
          <label
            htmlFor={`cancel-reason-${order.id}`}
            className="block text-xs font-medium text-charcoal"
          >
            Why would you like to cancel this order? (minimum 3 characters)
          </label>
          <input
            id={`cancel-reason-${order.id}`}
            type="text"
            value={reason}
            onChange={(event) => setReason(event.target.value)}
            maxLength={500}
            placeholder="e.g. Changed my mind"
            className="w-full h-10 rounded-xl border border-border-strong bg-surface px-3 text-sm text-charcoal placeholder:text-charcoal-subtle/70 focus:outline-none focus:ring-2 focus:ring-accent/35"
          />
          <div className="flex flex-wrap gap-2">
            <Button
              size="sm"
              variant="danger"
              loading={submitting}
              disabled={reason.trim().length < 3}
              onClick={handleConfirmCancel}
            >
              Confirm cancellation
            </Button>
            <Button
              size="sm"
              variant="secondary"
              disabled={submitting}
              onClick={() => {
                setCancellingOpen(false);
                setReason("");
                setError(null);
              }}
            >
              Keep order
            </Button>
          </div>
        </div>
      )}
    </Card>
  );
}

export function OrdersView() {
  const { getAccessToken } = useAuth();
  const [orders, setOrders] = useState<OrderOut[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<{ message: string; requestId: string | null } | null>(null);

  const loadOrders = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await listOrders(getAccessToken);
      setOrders(data);
    } catch (err) {
      if (isApiError(err)) {
        setError({ message: err.userMessage, requestId: err.requestId });
      } else {
        setError({
          message: "Could not load your orders right now.",
          requestId: null,
        });
      }
    } finally {
      setLoading(false);
    }
  }, [getAccessToken]);

  useEffect(() => {
    const controller = new AbortController();
    listOrders(getAccessToken, controller.signal)
      .then((data) => {
        if (controller.signal.aborted) return;
        setOrders(data);
        setError(null);
      })
      .catch((err: unknown) => {
        if (controller.signal.aborted) return;
        if (err instanceof DOMException && err.name === "AbortError") return;
        if (isApiError(err)) {
          setError({ message: err.userMessage, requestId: err.requestId });
        } else {
          setError({
            message: "Could not load your orders right now.",
            requestId: null,
          });
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setLoading(false);
        }
      });
    return () => controller.abort();
  }, [getAccessToken]);

  return (
    <div className="mx-auto max-w-4xl px-4 sm:px-6 lg:px-8 py-8 sm:py-10 space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-end sm:justify-between gap-3">
        <div className="space-y-1">
          <h1 className="font-display text-2xl sm:text-3xl font-bold tracking-[-0.025em] text-charcoal">
            Your orders
          </h1>
          <p className="text-sm text-charcoal-muted">
            Authoritative order history and status transitions. Live GPS tracking and delivery
            ETA are not available in this dataset.
          </p>
        </div>
        <div className="flex items-center gap-2 shrink-0">
          <Button
            variant="secondary"
            size="sm"
            onClick={() => void loadOrders()}
            disabled={loading}
          >
            Refresh
          </Button>
          <Link
            href="/genie"
            className="inline-flex h-9 items-center rounded-xl border border-accent-border bg-accent-soft px-3.5 text-sm font-semibold text-accent-hover hover:bg-accent/15"
          >
            Ask Genie
          </Link>
        </div>
      </div>

      {loading ? (
        <div className="py-12 flex items-center justify-center">
          <Spinner size="md" className="text-accent" label="Loading your orders…" />
        </div>
      ) : error ? (
        <Alert variant="error" title="Could not load orders" requestId={error.requestId}>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span>{error.message}</span>
            <Button size="sm" variant="secondary" onClick={() => void loadOrders()}>
              Retry
            </Button>
          </div>
        </Alert>
      ) : orders.length === 0 ? (
        <Card className="p-8 sm:p-10 text-center space-y-4">
          <h2 className="font-display text-lg font-semibold text-charcoal">
            No orders yet
          </h2>
          <p className="text-sm text-charcoal-muted max-w-md mx-auto leading-relaxed">
            Browse restaurants or ask Genie to help build a dietary-safe cart, preview your
            totals, and place an explicitly confirmed order.
          </p>
          <div className="flex flex-wrap items-center justify-center gap-2.5">
            <Link
              href="/genie"
              className="inline-flex h-10 items-center rounded-xl bg-accent px-5 text-sm font-medium text-white shadow-[var(--shadow-button)] hover:bg-accent-hover"
            >
              Ask Genie
            </Link>
            <Link
              href="/restaurants"
              className="inline-flex h-10 items-center rounded-xl border border-border-strong bg-surface px-5 text-sm font-medium text-charcoal hover:bg-ivory-deep/70"
            >
              Browse restaurants
            </Link>
          </div>
        </Card>
      ) : (
        <div className="space-y-4">
          {orders.map((order) => (
            <OrderHistoryCard
              key={order.id}
              order={order}
              onOrderUpdated={(updated) =>
                setOrders((prev) =>
                  prev.map((item) => (item.id === updated.id ? updated : item)),
                )
              }
            />
          ))}
        </div>
      )}
    </div>
  );
}
