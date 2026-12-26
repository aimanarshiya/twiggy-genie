import type { Metadata } from "next";
import { Suspense } from "react";
import { RequireAuth } from "@/components/auth/RequireAuth";
import { GenieWorkspace } from "@/components/genie/GenieWorkspace";
import { Spinner } from "@/components/ui/Spinner";

export const metadata: Metadata = {
  title: "Ask Genie — Twiggy Genie",
  description:
    "Discover restaurants, browse dietary-safe menus, manage your cart, and preview orders with Twiggy Genie.",
};

export default function GeniePage() {
  return (
    <RequireAuth>
      <Suspense
        fallback={
          <div className="flex min-h-[50vh] items-center justify-center px-5">
            <Spinner size="md" label="Loading Genie…" />
          </div>
        }
      >
        <GenieWorkspace />
      </Suspense>
    </RequireAuth>
  );
}
