"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { useAuth } from "@/components/auth/AuthProvider";
import { useCart } from "@/components/cart/CartProvider";
import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import { Spinner } from "@/components/ui/Spinner";
import { isApiError } from "@/lib/api/errors";
import { placeOrder, previewOrder } from "@/lib/api/orders";
import { listAddresses } from "@/lib/api/addresses";
import type { DeliveryAddress, OrderOut, OrderPreviewResponse } from "@/lib/api/types";

function generateIdempotencyKey(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `ord-${Date.now()}-${Math.random().toString(36).slice(2, 12)}`;
}

function formatExpiry(iso: string): { label: string; expired: boolean } | null {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return null;
  return {
    expired: date.getTime() <= Date.now(),
    label: date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }),
  };
}

export function OrderPreviewModal({
  open,
  onClose,
}: {
  open: boolean;
  onClose: () => void;
}) {
  const { getAccessToken } = useAuth();
  const { refreshCart } = useCart();

  const [loadingPreview, setLoadingPreview] = useState(false);
  const [preview, setPreview] = useState<OrderPreviewResponse | null>(null);
  const [addresses, setAddresses] = useState<DeliveryAddress[]>([]);
  const [selectedAddressId, setSelectedAddressId] = useState("");
  const [previewError, setPreviewError] = useState<{
    message: string;
    requestId: string | null;
  } | null>(null);

  const [idempotencyKey, setIdempotencyKey] = useState<string>(() => generateIdempotencyKey());
  const [reconfirmed, setReconfirmed] = useState(false);
  const [placing, setPlacing] = useState(false);
  const [placeError, setPlaceError] = useState<{
    message: string;
    requestId: string | null;
    needsRefresh?: boolean;
  } | null>(null);
  const [placedOrder, setPlacedOrder] = useState<OrderOut | null>(null);

  const loadPreview = useCallback(async (addressId?: string) => {
    setLoadingPreview(true);
    setPreviewError(null);
    setPlaceError(null);
    setReconfirmed(false);
    setPlacedOrder(null);
    setIdempotencyKey(generateIdempotencyKey());

    try {
      let resolvedAddressId = addressId;
      if (resolvedAddressId === undefined) {
        const saved = await listAddresses(getAccessToken);
        setAddresses(saved);
        resolvedAddressId = saved.find((item) => item.is_default)?.id ?? saved[0]?.id;
        setSelectedAddressId(resolvedAddressId ?? "");
      }
      const result = await previewOrder(getAccessToken, resolvedAddressId || undefined);
      setPreview(result);
    } catch (err) {
      setPreview(null);
      if (isApiError(err)) {
        setPreviewError({ message: err.userMessage, requestId: err.requestId });
      } else {
        setPreviewError({
          message: "Could not create an order preview right now. Please try again.",
          requestId: null,
        });
      }
    } finally {
      setLoadingPreview(false);
    }
  }, [getAccessToken]);

  useEffect(() => {
    if (!open) return;

    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";

    void Promise.resolve().then(() => {
      void loadPreview();
    });

    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape" && !placing) {
        onClose();
      }
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => {
      document.body.style.overflow = prevOverflow;
      window.removeEventListener("keydown", handleKeyDown);
    };
  }, [open, loadPreview, onClose, placing]);

  if (!open) return null;

  const expiry = preview ? formatExpiry(preview.expires_at) : null;
  const isExpired = Boolean(expiry?.expired);
  const needsThresholdCheck = Boolean(preview?.requires_reconfirmation_above_threshold);
  const checksFailed = Boolean(preview && (!preview.dietary_check_passed || !preview.allergen_check_passed));
  const canConfirm = Boolean(
    preview
    && preview.delivery_address
    && !loadingPreview
    && !isExpired
    && !checksFailed
    && (!needsThresholdCheck || reconfirmed),
  );

  async function handleConfirmOrder() {
    if (!preview || !canConfirm) return;
    setPlacing(true);
    setPlaceError(null);
    try {
      const order = await placeOrder(getAccessToken, {
        confirmation_id: preview.confirmation_id,
        preview_hash: preview.preview_hash,
        explicit_confirmation: true,
        reconfirmed_above_threshold: needsThresholdCheck ? reconfirmed : false,
        idempotency_key: idempotencyKey,
      });
      setPlacedOrder(order);
      await refreshCart();
    } catch (err) {
      if (isApiError(err)) {
        const needsRefresh =
          err.code === "STALE_CONFIRMATION"
          || err.code === "CONFIRMATION_EXPIRED"
          || err.code === "CONFIRMATION_HASH_MISMATCH"
          || err.code === "CONFIRMATION_ALREADY_USED";
        setPlaceError({ message: err.userMessage, requestId: err.requestId, needsRefresh });
      } else {
        setPlaceError({
          message: "Could not place your order. Please try again.",
          requestId: null,
        });
      }
    } finally {
      setPlacing(false);
    }
  }

  return (
    <div
      className="fixed inset-0 z-[60] flex items-end sm:items-center justify-center p-0 sm:p-4"
      role="dialog"
      aria-modal="true"
      aria-label="Order preview and confirmation"
    >
      <button
        type="button"
        aria-label="Close order preview"
        disabled={placing}
        onClick={onClose}
        className="absolute inset-0 bg-charcoal/50 backdrop-blur-[2px] cursor-pointer"
      />

      <div className="relative z-10 w-full sm:max-w-lg max-h-[88dvh] overflow-y-auto rounded-t-2xl sm:rounded-2xl border border-border bg-surface p-5 sm:p-6 shadow-2xl space-y-4">
        <div className="flex items-start justify-between gap-3">
          <div>
            <p className="text-[11px] font-semibold uppercase tracking-[0.08em] text-accent">
              {placedOrder ? "Order placed" : "Explicit confirmation required"}
            </p>
            <h2 className="font-display text-lg font-bold tracking-[-0.02em] text-charcoal">
              {placedOrder ? "Order confirmed" : "Review your order"}
            </h2>
          </div>
          <button
            type="button"
            disabled={placing}
            onClick={onClose}
            aria-label="Close modal"
            className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-xl text-charcoal-muted hover:bg-ivory-deep cursor-pointer"
          >
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" className="h-4 w-4" aria-hidden="true">
              <path d="M6 6l12 12M18 6L6 18" />
            </svg>
          </button>
        </div>

        {loadingPreview ? (
          <div className="py-10 flex items-center justify-center">
            <Spinner size="md" className="text-accent" label="Preparing authoritative preview…" />
          </div>
        ) : previewError ? (
          <div className="space-y-3">
            <Alert variant="error" title="Preview unavailable" requestId={previewError.requestId}>
              {previewError.message}
            </Alert>
            <div className="flex gap-2">
              <Button variant="secondary" size="sm" onClick={onClose}>
                Close
              </Button>
              <Button variant="primary" size="sm" onClick={() => void loadPreview()}>
                Retry preview
              </Button>
            </div>
          </div>
        ) : placedOrder ? (
          <div className="space-y-4">
            <Alert variant="success" title={`Order #${placedOrder.id.slice(0, 8)} confirmed`}>
              <p>
                Total{" "}
                <strong className="tabular-nums">₹{placedOrder.total.amount_inr}</strong>
                {placedOrder.restaurant_name ? ` from ${placedOrder.restaurant_name}` : ""}.
              </p>
            </Alert>
            <p className="rounded-xl border border-border bg-surface-subtle px-3.5 py-2.5 text-xs text-charcoal-subtle leading-relaxed">
              {placedOrder.tracking_note}
            </p>
            <div className="flex flex-wrap gap-2 pt-1">
              <Link
                href="/orders"
                onClick={onClose}
                className="inline-flex h-10 flex-1 items-center justify-center rounded-xl bg-accent px-4 text-sm font-medium text-white shadow-[var(--shadow-button)] hover:bg-accent-hover"
              >
                View orders
              </Link>
              <Button variant="secondary" size="sm" onClick={onClose} className="h-10">
                Done
              </Button>
            </div>
          </div>
        ) : preview ? (
          <div className="space-y-4">
            <div className="flex items-start justify-between gap-3 pb-3 border-b border-border/70">
              <div className="min-w-0">
                <p className="text-[11px] text-charcoal-subtle">Restaurant</p>
                <p className="font-display text-sm font-semibold text-charcoal break-words">
                  {preview.restaurant_name}
                </p>
              </div>

              <div className="space-y-2">
                <label htmlFor="checkout-address" className="text-[11px] text-charcoal-subtle">Delivery address</label>
                {addresses.length > 0 ? <select
                  id="checkout-address"
                  value={selectedAddressId}
                  disabled={placing || loadingPreview}
                  onChange={(event) => {
                    const nextId = event.target.value;
                    setSelectedAddressId(nextId);
                    void loadPreview(nextId);
                  }}
                  className="w-full rounded-xl border border-border bg-surface px-3 py-2 text-sm text-charcoal"
                >{addresses.map((address) => <option key={address.id} value={address.id}>{address.label} · {address.city} {address.is_default ? "(default)" : ""}</option>)}</select> : <p className="text-sm text-danger">Add a delivery address in your profile before confirming this order. <Link href="/profile" className="font-semibold underline">Manage addresses</Link></p>}
                {preview.delivery_address && <p className="text-xs text-charcoal-muted">{preview.delivery_address.recipient_name} · {preview.delivery_address.house_details}, {preview.delivery_address.street_locality}, {preview.delivery_address.city}, {preview.delivery_address.state} {preview.delivery_address.postal_code}</p>}
                {preview.preparation_estimate_minutes != null && <p className="text-xs text-charcoal-muted">Maximum listed dish preparation estimate: {preview.preparation_estimate_minutes} minutes.</p>}
                {preview.delivery_distance_km != null && <p className="text-xs text-charcoal-muted">Straight-line distance: {preview.delivery_distance_km} km. This is not road distance or a delivery ETA.</p>}
              </div>
              {expiry && (
                <span
                  className={`text-[11px] font-medium shrink-0 ${
                    isExpired ? "text-danger" : "text-charcoal-subtle"
                  }`}
                >
                  {isExpired ? "Expired" : `Valid until ${expiry.label}`}
                </span>
              )}
            </div>

            <ul className="divide-y divide-border/60 text-sm">
              {preview.items.map((line) => (
                <li
                  key={line.dish_id}
                  className="flex items-start justify-between gap-3 py-2 min-w-0"
                >
                  <span className="text-charcoal break-words [overflow-wrap:anywhere]">
                    {line.quantity}× {line.dish_name}
                  </span>
                  <span className="font-semibold text-charcoal tabular-nums shrink-0">
                    ₹{line.line_total.amount_inr}
                  </span>
                </li>
              ))}
            </ul>

            <div className="flex flex-wrap gap-1.5 text-[11px]">
              <span
                className={`rounded-full border px-2 py-0.5 font-medium ${
                  preview.dietary_check_passed
                    ? "border-diet-green-border bg-diet-green-soft text-diet-green"
                    : "border-danger-border bg-danger-soft text-danger"
                }`}
              >
                {preview.dietary_check_passed ? "Dietary check passed" : "Dietary check failed"}
              </span>
              <span
                className={`rounded-full border px-2 py-0.5 font-medium ${
                  preview.allergen_check_passed
                    ? "border-diet-green-border bg-diet-green-soft text-diet-green"
                    : "border-danger-border bg-danger-soft text-danger"
                }`}
              >
                {preview.allergen_check_passed ? "Allergen check passed" : "Allergen check failed"}
              </span>
              <span
                className={`rounded-full border px-2 py-0.5 font-medium ${
                  preview.budget_status === "exceeds_budget"
                    ? "border-warn-border bg-warn-soft text-warn"
                    : "border-border-strong bg-surface-subtle text-charcoal-muted"
                }`}
              >
                {preview.budget_status === "within_budget"
                  ? "Within budget"
                  : preview.budget_status === "exceeds_budget"
                    ? "Exceeds saved budget"
                    : "No budget set"}
              </span>
            </div>

            {preview.warnings.length > 0 && (
              <Alert variant="warning">
                <ul className="list-disc pl-4 space-y-0.5 text-xs leading-relaxed">
                  {preview.warnings.map((w, idx) => (
                    <li key={idx}>{w}</li>
                  ))}
                </ul>
              </Alert>
            )}

            <div className="flex items-baseline justify-between gap-3 pt-3 border-t border-border">
              <div>
                <p className="text-sm font-semibold text-charcoal">Authoritative total</p>
                <p className="text-[11px] text-charcoal-subtle">
                  Computed in integer paise · no taxes/delivery fees in dataset
                </p>
              </div>
              <span className="font-display text-xl font-bold text-charcoal tabular-nums">
                ₹{preview.total.amount_inr}
              </span>
            </div>

            {needsThresholdCheck && !isExpired && (
              <label className="flex items-start gap-2.5 rounded-xl border border-warn-border bg-warn-soft px-3.5 py-3 text-xs text-warn cursor-pointer">
                <input
                  type="checkbox"
                  checked={reconfirmed}
                  onChange={(event) => setReconfirmed(event.target.checked)}
                  className="mt-0.5 h-4 w-4 shrink-0 rounded accent-accent cursor-pointer"
                />
                <span className="leading-snug">
                  I explicitly reconfirm placing this order above ₹
                  {preview.reconfirmation_threshold.amount_inr}.
                </span>
              </label>
            )}

            {placeError && (
              <Alert variant="error" requestId={placeError.requestId}>
                <div className="space-y-2">
                  <p>{placeError.message}</p>
                  {placeError.needsRefresh && (
                    <Button
                      size="sm"
                      variant="secondary"
                      onClick={() => void loadPreview()}
                    >
                      Refresh preview
                    </Button>
                  )}
                </div>
              </Alert>
            )}

            <div className="flex flex-col-reverse sm:flex-row gap-2 pt-1">
              <Button
                variant="secondary"
                size="md"
                disabled={placing}
                onClick={onClose}
                className="sm:w-auto w-full"
              >
                Cancel
              </Button>
              <Button
                variant="primary"
                size="md"
                fullWidth
                loading={placing}
                disabled={!canConfirm}
                onClick={handleConfirmOrder}
              >
                Confirm &amp; place order
              </Button>
            </div>
          </div>
        ) : null}
      </div>
    </div>
  );
}
