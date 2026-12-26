export interface PublicFrontendConfig {
  supabaseUrl: string;
  supabasePublishableKey: string;
  apiBaseUrl: string;
}

export interface ConfigCheckResult {
  config: PublicFrontendConfig | null;
  missing: string[];
}

function normalizeUrl(raw: string | undefined): string | null {
  if (!raw) return null;
  const trimmed = raw.trim().replace(/\/+$/, "");
  if (!trimmed) return null;
  try {
    const parsed = new URL(trimmed);
    if (parsed.protocol !== "https:" && parsed.protocol !== "http:") {
      return null;
    }
    return trimmed;
  } catch {
    return null;
  }
}

/**
 * Reads only NEXT_PUBLIC_* browser-safe configuration.
 * Uses direct property access so Next.js can inline values into the client bundle.
 */
export function getPublicConfig(): ConfigCheckResult {
  const supabaseUrl = normalizeUrl(process.env.NEXT_PUBLIC_SUPABASE_URL);
  const rawKey = process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY?.trim() || "";
  const apiBaseUrl = normalizeUrl(process.env.NEXT_PUBLIC_API_BASE_URL);

  const missing: string[] = [];
  if (!supabaseUrl) missing.push("NEXT_PUBLIC_SUPABASE_URL");
  if (!rawKey) missing.push("NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY");
  if (!apiBaseUrl) missing.push("NEXT_PUBLIC_API_BASE_URL");

  if (missing.length > 0 || !supabaseUrl || !apiBaseUrl) {
    return { config: null, missing };
  }

  return {
    config: {
      supabaseUrl,
      supabasePublishableKey: rawKey,
      apiBaseUrl,
    },
    missing: [],
  };
}

export function getApiBaseUrl(): string | null {
  return normalizeUrl(process.env.NEXT_PUBLIC_API_BASE_URL);
}

/**
 * Ensures post-login redirect targets are strictly local relative paths.
 */
export function sanitizeNextPath(raw: string | null | undefined, fallback = "/profile"): string {
  if (!raw) return fallback;
  const trimmed = raw.trim();
  if (!trimmed.startsWith("/") || trimmed.startsWith("//") || trimmed.includes("\\")) {
    return fallback;
  }
  try {
    const base = new URL("http://localhost");
    const parsed = new URL(trimmed, base);
    if (parsed.origin !== base.origin) {
      return fallback;
    }
    return `${parsed.pathname}${parsed.search}${parsed.hash}`;
  } catch {
    return fallback;
  }
}
