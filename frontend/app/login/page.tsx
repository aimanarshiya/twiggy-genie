import type { Metadata } from "next";
import { Suspense } from "react";
import { LoginForm } from "@/components/auth/LoginForm";
import { Card } from "@/components/ui/Card";
import { Spinner } from "@/components/ui/Spinner";

export const metadata: Metadata = {
  title: "Sign in",
};

export default function LoginPage() {
  return (
    <div className="mx-auto max-w-5xl px-5 sm:px-8 py-12 sm:py-18">
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-10 lg:gap-14 items-center">
        <div className="lg:col-span-6 space-y-5">
          <p className="text-xs font-semibold uppercase tracking-[0.1em] text-accent">
            Customer account
          </p>
          <h1 className="font-display text-3xl sm:text-4xl font-bold tracking-[-0.03em] leading-[1.12] text-charcoal">
            Your table, tailored to your tastes and safety.
          </h1>
          <p className="text-base text-charcoal-muted leading-relaxed max-w-md">
            Keep your dietary rules, allergen exclusions, preferred city, and INR budget in one
            private profile enforced on every request.
          </p>

          <dl className="grid grid-cols-2 gap-4 pt-3 max-w-sm">
            <div className="rounded-xl border border-border bg-surface/70 px-4 py-3">
              <dt className="text-xs text-charcoal-subtle">Dietary modes</dt>
              <dd className="mt-0.5 font-display text-sm font-semibold text-diet-green">
                Veg · Jain · Egg · All
              </dd>
            </div>
            <div className="rounded-xl border border-border bg-surface/70 px-4 py-3">
              <dt className="text-xs text-charcoal-subtle">Sign-in method</dt>
              <dd className="mt-0.5 font-display text-sm font-semibold text-charcoal">
                Email magic link
              </dd>
            </div>
          </dl>
        </div>

        <div className="lg:col-span-6 w-full max-w-md lg:ml-auto">
          <Suspense
            fallback={
              <Card className="p-8 flex items-center justify-center min-h-[260px]">
                <Spinner size="md" className="text-accent" label="Loading sign-in…" />
              </Card>
            }
          >
            <LoginForm />
          </Suspense>
        </div>
      </div>
    </div>
  );
}
