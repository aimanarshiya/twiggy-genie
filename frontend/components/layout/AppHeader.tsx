"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { TwiggyMark } from "@/components/brand/TwiggyMark";
import { useAuth } from "@/components/auth/AuthProvider";
import { useCart } from "@/components/cart/CartProvider";
import { Button } from "@/components/ui/Button";

export function AppHeader() {
  const { status, user, signOut } = useAuth();
  const { cart, itemCount } = useCart();
  const router = useRouter();
  const [signingOut, setSigningOut] = useState(false);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  async function handleSignOut() {
    setSigningOut(true);
    try {
      await signOut();
      setMobileMenuOpen(false);
      router.replace("/login");
    } finally {
      setSigningOut(false);
    }
  }

  return (
    <header className="sticky top-0 z-30 border-b border-border/80 bg-ivory/95 backdrop-blur-sm">
      <div className="mx-auto flex h-16 max-w-6xl items-center justify-between gap-2 px-4 sm:px-6 lg:px-8">
        <Link
          href="/"
          className="flex shrink-0 items-center gap-2 rounded-lg py-1 pr-1 text-charcoal transition-opacity hover:opacity-85"
        >
          <TwiggyMark className="h-8 w-8 shrink-0" />
          <span className="font-display text-base sm:text-[17px] font-semibold tracking-[-0.02em] whitespace-nowrap">
            Twiggy <span className="text-accent">Genie</span>
          </span>
        </Link>

        {/* Desktop navigation */}
        <nav aria-label="Account navigation" className="hidden md:flex items-center gap-2.5">
          <Link
            href="/genie"
            className="inline-flex h-9 items-center gap-1.5 rounded-xl border border-accent-border bg-accent-soft px-3 text-sm font-semibold text-accent-hover transition-colors hover:bg-accent/15 whitespace-nowrap"
          >
            Ask Genie
          </Link>
          <Link
            href="/restaurants"
            className="inline-flex h-9 items-center rounded-xl px-3 text-sm font-medium text-charcoal-muted transition-colors hover:bg-ivory-deep/80 hover:text-charcoal"
          >
            Restaurants
          </Link>
          {status === "authenticated" ? (
            <>
              {itemCount > 0 && cart?.restaurant_id && (
                <Link
                  href={`/restaurants/${encodeURIComponent(cart.restaurant_id)}`}
                  aria-label={`View cart (${itemCount} ${itemCount === 1 ? "item" : "items"})`}
                  className="inline-flex h-8 items-center gap-1.5 rounded-full border border-accent-border bg-accent-soft px-2.5 text-xs font-semibold text-accent-hover transition-colors hover:bg-accent/15 whitespace-nowrap"
                >
                  <span>Cart</span>
                  <span className="inline-flex h-4 min-w-[1rem] items-center justify-center rounded-full bg-accent px-1 text-[10px] font-bold text-white tabular-nums">
                    {itemCount}
                  </span>
                </Link>
              )}
              <Link
                href="/orders"
                className="inline-flex h-9 items-center rounded-xl px-3 text-sm font-medium text-charcoal-muted transition-colors hover:bg-ivory-deep/80 hover:text-charcoal whitespace-nowrap"
              >
                Orders
              </Link>
              <Link
                href="/profile"
                className="inline-flex h-9 items-center rounded-xl px-3 text-sm font-medium text-charcoal transition-colors hover:bg-ivory-deep/80"
              >
                <span className="max-w-[180px] truncate">
                  {user?.email || "Preferences"}
                </span>
              </Link>
              <Button
                variant="secondary"
                size="sm"
                loading={signingOut}
                onClick={handleSignOut}
              >
                Sign out
              </Button>
            </>
          ) : status === "loading" ? (
            <div className="h-9 w-20 rounded-xl bg-ivory-deep/70 animate-pulse" aria-hidden="true" />
          ) : (
            <Link
              href="/login"
              className="inline-flex h-9 items-center justify-center rounded-xl bg-accent px-4 text-sm font-medium text-white shadow-[var(--shadow-button)] transition-colors hover:bg-accent-hover"
            >
              Sign in
            </Link>
          )}
        </nav>

        {/* Mobile compact actions + menu toggle */}
        <div className="flex md:hidden items-center gap-1.5 min-w-0">
          {status === "authenticated" && itemCount > 0 && cart?.restaurant_id && (
            <Link
              href={`/restaurants/${encodeURIComponent(cart.restaurant_id)}`}
              aria-label={`View cart (${itemCount} ${itemCount === 1 ? "item" : "items"})`}
              className="inline-flex h-9 items-center gap-1 rounded-full border border-accent-border bg-accent-soft px-2.5 text-xs font-semibold text-accent-hover whitespace-nowrap shrink-0"
            >
              <span>Cart</span>
              <span className="inline-flex h-4 min-w-[1rem] items-center justify-center rounded-full bg-accent px-1 text-[10px] font-bold text-white tabular-nums">
                {itemCount}
              </span>
            </Link>
          )}
          {status === "unauthenticated" && (
            <Link
              href="/login"
              className="inline-flex h-9 items-center justify-center rounded-xl bg-accent px-3.5 text-xs font-medium text-white shadow-[var(--shadow-button)] whitespace-nowrap shrink-0"
            >
              Sign in
            </Link>
          )}
          <button
            type="button"
            aria-expanded={mobileMenuOpen}
            aria-label={mobileMenuOpen ? "Close navigation menu" : "Open navigation menu"}
            onClick={() => setMobileMenuOpen((prev) => !prev)}
            className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border border-border-strong bg-surface text-charcoal transition-colors hover:bg-ivory-deep cursor-pointer"
          >
            {mobileMenuOpen ? (
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" className="h-4 w-4" aria-hidden="true">
                <path d="M6 6l12 12M18 6L6 18" />
              </svg>
            ) : (
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" className="h-4 w-4" aria-hidden="true">
                <path d="M4 7h16M4 12h16M4 17h16" />
              </svg>
            )}
          </button>
        </div>
      </div>

      {/* Mobile expandable navigation drawer */}
      {mobileMenuOpen && (
        <nav
          aria-label="Mobile navigation"
          className="md:hidden border-t border-border/80 bg-surface px-4 py-3 space-y-2 shadow-sm"
        >
          <Link
            href="/genie"
            onClick={() => setMobileMenuOpen(false)}
            className="flex h-11 items-center rounded-xl border border-accent-border bg-accent-soft px-3 text-sm font-semibold text-accent-hover"
          >
            Ask Genie
          </Link>
          <Link
            href="/restaurants"
            onClick={() => setMobileMenuOpen(false)}
            className="flex h-11 items-center rounded-xl px-3 text-sm font-medium text-charcoal hover:bg-ivory-deep/70"
          >
            Restaurants
          </Link>
          {status === "authenticated" ? (
            <>
              <Link
                href="/orders"
                onClick={() => setMobileMenuOpen(false)}
                className="flex h-11 items-center rounded-xl px-3 text-sm font-medium text-charcoal hover:bg-ivory-deep/70"
              >
                Orders
              </Link>
              <Link
                href="/profile"
                onClick={() => setMobileMenuOpen(false)}
                className="flex h-11 items-center justify-between rounded-xl px-3 text-sm font-medium text-charcoal hover:bg-ivory-deep/70 min-w-0"
              >
                <span>Preferences</span>
                {user?.email && (
                  <span className="ml-3 truncate text-xs text-charcoal-subtle">
                    {user.email}
                  </span>
                )}
              </Link>
              <div className="pt-1 border-t border-border/60">
                <Button
                  variant="secondary"
                  size="md"
                  fullWidth
                  loading={signingOut}
                  onClick={handleSignOut}
                >
                  Sign out
                </Button>
              </div>
            </>
          ) : status === "loading" ? (
            <div className="h-11 rounded-xl bg-ivory-deep/70 animate-pulse" aria-hidden="true" />
          ) : (
            <Link
              href="/login"
              onClick={() => setMobileMenuOpen(false)}
              className="flex h-11 items-center justify-center rounded-xl bg-accent px-4 text-sm font-medium text-white shadow-[var(--shadow-button)]"
            >
              Sign in with magic link
            </Link>
          )}
        </nav>
      )}
    </header>
  );
}
