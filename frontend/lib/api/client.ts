import { getApiBaseUrl } from "@/lib/env";
import { ApiError, mapErrorToUserMessage, parseApiError } from "./errors";

export type AccessTokenProvider = () => Promise<string | null>;

export type HttpMethod = "GET" | "POST" | "PATCH" | "DELETE";

export type AuthMode = "required" | "optional" | "none";

interface RequestOptions {
  method: HttpMethod;
  path: string;
  body?: unknown;
  auth?: AuthMode;
  getAccessToken?: AccessTokenProvider;
  signal?: AbortSignal;
}

/**
 * Centralized typed JSON fetch client for Twiggy Genie backend endpoints.
 * - `auth: "required"` (default): requires a valid bearer token or throws 401 TOKEN_MISSING.
 * - `auth: "optional"`: attaches the bearer token when signed in; otherwise sends a public request.
 * - `auth: "none"`: sends a public request without reading or attaching any token.
 * Explicitly disables caching (`cache: "no-store"`) and omits cookies (`credentials: "omit"`).
 */
export async function apiRequest<TResponse>(options: RequestOptions): Promise<TResponse> {
  const baseUrl = getApiBaseUrl();
  if (!baseUrl) {
    throw new ApiError({
      status: 0,
      code: "CONFIG_MISSING",
      message: "NEXT_PUBLIC_API_BASE_URL is not configured.",
      userMessage: mapErrorToUserMessage(0, "CONFIG_MISSING"),
    });
  }

  const authMode: AuthMode = options.auth ?? "required";
  let accessToken: string | null = null;

  if (authMode !== "none") {
    accessToken = options.getAccessToken ? await options.getAccessToken() : null;
    if (authMode === "required" && !accessToken) {
      throw new ApiError({
        status: 401,
        code: "TOKEN_MISSING",
        message: "No authenticated session token available.",
        userMessage: mapErrorToUserMessage(401, "TOKEN_MISSING"),
      });
    }
  }

  const headers: Record<string, string> = {
    Accept: "application/json",
  };
  if (accessToken) {
    headers.Authorization = `Bearer ${accessToken}`;
  }

  const init: RequestInit = {
    method: options.method,
    headers,
    cache: "no-store",
    credentials: "omit",
    signal: options.signal,
  };

  if (options.body !== undefined) {
    headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(options.body);
  }

  let response: Response;
  try {
    response = await fetch(`${baseUrl}${options.path}`, init);
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") {
      throw err;
    }
    throw new ApiError({
      status: 0,
      code: "NETWORK_ERROR",
      message: "Network request failed.",
      userMessage: mapErrorToUserMessage(0, "NETWORK_ERROR"),
    });
  }

  if (!response.ok) {
    throw await parseApiError(response);
  }

  if (response.status === 204 || response.headers.get("content-length") === "0") {
    return undefined as TResponse;
  }

  try {
    return (await response.json()) as TResponse;
  } catch {
    throw new ApiError({
      status: response.status,
      code: "INVALID_RESPONSE",
      message: "Server returned an unexpected non-JSON response.",
      requestId: response.headers.get("X-Request-ID"),
      userMessage: "Received an unexpected response from the server. Please try again.",
    });
  }
}
