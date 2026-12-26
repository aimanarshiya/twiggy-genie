import type { Metadata } from "next";
import { Suspense } from "react";
import { RestaurantDiscovery } from "@/components/restaurants/RestaurantDiscovery";
import { RestaurantCardSkeleton } from "@/components/restaurants/RestaurantCard";

export const metadata: Metadata = {
  title: "Restaurants",
};

export default function RestaurantsPage() {
  return (
    <div className="mx-auto max-w-6xl px-5 sm:px-8 py-10 sm:py-12 space-y-6">
      <div className="space-y-1.5 max-w-2xl">
        <p className="text-xs font-semibold uppercase tracking-[0.1em] text-accent">
          Discover
        </p>
        <h1 className="font-display text-3xl sm:text-4xl font-bold tracking-[-0.03em] text-charcoal">
          Restaurants
        </h1>
        <p className="text-sm sm:text-base text-charcoal-muted leading-relaxed">
          Browse kitchens across six Indian cities by cuisine, rating, price band, and dataset
          operating status.
        </p>
      </div>

      <Suspense
        fallback={
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
            {Array.from({ length: 6 }).map((_, index) => (
              <RestaurantCardSkeleton key={index} />
            ))}
          </div>
        }
      >
        <RestaurantDiscovery />
      </Suspense>
    </div>
  );
}
