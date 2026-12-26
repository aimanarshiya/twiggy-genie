import type { Metadata } from "next";
import { Suspense } from "react";
import { RestaurantMenuView } from "@/components/restaurants/RestaurantMenuView";
import { DishCardSkeleton } from "@/components/restaurants/DishCard";
import { Card } from "@/components/ui/Card";

export const metadata: Metadata = {
  title: "Restaurant Menu",
};

async function RestaurantMenuRouteContent({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  return <RestaurantMenuView restaurantId={decodeURIComponent(id)} />;
}

export default function RestaurantDetailPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  return (
    <div className="mx-auto w-full max-w-6xl min-w-0 px-4 sm:px-6 lg:px-8 py-6 sm:py-10">
      <Suspense
        fallback={
          <div className="space-y-5 min-w-0">
            <Card className="p-4 sm:p-6 space-y-4">
              <div className="h-24 rounded-xl bg-ivory-deep/80 animate-pulse" />
              <div className="h-7 w-1/2 sm:w-1/3 rounded-md bg-ivory-deep/85 animate-pulse" />
            </Card>
            <div className="space-y-3">
              {Array.from({ length: 4 }).map((_, idx) => (
                <DishCardSkeleton key={idx} />
              ))}
            </div>
          </div>
        }
      >
        <RestaurantMenuRouteContent params={params} />
      </Suspense>
    </div>
  );
}
