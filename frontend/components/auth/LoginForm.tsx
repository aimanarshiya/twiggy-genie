"use client";

import { useEffect, useState, type FormEvent } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { useAuth } from "@/components/auth/AuthProvider";
import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { Input } from "@/components/ui/Input";
import { sanitizeNextPath } from "@/lib/env";

const RESEND_COOLDOWN_SECONDS = 45;

export function LoginForm() {
  const { status, missingConfig, signInWithMagicLink } = useAuth();
  const router = useRouter();
  const searchParams = useSearchParams();
  const nextPath = sanitizeNextPath(searchParams.get("next"), "/profile");
  const authReason = searchParams.get("reason");

  const [email, setEmail] = useState("");
  const [emailError, setEmailError] = useState<string | null>(null);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [sentTo, setSentTo] = useState<string | null>(null);
  const [cooldown, setCooldown] = useState(0);

  useEffect(() => {
    if (status === "authenticated") {
      router.replace(nextPath);
    }
  }, [status, nextPath, router]);

  useEffect(() => {
    if (cooldown <= 0) return;
    const timer = window.setInterval(() => {
      setCooldown((prev) => (prev <= 1 ? 0 : prev - 1));
    }, 1000);
    return () => window.clearInterval(timer);
  }, [cooldown]);

  function validateEmail(raw: string): string | null {
    const trimmed = raw.trim();
    if (!trimmed) return "Enter your email address to receive a sign-in link.";
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(trimmed)) {
      return "Enter a valid email address (for example, you@example.com).";
    }
    return null;
  }

  async function submitEmail(targetEmail: string) {
    setSubmitError(null);
    setEmailError(null);

    const validation = validateEmail(targetEmail);
    if (validation) {
      setEmailError(validation);
      return;
    }

    setSubmitting(true);
    try {
      const result = await signInWithMagicLink(targetEmail, nextPath);
      if (!result.ok) {
        setSubmitError(result.errorMessage || "Unable to send sign-in link.");
        return;
      }
      setSentTo(targetEmail.trim().toLowerCase());
      setCooldown(RESEND_COOLDOWN_SECONDS);
    } catch {
      setSubmitError("We could not reach the authentication service. Please try again.");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    await submitEmail(email);
  }

  return (
    <Card className="p-6 sm:p-8">
      {sentTo ? (
        <div className="space-y-5">
          <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-diet-green-soft border border-diet-green-border text-diet-green">
            <svg
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.9"
              strokeLinecap="round"
              strokeLinejoin="round"
              className="h-5 w-5"
              aria-hidden="true"
            >
              <rect x="3" y="5" width="18" height="14" rx="2.5" />
              <path d="m4 7 8 6 8-6" />
            </svg>
          </div>
          <div className="space-y-1.5">
            <h2 className="font-display text-xl font-semibold tracking-[-0.02em] text-charcoal">
              Check your inbox
            </h2>
            <p className="text-sm text-charcoal-muted leading-relaxed">
              We sent a one-time sign-in link to{" "}
              <span className="font-medium text-charcoal">{sentTo}</span>. Open it on this
              device to finish signing in.
            </p>
          </div>

          <Alert variant="info">
            Links expire shortly for your security. If you don&apos;t see the email, check your
            spam or promotions folder.
          </Alert>

          {submitError && <Alert variant="error">{submitError}</Alert>}

          <div className="flex flex-col sm:flex-row gap-2.5 pt-1">
            <Button
              variant="secondary"
              fullWidth
              disabled={cooldown > 0}
              loading={submitting}
              onClick={() => submitEmail(sentTo)}
            >
              {cooldown > 0 ? `Resend link in ${cooldown}s` : "Resend sign-in link"}
            </Button>
            <Button
              variant="ghost"
              fullWidth
              onClick={() => {
                setSentTo(null);
                setSubmitError(null);
                setCooldown(0);
              }}
            >
              Use another email
            </Button>
          </div>
        </div>
      ) : (
        <form onSubmit={handleSubmit} noValidate className="space-y-5">
          <div className="space-y-1">
            <h2 className="font-display text-xl font-semibold tracking-[-0.02em] text-charcoal">
              Sign in with email
            </h2>
            <p className="text-sm text-charcoal-muted leading-relaxed">
              No password to remember. We&apos;ll send a secure magic link to your inbox.
            </p>
          </div>

          {authReason === "expired" && (
            <Alert variant="warning">
              Your previous session expired. Request a fresh link to continue.
            </Alert>
          )}

          {status === "misconfigured" && (
            <Alert variant="warning" title="Setup required">
              Add{" "}
              <span className="font-mono text-xs">{missingConfig.join(", ")}</span> to{" "}
              <code className="font-mono text-xs">frontend/.env.local</code> to enable sign-in.
            </Alert>
          )}

          {submitError && <Alert variant="error">{submitError}</Alert>}

          <Input
            label="Email address"
            type="email"
            name="email"
            autoComplete="email"
            inputMode="email"
            placeholder="you@example.com"
            value={email}
            onChange={(event) => {
              setEmail(event.target.value);
              if (emailError) setEmailError(null);
            }}
            error={emailError ?? undefined}
            disabled={status === "misconfigured" || submitting}
            required
          />

          <Button
            type="submit"
            size="lg"
            fullWidth
            loading={submitting}
            disabled={status === "misconfigured" || status === "loading"}
          >
            Send magic link
          </Button>

          <p className="text-xs text-charcoal-subtle leading-relaxed">
            New here? We&apos;ll automatically create your Twiggy Genie account when you confirm
            your email link.
          </p>
        </form>
      )}
    </Card>
  );
}
