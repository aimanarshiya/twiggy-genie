import { apiRequest, type AccessTokenProvider } from "./client";
import type { AuthenticatedUser, ProfileUpdateRequest } from "./types";

/**
 * Fetches the authenticated customer identity and persisted preference profile.
 * Maps the Supabase user to the internal Twiggy Genie user on the backend.
 */
export function getMe(
  getAccessToken: AccessTokenProvider,
  signal?: AbortSignal,
): Promise<AuthenticatedUser> {
  return apiRequest<AuthenticatedUser>({
    method: "GET",
    path: "/api/auth/me",
    getAccessToken,
    signal,
  });
}

/**
 * Partially updates the authenticated customer's preferences.
 * Only keys present on `payload` are sent; omitted fields stay unchanged.
 */
export function updateMe(
  getAccessToken: AccessTokenProvider,
  payload: ProfileUpdateRequest,
): Promise<AuthenticatedUser> {
  return apiRequest<AuthenticatedUser>({
    method: "PATCH",
    path: "/api/auth/me",
    body: payload,
    getAccessToken,
  });
}
