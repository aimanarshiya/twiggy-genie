"use client";

import { useEffect, useRef } from "react";
import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";

export function CrossRestaurantModal({
  open,
  currentRestaurantName,
  currentRestaurantId,
  requestedRestaurantName,
  requestedDishName,
  loading,
  error,
  onKeepCurrent,
  onConfirmSwitch,
}: {
  open: boolean;
  currentRestaurantName: string | null;
  currentRestaurantId: string | null;
  requestedRestaurantName: string;
  requestedDishName: string;
  loading: boolean;
  error: { message: string; requestId: string | null } | null;
  onKeepCurrent: () => void;
  onConfirmSwitch: () => void;
}) {
  const cancelBtnRef = useRef<HTMLButtonElement | null>(null);

  useEffect(() => {
    if (!open) return;
    cancelBtnRef.current?.focus();

    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape" && !loading) {
        onKeepCurrent();
      }
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [open, loading, onKeepCurrent]);

  if (!open) return null;

  const existingLabel = currentRestaurantName || currentRestaurantId || "another restaurant";

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-charcoal/45 p-4 backdrop-blur-[2px]"
      role="dialog"
      aria-modal="true"
      aria-labelledby="cross-restaurant-title"
    >
      <Card className="w-full max-w-md p-6 space-y-5 shadow-xl">
        <div className="space-y-1.5">
          <h2
            id="cross-restaurant-title"
            className="font-display text-xl font-semibold tracking-[-0.02em] text-charcoal"
          >
            Start a new cart?
          </h2>
          <p className="text-sm text-charcoal-muted leading-relaxed">
            Your cart currently has items from{" "}
            <span className="font-semibold text-charcoal">{existingLabel}</span>. Each cart can
            only contain dishes from one restaurant.
          </p>
          <p className="text-sm text-charcoal-muted leading-relaxed">
            Clearing your current cart will remove those items so you can add{" "}
            <span className="font-semibold text-charcoal">{requestedDishName}</span> from{" "}
            <span className="font-semibold text-charcoal">{requestedRestaurantName}</span>.
          </p>
        </div>

        {error && (
          <Alert variant="error" requestId={error.requestId}>
            {error.message}
          </Alert>
        )}

        <div className="flex flex-col-reverse sm:flex-row gap-2.5 pt-1">
          <Button
            ref={cancelBtnRef}
            variant="secondary"
            fullWidth
            disabled={loading}
            onClick={onKeepCurrent}
          >
            Keep current cart
          </Button>
          <Button
            variant="primary"
            fullWidth
            loading={loading}
            onClick={onConfirmSwitch}
          >
            Clear cart &amp; add dish
          </Button>
        </div>
      </Card>
    </div>
  );
}
