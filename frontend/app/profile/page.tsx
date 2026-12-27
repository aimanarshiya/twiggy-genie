import type { Metadata } from "next";
import { Suspense } from "react";
import { RequireAuth } from "@/components/auth/RequireAuth";
import { ProfileForm } from "@/components/profile/ProfileForm";
import { AddressManager } from "@/components/profile/AddressManager";
import { Spinner } from "@/components/ui/Spinner";

export const metadata: Metadata = {
  title: "Preferences",
};

export default function ProfilePage() {
  return (
    <div className="mx-auto max-w-3xl px-5 sm:px-8 py-10 sm:py-14 space-y-6">
      <div className="space-y-1.5">
        <p className="text-xs font-semibold uppercase tracking-[0.1em] text-accent">
          Your profile
        </p>
        <h1 className="font-display text-3xl font-bold tracking-[-0.03em] text-charcoal">
          Dining preferences
        </h1>
        <p className="text-sm sm:text-base text-charcoal-muted leading-relaxed">
          Changes take effect immediately across all authenticated backend requests.
        </p>
      </div>

      <Suspense
        fallback={
          <div className="flex min-h-[40vh] items-center justify-center">
            <Spinner size="md" className="text-accent" label="Loading preferences…" />
          </div>
        }
      >
        <RequireAuth>
          <div className="space-y-8"><ProfileForm /><AddressManager /></div>
        </RequireAuth>
      </Suspense>
    </div>
  );
}
