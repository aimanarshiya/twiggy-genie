import Link from "next/link";
import type { RestaurantOut } from "@/lib/api/types";
import { formatPriceBand } from "@/lib/catalog/constants";
import { Card } from "@/components/ui/Card";
import { CuisineTile } from "./CuisineTile";

export function RestaurantCard({ restaurant }: { restaurant: RestaurantOut }) {
  const isHealthy = restaurant.cuisine.toLowerCase() === "healthy";

  return (
    <Card className="group flex h-full flex-col p-4 sm:p-5 transition-all duration-150 hover:border-border-strong hover:shadow-[0_4px_20px_-10px_rgba(31,29,27,0.14)]">
      <CuisineTile cuisine={restaurant.cuisine}>
        <span
          className={[
            "inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-medium bg-surface/90",
            restaurant.is_open
              ? "border-diet-green-border text-diet-green"
              : "border-border-strong text-charcoal-subtle",
          ].join(" ")}
        >
          <span
            aria-hidden="true"
            className={[
              "h-1.5 w-1.5 rounded-full",
              restaurant.is_open ? "bg-diet-green" : "bg-charcoal-subtle/70",
            ].join(" ")}
          />
          {restaurant.is_open ? "Open (dataset)" : "Closed (dataset)"}
        </span>
      </CuisineTile>

      <div className="mt-4 flex flex-1 flex-col space-y-2.5">
        <div className="flex items-start justify-between gap-3">
          <h2 className="font-display text-[17px] font-semibold tracking-[-0.015em] text-charcoal leading-snug">
            {restaurant.name}
          </h2>
          <span
            aria-label={`Rated ${restaurant.rating.toFixed(1)} out of 5`}
            className="inline-flex shrink-0 items-center gap-1 rounded-lg border border-border bg-surface-subtle px-2 py-0.5 text-xs font-semibold text-charcoal"
          >
            <svg
              viewBox="0 0 20 20"
              fill="currentColor"
              className="h-3.5 w-3.5 text-accent"
              aria-hidden="true"
            >
              <path d="M9.049 2.927c.3-.921 1.603-.921 1.902 0l1.286 3.957a1 1 0 00.95.69h4.162c.969 0 1.371 1.24.588 1.81l-3.368 2.448a1 1 0 00-.364 1.118l1.287 3.957c.3.921-.755 1.688-1.54 1.118l-3.368-2.448a1 1 0 00-1.175 0l-3.368 2.448c-.784.57-1.838-.197-1.539-1.118l1.286-3.957a1 1 0 00-.364-1.118L2.063 9.384c-.783-.57-.38-1.81.588-1.81h4.162a1 1 0 00.95-.69l1.286-3.957z" />
            </svg>
            {restaurant.rating.toFixed(1)}
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-charcoal-muted">
          <span className="font-medium text-charcoal">{restaurant.city}</span>
          <span aria-hidden="true" className="text-border-strong">·</span>
          <span className={isHealthy ? "text-diet-green font-medium" : ""}>
            {restaurant.cuisine}
          </span>
          <span aria-hidden="true" className="text-border-strong">·</span>
          <span
            aria-label={`Price band ${restaurant.price_band}`}
            className="font-medium text-charcoal"
          >
            {formatPriceBand(restaurant.price_band)}
          </span>
        </div>

        {restaurant.description && (
          <p className="text-sm text-charcoal-muted leading-relaxed line-clamp-2">
            {restaurant.description}
          </p>
        )}

        {restaurant.prompt_injection_detected && (
          <p className="rounded-lg border border-warn-border bg-warn-soft px-2.5 py-1.5 text-[11px] font-medium text-warn">
            Listing text flagged by safety scan — displayed as plain text only.
          </p>
        )}

        <div className="mt-auto pt-3 border-t border-border/70 flex items-center justify-between gap-2 text-xs text-charcoal-subtle">
          <span>Hours: {restaurant.open_hours}</span>
          <Link
            href={`/restaurants/${encodeURIComponent(restaurant.id)}`}
            className="font-semibold text-accent hover:text-accent-hover transition-colors whitespace-nowrap"
          >
            View menu →
          </Link>
        </div>
      </div>
    </Card>
  );
}

export function RestaurantCardSkeleton() {
  return (
    <Card className="p-4 sm:p-5 space-y-4">
      <div className="h-24 rounded-xl bg-ivory-deep/80 animate-pulse" />
      <div className="space-y-2.5">
        <div className="flex items-center justify-between gap-4">
          <div className="h-5 w-2/3 rounded-md bg-ivory-deep/80 animate-pulse" />
          <div className="h-5 w-12 rounded-md bg-ivory-deep/80 animate-pulse" />
        </div>
        <div className="h-3.5 w-1/2 rounded-md bg-ivory-deep/70 animate-pulse" />
        <div className="space-y-1.5 pt-1">
          <div className="h-3.5 w-full rounded-md bg-ivory-deep/60 animate-pulse" />
          <div className="h-3.5 w-4/5 rounded-md bg-ivory-deep/60 animate-pulse" />
        </div>
        <div className="pt-3 border-t border-border/60 flex justify-between">
          <div className="h-3 w-24 rounded-md bg-ivory-deep/60 animate-pulse" />
          <div className="h-3 w-10 rounded-md bg-ivory-deep/60 animate-pulse" />
        </div>
      </div>
    </Card>
  );
}
