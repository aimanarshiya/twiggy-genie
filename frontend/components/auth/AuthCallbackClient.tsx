"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { useAuth } from "@/components/auth/AuthProvider";
import { Alert } from "@/components/ui/Alert";
import { Card } from "@/components/ui/Card";
import { Spinner } from "@/components/ui/Spinner";
import { sanitizeNextPath } from "@/lib/env";
import { getSupabaseBrowserClient } from "@/lib/supabase/client";

type CallbackState = "verifying" | "success" | "error";

const SUPPORTED_OTP_TYPES = new Set(["magiclink", "signup", "email"]);

function safeAuthFailureMessage(rawCode: string | null, rawDesc: string | null): string {
  const combined = `${rawCode || ""} ${rawDesc || ""}`.toLowerCase();
  if (combined.includes("pkce_code_verifier_not_found") || combined.includes("code verifier")) {
    return "This sign-in link could not be verified in this browser. Open the link on the same browser where you requested it, or request a new magic link.";
  }
  if (combined.includes("expired") || combined.includes("otp_expired")) {
    return "This sign-in link has expired. Please request a fresh magic link.";
  }
  if (combined.includes("access_denied") || combined.includes("invalid")) {
    return "This sign-in link is invalid or has already been used. Please request a new one.";
  }
  return "We could not complete sign-in from this link. Please request a new magic link.";
}

function scrubUrlBar(targetPathname: string) {
  window.history.replaceState({}, document.title, targetPathname);
}

export function AuthCallbackClient() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { status: authStatus, user: activeUser, syncSession } = useAuth();
  const [state, setState] = useState<CallbackState>("verifying");
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [hadCallbackParams, setHadCallbackParams] = useState(true);
  const handledRef = useRef(false);

  useEffect(() => {
    if (handledRef.current) return;
    handledRef.current = true;

    const nextPath = sanitizeNextPath(searchParams.get("next"), "/profile");
    const code = searchParams.get("code");
    const tokenHash = searchParams.get("token_hash");
    const otpType = searchParams.get("type");

    async function completeAuth() {
      await Promise.resolve();

      const hashParams = new URLSearchParams(
        window.location.hash.startsWith("#") ? window.location.hash.slice(1) : "",
      );

      const urlError = searchParams.get("error") || hashParams.get("error");
      const urlErrorCode = searchParams.get("error_code") || hashParams.get("error_code");
      const urlErrorDesc =
        searchParams.get("error_description") || hashParams.get("error_description");

      if (urlError || urlErrorCode) {
        scrubUrlBar(window.location.pathname);
        setErrorMessage(safeAuthFailureMessage(urlErrorCode || urlError, urlErrorDesc));
        setState("error");
        return;
      }

      const hasPkceCode = Boolean(code && code.trim());
      const hasOtpToken = Boolean(tokenHash && otpType && SUPPORTED_OTP_TYPES.has(otpType));

      // Do NOT treat a pre-existing session as proof that a new magic link succeeded.
      if (!hasPkceCode && !hasOtpToken) {
        scrubUrlBar(window.location.pathname);
        setHadCallbackParams(false);
        setErrorMessage(
          "No valid sign-in parameters were found in this link. Please request a fresh magic link.",
        );
        setState("error");
        return;
      }

      const client = getSupabaseBrowserClient();
      if (!client) {
        scrubUrlBar(window.location.pathname);
        setErrorMessage("Authentication is not configured for this environment.");
        setState("error");
        return;
      }

      try {
        let verifiedSession = null;
        if (hasPkceCode && code) {
          const { data, error } = await client.auth.exchangeCodeForSession(code);
          scrubUrlBar(window.location.pathname);
          if (error || !data.session) {
            setErrorMessage(safeAuthFailureMessage(error?.code ?? null, error?.message ?? null));
            setState("error");
            return;
          }
          verifiedSession = data.session;
        } else if (hasOtpToken && tokenHash && otpType) {
          const { data, error } = await client.auth.verifyOtp({
            token_hash: tokenHash,
            type: otpType as "magiclink" | "signup" | "email",
          });
          scrubUrlBar(window.location.pathname);
          if (error || !data.session) {
            setErrorMessage(safeAuthFailureMessage(error?.code ?? null, error?.message ?? null));
            setState("error");
            return;
          }
          verifiedSession = data.session;
        }

        // Synchronize global auth state immediately before redirecting to protected routes.
        if (verifiedSession) {
          syncSession(verifiedSession);
        }
        setState("success");
        router.replace(nextPath);
      } catch {
        scrubUrlBar(window.location.pathname);
        setErrorMessage("We could not verify this sign-in link. Please request a new one.");
        setState("error");
      }
    }

    void completeAuth();
  }, [router, searchParams, syncSession]);

  const hasExistingSession = authStatus === "authenticated" && Boolean(activeUser);

  return (
    <Card className="p-6 sm:p-8 space-y-5">
      {state === "verifying" && (
        <div className="py-4 flex flex-col items-center text-center gap-3">
          <Spinner size="lg" className="text-accent" />
          <div className="space-y-1">
            <h1 className="font-display text-lg font-semibold text-charcoal">
              Verifying your sign-in link
            </h1>
            <p className="text-sm text-charcoal-muted">
              Just a moment while we establish your secure session.
            </p>
          </div>
        </div>
      )}

      {state === "success" && (
        <div className="py-4 flex flex-col items-center text-center gap-3">
          <div className="flex h-11 w-11 items-center justify-center rounded-full bg-diet-green-soft border border-diet-green-border text-diet-green">
            <svg
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2.2"
              strokeLinecap="round"
              strokeLinejoin="round"
              className="h-5 w-5"
              aria-hidden="true"
            >
              <path d="M5 12.5 9.5 17 19 7.5" />
            </svg>
          </div>
          <div className="space-y-1">
            <h1 className="font-display text-lg font-semibold text-charcoal">
              You&apos;re signed in
            </h1>
            <p className="text-sm text-charcoal-muted">Taking you to your preferences…</p>
          </div>
        </div>
      )}

      {state === "error" && (
        <div className="space-y-5">
          <div className="space-y-1">
            <h1 className="font-display text-xl font-semibold text-charcoal">
              {hadCallbackParams
                ? "Sign-in link couldn't be verified"
                : "Missing sign-in link details"}
            </h1>
            <p className="text-sm text-charcoal-muted">
              Magic links are single-use and expire quickly to protect your account.
            </p>
          </div>

          <Alert variant="error">
            {errorMessage || "Please request a new sign-in link."}
          </Alert>

          {hasExistingSession && (
            <Alert variant="info" title="Your existing session is still active">
              You are still signed in as{" "}
              <span className="font-medium text-charcoal">
                {activeUser?.email || "your account"}
              </span>
              . This failed link did not change your current session.
            </Alert>
          )}

          <div className="flex flex-col gap-2.5">
            {hasExistingSession && (
              <Link
                href="/profile"
                className="inline-flex h-11 w-full items-center justify-center rounded-xl border border-border-strong bg-surface px-5 text-sm font-medium text-charcoal transition-colors hover:bg-ivory-deep/70"
              >
                Continue to preferences
              </Link>
            )}
            <Link
              href="/login"
              className="inline-flex h-11 w-full items-center justify-center rounded-xl bg-accent px-5 text-sm font-medium text-white shadow-[var(--shadow-button)] transition-colors hover:bg-accent-hover"
            >
              Request a new magic link
            </Link>
          </div>
        </div>
      )}
    </Card>
  );
}
