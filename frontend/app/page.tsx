import Link from "next/link";
import { Card } from "@/components/ui/Card";

const PILLARS = [
  {
    title: "Dietary guardrails",
    body: "Vegetarian, Jain, eggetarian, and non-vegetarian preferences are enforced directly by the backend from verified dish metadata.",
    tone: "green" as const,
  },
  {
    title: "Allergen transparency",
    body: "Listed allergens are checked conservatively, and unverified records are clearly flagged instead of assumed safe.",
    tone: "accent" as const,
  },
  {
    title: "Passwordless sign-in",
    body: "Sign in with a single-use email magic link backed by Supabase Auth and an isolated internal customer profile.",
    tone: "neutral" as const,
  },
];

export default function HomePage() {
  return (
    <div className="mx-auto max-w-5xl px-5 sm:px-8 py-14 sm:py-22">
      <div className="max-w-2xl space-y-6">
        <span className="inline-flex items-center gap-2 rounded-full border border-diet-green-border bg-diet-green-soft px-3.5 py-1 text-xs font-medium text-diet-green">
          <span className="h-1.5 w-1.5 rounded-full bg-diet-green" aria-hidden="true" />
          Dietary-aware food commerce
        </span>

        <h1 className="font-display text-4xl sm:text-[52px] font-bold tracking-[-0.03em] leading-[1.08] text-charcoal">
          Order with confidence around what you actually eat.
        </h1>

        <p className="text-base sm:text-lg text-charcoal-muted leading-relaxed max-w-xl">
          Set your dietary preferences, allergen exclusions, city, and budget once. Twiggy
          Genie carries them securely across every recommendation and checkout check.
        </p>

        <div className="flex flex-col sm:flex-row flex-wrap gap-3 pt-2">
          <Link
            href="/genie"
            className="inline-flex h-12 items-center justify-center rounded-xl bg-accent px-6 text-[15px] font-medium text-white shadow-[var(--shadow-button)] transition-colors hover:bg-accent-hover"
          >
            Ask Genie
          </Link>
          <Link
            href="/restaurants"
            className="inline-flex h-12 items-center justify-center rounded-xl border border-border-strong bg-surface px-6 text-[15px] font-medium text-charcoal transition-colors hover:bg-ivory-deep/70"
          >
            Browse restaurants
          </Link>
          <Link
            href="/login"
            className="inline-flex h-12 items-center justify-center rounded-xl border border-border bg-surface/60 px-5 text-[15px] font-medium text-charcoal-muted transition-colors hover:bg-ivory-deep/70 hover:text-charcoal"
          >
            Sign in with magic link
          </Link>
          <Link
            href="/profile"
            className="inline-flex h-12 items-center justify-center rounded-xl px-5 text-[15px] font-medium text-charcoal-muted transition-colors hover:bg-ivory-deep/80 hover:text-charcoal"
          >
            Manage preferences
          </Link>
        </div>
      </div>

      <section aria-label="Platform principles" className="mt-16 sm:mt-20 grid grid-cols-1 md:grid-cols-3 gap-4 sm:gap-5">
        {PILLARS.map((pillar) => (
          <Card key={pillar.title} className="p-6 space-y-3">
            <span
              aria-hidden="true"
              className={[
                "inline-block h-2 w-2 rounded-full",
                pillar.tone === "green"
                  ? "bg-diet-green"
                  : pillar.tone === "accent"
                    ? "bg-accent"
                    : "bg-charcoal-subtle",
              ].join(" ")}
            />
            <h2 className="font-display text-base font-semibold tracking-[-0.015em] text-charcoal">
              {pillar.title}
            </h2>
            <p className="text-sm text-charcoal-muted leading-relaxed">{pillar.body}</p>
          </Card>
        ))}
      </section>
    </div>
  );
}
