"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import type { Session, User } from "@supabase/supabase-js";
import { getPublicConfig } from "@/lib/env";
import { getSupabaseBrowserClient } from "@/lib/supabase/client";

export type AuthStatus = "loading" | "authenticated" | "unauthenticated" | "misconfigured";

interface AuthContextValue {
  status: AuthStatus;
  session: Session | null;
  user: User | null;
  missingConfig: string[];
  getAccessToken: () => Promise<string | null>;
  signInWithMagicLink: (
    email: string,
    nextPath?: string,
  ) => Promise<{ ok: boolean; errorMessage?: string }>;
  signOut: () => Promise<void>;
  refreshSession: () => Promise<Session | null>;
  syncSession: (nextSession: Session | null) => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

function mapSupabaseAuthError(errorMessage: string | undefined): string {
  const lower = (errorMessage || "").toLowerCase();
  if (lower.includes("rate limit") || lower.includes("too many")) {
    return "Too many sign-in links were requested. Please wait a moment and try again.";
  }
  if (lower.includes("invalid email") || lower.includes("unable to validate email")) {
    return "Please enter a valid email address.";
  }
  if (lower.includes("redirect")) {
    return "Sign-in redirect URL is not currently allowed for this environment.";
  }
  return "We could not send a sign-in link right now. Please try again in a moment.";
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [{ config: initialConfig, missing: initialMissing }] = useState(() => getPublicConfig());
  const [status, setStatus] = useState<AuthStatus>(() =>
    initialConfig ? "loading" : "misconfigured",
  );
  const [session, setSession] = useState<Session | null>(null);
  const [missingConfig] = useState<string[]>(initialMissing);

  useEffect(() => {
    if (!initialConfig) {
      return;
    }

    const client = getSupabaseBrowserClient();
    if (!client) {
      return;
    }

    let active = true;

    client.auth
      .getSession()
      .then(({ data, error }) => {
        if (!active) return;
        if (error || !data.session) {
          setSession(null);
          setStatus("unauthenticated");
          return;
        }
        setSession(data.session);
        setStatus("authenticated");
      })
      .catch(() => {
        if (!active) return;
        setSession(null);
        setStatus("unauthenticated");
      });

    const { data: subscriptionData } = client.auth.onAuthStateChange((_event, nextSession) => {
      if (!active) return;
      setSession(nextSession);
      setStatus(nextSession ? "authenticated" : "unauthenticated");
    });

    return () => {
      active = false;
      subscriptionData.subscription.unsubscribe();
    };
  }, [initialConfig]);

  const syncSession = useCallback((nextSession: Session | null): void => {
    setSession(nextSession);
    setStatus(nextSession ? "authenticated" : "unauthenticated");
  }, []);

  const refreshSession = useCallback(async (): Promise<Session | null> => {
    const client = getSupabaseBrowserClient();
    if (!client) return null;
    const { data, error } = await client.auth.refreshSession();
    if (error || !data.session) {
      setSession(null);
      setStatus("unauthenticated");
      return null;
    }
    setSession(data.session);
    setStatus("authenticated");
    return data.session;
  }, []);

  const getAccessToken = useCallback(async (): Promise<string | null> => {
    const client = getSupabaseBrowserClient();
    if (!client) return null;

    const { data, error } = await client.auth.getSession();
    if (error || !data.session) {
      return null;
    }

    // Proactively refresh if token expires within the next 60 seconds.
    const expiresAtMs = (data.session.expires_at ?? 0) * 1000;
    if (expiresAtMs > 0 && expiresAtMs - Date.now() < 60_000) {
      const refreshed = await client.auth.refreshSession();
      if (!refreshed.error && refreshed.data.session?.access_token) {
        return refreshed.data.session.access_token;
      }
      return null;
    }

    return data.session.access_token ?? null;
  }, []);

  const signInWithMagicLink = useCallback(
    async (
      email: string,
      nextPath?: string,
    ): Promise<{ ok: boolean; errorMessage?: string }> => {
      const client = getSupabaseBrowserClient();
      if (!client) {
        return {
          ok: false,
          errorMessage: "Authentication is not configured for this environment.",
        };
      }

      const cleanedEmail = email.trim().toLowerCase();
      const callbackUrl = new URL("/auth/callback", window.location.origin);
      if (nextPath && nextPath.startsWith("/") && !nextPath.startsWith("//")) {
        callbackUrl.searchParams.set("next", nextPath);
      }

      const { error } = await client.auth.signInWithOtp({
        email: cleanedEmail,
        options: {
          shouldCreateUser: true,
          emailRedirectTo: callbackUrl.toString(),
        },
      });

      if (error) {
        return {
          ok: false,
          errorMessage: mapSupabaseAuthError(error.message),
        };
      }
      return { ok: true };
    },
    [],
  );

  const signOut = useCallback(async (): Promise<void> => {
    const client = getSupabaseBrowserClient();
    if (client) {
      await client.auth.signOut({ scope: "local" }).catch(() => {
        // Clear local state regardless of network outcome.
      });
    }
    setSession(null);
    setStatus("unauthenticated");
  }, []);

  const value = useMemo<AuthContextValue>(
    () => ({
      status,
      session,
      user: session?.user ?? null,
      missingConfig,
      getAccessToken,
      signInWithMagicLink,
      signOut,
      refreshSession,
      syncSession,
    }),
    [
      status,
      session,
      missingConfig,
      getAccessToken,
      signInWithMagicLink,
      signOut,
      refreshSession,
      syncSession,
    ],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used within an AuthProvider.");
  }
  return ctx;
}
