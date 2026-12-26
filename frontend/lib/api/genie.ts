import { apiRequest, type AccessTokenProvider } from "./client";
import type {
  GenieChatRequest,
  GenieChatResponse,
  GenieConversationDetailResponse,
  GenieConversationListResponse,
} from "./types";

/**
 * Sends a single authenticated conversational turn to POST /api/genie/chat.
 * Backend strictly enforces Supabase customer auth, profile diet/allergen
 * guardrails, tool allowlisting, and persistent idempotency.
 */
export function sendGenieMessage(
  getAccessToken: AccessTokenProvider,
  payload: GenieChatRequest,
  signal?: AbortSignal,
): Promise<GenieChatResponse> {
  const body: GenieChatRequest = {
    message: payload.message,
  };
  if (payload.conversation_id) {
    body.conversation_id = payload.conversation_id;
  }
  if (payload.client_message_id) {
    body.client_message_id = payload.client_message_id;
  }

  return apiRequest<GenieChatResponse>({
    method: "POST",
    path: "/api/genie/chat",
    body,
    auth: "required",
    getAccessToken,
    signal,
  });
}

/** Lists persisted Genie conversations owned by the authenticated customer. */
export function listGenieConversations(
  getAccessToken: AccessTokenProvider,
  params: { page?: number; page_size?: number } = {},
  signal?: AbortSignal,
): Promise<GenieConversationListResponse> {
  const qs = new URLSearchParams();
  if (params.page !== undefined) qs.set("page", String(params.page));
  if (params.page_size !== undefined) qs.set("page_size", String(params.page_size));
  const suffix = qs.toString() ? `?${qs.toString()}` : "";

  return apiRequest<GenieConversationListResponse>({
    method: "GET",
    path: `/api/genie/conversations${suffix}`,
    auth: "required",
    getAccessToken,
    signal,
  });
}

/** Reads an owned conversation and its ordered message transcript. */
export function getGenieConversation(
  getAccessToken: AccessTokenProvider,
  conversationId: string,
  options: { limit?: number; signal?: AbortSignal } = {},
): Promise<GenieConversationDetailResponse> {
  const safeId = encodeURIComponent(conversationId.trim());
  const qs = new URLSearchParams();
  if (options.limit !== undefined) qs.set("limit", String(options.limit));
  const suffix = qs.toString() ? `?${qs.toString()}` : "";

  return apiRequest<GenieConversationDetailResponse>({
    method: "GET",
    path: `/api/genie/conversations/${safeId}${suffix}`,
    auth: "required",
    getAccessToken,
    signal: options.signal,
  });
}

/** Hard-deletes an owned conversation (returns 204 No Content). */
export function deleteGenieConversation(
  getAccessToken: AccessTokenProvider,
  conversationId: string,
): Promise<void> {
  const safeId = encodeURIComponent(conversationId.trim());
  return apiRequest<void>({
    method: "DELETE",
    path: `/api/genie/conversations/${safeId}`,
    auth: "required",
    getAccessToken,
  });
}
