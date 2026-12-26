"use client";

import { createClient, type SupabaseClient } from "@supabase/supabase-js";
import { getPublicConfig } from "@/lib/env";

let browserClient: SupabaseClient | null = null;
let cachedConfigKey: string | null = null;

/**
 * Returns a browser-only singleton Supabase client using public configuration.
 * Returns null during SSR or when required NEXT_PUBLIC_* variables are missing.
 */
export function getSupabaseBrowserClient(): SupabaseClient | null {
  if (typeof window === "undefined") {
    return null;
  }

  const { config } = getPublicConfig();
  if (!config) {
    return null;
  }

  const configKey = `${config.supabaseUrl}|${config.supabasePublishableKey}`;
  if (browserClient && cachedConfigKey === configKey) {
    return browserClient;
  }

  browserClient = createClient(config.supabaseUrl, config.supabasePublishableKey, {
    auth: {
      persistSession: true,
      autoRefreshToken: true,
      // AuthCallbackClient owns /auth/callback exchange explicitly so PKCE codes are consumed once.
      detectSessionInUrl: false,
      flowType: "pkce",
      storageKey: "twiggy-genie-auth",
    },
  });
  cachedConfigKey = configKey;
  return browserClient;
}
