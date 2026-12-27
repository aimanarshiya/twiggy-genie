"use client";

import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type KeyboardEvent,
} from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useAuth } from "@/components/auth/AuthProvider";
import { useCart } from "@/components/cart/CartProvider";
import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import { Spinner } from "@/components/ui/Spinner";
import { getMe } from "@/lib/api/auth";
import { isApiError } from "@/lib/api/errors";
import {
  deleteGenieConversation,
  getGenieConversation,
  listGenieConversations,
  sendGenieMessage,
} from "@/lib/api/genie";
import type {
  GenieChatResponse,
  GenieConversationSummary,
  GenieMessageOut,
  UserProfile,
} from "@/lib/api/types";
import { formatAllergenLabel } from "@/lib/catalog/constants";
import { GenieConversationSidebar } from "./GenieConversationSidebar";
import { GenieMessageCard, type GenieRenderMessage } from "./GenieMessageCard";

const MAX_MESSAGE_CHARS = 2000;

const SUGGESTED_PROMPTS = [
  {
    title: "Spicy dish search",
    prompt: "I want something very spicy within my budget.",
  },
  {
    title: "Find South Indian food",
    prompt: "Find top-rated South Indian restaurants in my city.",
  },
  {
    title: "Review my cart",
    prompt: "What is currently in my cart?",
  },
  {
    title: "Preview my order",
    prompt: "Preview my current order and check it against my dietary preferences and budget.",
  },
];

const CART_MUTATING_TOOLS = new Set([
  "add_to_cart",
  "update_cart_item",
  "remove_cart_item",
]);

function generateClientMessageId(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `msg-${Date.now()}-${Math.random().toString(36).slice(2, 12)}`;
}

function mapPersistedMessage(msg: GenieMessageOut): GenieRenderMessage {
  const cards = msg.cards ?? {};
  return {
    id: msg.id,
    role: msg.role,
    content: msg.content,
    restaurants: Array.isArray(cards.restaurants) ? cards.restaurants : [],
    dishes: Array.isArray(cards.dishes) ? cards.dishes : [],
    order_preview: cards.order_preview ?? null,
    orders: Array.isArray(cards.orders) ? cards.orders : [],
    tool_calls: msg.tool_calls ?? [],
    pending_actions: msg.pending_actions ?? [],
    warnings: msg.warnings ?? [],
    prompt_injection_detected: msg.prompt_injection_detected,
    model: msg.model,
    created_at: msg.created_at,
  };
}

function formatDietBadge(diet: UserProfile["diet"]): string | null {
  switch (diet) {
    case "veg":
      return "Vegetarian";
    case "jain":
      return "Jain";
    case "egg":
      return "Eggetarian";
    case "nonveg":
      return "Non-veg";
    default:
      return null;
  }
}

interface FailedAttempt {
  text: string;
  clientMessageId: string;
  conversationId: string | null;
  message: string;
  requestId: string | null;
}

export function GenieWorkspace() {
  const { status: authStatus, user, getAccessToken, refreshSession } = useAuth();
  const activeUserId = authStatus === "authenticated" ? (user?.id ?? null) : null;
  const { cart, itemCount, refreshCart } = useCart();
  const router = useRouter();
  const searchParams = useSearchParams();
  const urlConversationId = searchParams.get("c")?.trim() || null;

  const [profile, setProfile] = useState<UserProfile | null>(null);
  const [profileReady, setProfileReady] = useState(false);
  const [conversations, setConversations] = useState<GenieConversationSummary[]>([]);
  const [convsLoading, setConvsLoading] = useState(true);
  const [convsError, setConvsError] = useState<{ message: string; requestId: string | null } | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);

  const [activeConversationId, setActiveConversationId] = useState<string | null>(urlConversationId);
  const [messages, setMessages] = useState<GenieRenderMessage[]>([]);
  const [threadLoading, setThreadLoading] = useState(Boolean(urlConversationId));
  const [threadError, setThreadError] = useState<{ message: string; requestId: string | null } | null>(null);

  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [failedAttempt, setFailedAttempt] = useState<FailedAttempt | null>(null);
  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false);
  const [lastDisclaimer, setLastDisclaimer] = useState<string | null>(null);

  const threadRequestSeqRef = useRef(0);
  const justCreatedConvIdRef = useRef<string | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);

  // Sync URL query param safely with activeConversationId
  const setUrlConversation = useCallback(
    (conversationId: string | null) => {
      if (conversationId) {
        router.replace(`/genie?c=${encodeURIComponent(conversationId)}`, { scroll: false });
      } else {
        router.replace("/genie", { scroll: false });
      }
    },
    [router],
  );

  // Load saved customer profile once auth settles (single transient retry) before Genie starts.
  useEffect(() => {
    if (!activeUserId) {
      return;
    }
    const controller = new AbortController();
    let active = true;

    async function loadProfile() {
      for (let attempt = 0; attempt < 2; attempt += 1) {
        try {
          const me = await getMe(getAccessToken, controller.signal);
          if (!active || controller.signal.aborted) return;
          setProfile(me.profile);
          setProfileReady(true);
          return;
        } catch (err: unknown) {
          if (!active || controller.signal.aborted) return;
          if (err instanceof DOMException && err.name === "AbortError") return;
          const transient =
            isApiError(err)
            && (err.code === "NETWORK_ERROR" || err.code === "TOKEN_MISSING" || err.status >= 500);
          if (attempt === 0 && transient) {
            if (isApiError(err) && err.code === "TOKEN_MISSING") {
              await refreshSession();
            }
            await new Promise((resolve) => window.setTimeout(resolve, 650));
            continue;
          }
          setProfileReady(true);
          return;
        }
      }
    }

    void Promise.resolve().then(() => {
      if (!active || controller.signal.aborted) return;
      setProfileReady(false);
      void loadProfile();
    });

    return () => {
      active = false;
      controller.abort();
    };
  }, [activeUserId, getAccessToken, refreshSession]);

  const loadConversations = useCallback(async () => {
    setConvsLoading(true);
    setConvsError(null);
    try {
      const data = await listGenieConversations(getAccessToken, { page: 1, page_size: 30 });
      setConversations(data.items);
    } catch (err) {
      if (isApiError(err)) {
        setConvsError({ message: err.userMessage, requestId: err.requestId });
      } else {
        setConvsError({
          message: "Could not load your saved conversations.",
          requestId: null,
        });
      }
    } finally {
      setConvsLoading(false);
    }
  }, [getAccessToken]);

  useEffect(() => {
    if (!activeUserId) {
      return;
    }
    const controller = new AbortController();
    listGenieConversations(getAccessToken, { page: 1, page_size: 30 }, controller.signal)
      .then((data) => {
        if (controller.signal.aborted) return;
        setConversations(data.items);
        setConvsError(null);
      })
      .catch((err: unknown) => {
        if (controller.signal.aborted) return;
        if (err instanceof DOMException && err.name === "AbortError") return;
        if (isApiError(err)) {
          setConvsError({ message: err.userMessage, requestId: err.requestId });
        } else {
          setConvsError({
            message: "Could not load your saved conversations.",
            requestId: null,
          });
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setConvsLoading(false);
        }
      });
    return () => controller.abort();
  }, [activeUserId, getAccessToken]);

  const loadConversationThread = useCallback(
    async (conversationId: string) => {
      const seq = ++threadRequestSeqRef.current;
      setThreadLoading(true);
      setThreadError(null);
      setFailedAttempt(null);
      try {
        const detail = await getGenieConversation(getAccessToken, conversationId, { limit: 100 });
        if (threadRequestSeqRef.current !== seq) return;
        setActiveConversationId(detail.conversation.id);
        setMessages(detail.messages.map(mapPersistedMessage));
      } catch (err) {
        if (threadRequestSeqRef.current !== seq) return;
        setMessages([]);
        if (isApiError(err)) {
          setThreadError({ message: err.userMessage, requestId: err.requestId });
          if (err.code === "CONVERSATION_NOT_FOUND") {
            setActiveConversationId(null);
            setUrlConversation(null);
          }
        } else {
          setThreadError({
            message: "We could not load that conversation. Please try again.",
            requestId: null,
          });
        }
      } finally {
        if (threadRequestSeqRef.current === seq) {
          setThreadLoading(false);
        }
      }
    },
    [getAccessToken, setUrlConversation],
  );

  // Follow ?c= URL parameter on initial load or browser navigation
  useEffect(() => {
    if (!urlConversationId) {
      return;
    }
    if (justCreatedConvIdRef.current === urlConversationId) {
      justCreatedConvIdRef.current = null;
      return;
    }
    const controller = new AbortController();
    const seq = ++threadRequestSeqRef.current;

    void Promise.resolve().then(() => {
      if (controller.signal.aborted || threadRequestSeqRef.current !== seq) return;
      setThreadLoading(true);
      setThreadError(null);
      setFailedAttempt(null);
    });

    getGenieConversation(getAccessToken, urlConversationId, { limit: 100, signal: controller.signal })
      .then((detail) => {
        if (controller.signal.aborted || threadRequestSeqRef.current !== seq) return;
        setActiveConversationId(detail.conversation.id);
        setMessages(detail.messages.map(mapPersistedMessage));
      })
      .catch((err: unknown) => {
        if (controller.signal.aborted || threadRequestSeqRef.current !== seq) return;
        if (err instanceof DOMException && err.name === "AbortError") return;
        setMessages([]);
        if (isApiError(err)) {
          setThreadError({ message: err.userMessage, requestId: err.requestId });
          if (err.code === "CONVERSATION_NOT_FOUND") {
            setActiveConversationId(null);
            setUrlConversation(null);
          }
        } else {
          setThreadError({
            message: "We could not load that conversation. Please try again.",
            requestId: null,
          });
        }
      })
      .finally(() => {
        if (!controller.signal.aborted && threadRequestSeqRef.current === seq) {
          setThreadLoading(false);
        }
      });

    return () => controller.abort();
  }, [urlConversationId, getAccessToken, setUrlConversation]);

  // Smoothly scroll newest turn into view
  useEffect(() => {
    if (messages.length > 0 || sending) {
      bottomRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
    }
  }, [messages.length, sending]);

  const handleNewChat = useCallback(() => {
    threadRequestSeqRef.current += 1;
    justCreatedConvIdRef.current = null;
    setActiveConversationId(null);
    setMessages([]);
    setThreadError(null);
    setThreadLoading(false);
    setFailedAttempt(null);
    setLastDisclaimer(null);
    setUrlConversation(null);
    textareaRef.current?.focus();
  }, [setUrlConversation]);

  const handleSelectConversation = useCallback(
    (conversationId: string) => {
      if (conversationId === activeConversationId && !threadError) return;
      setUrlConversation(conversationId);
      void loadConversationThread(conversationId);
    },
    [activeConversationId, threadError, setUrlConversation, loadConversationThread],
  );

  const handleDeleteConversation = useCallback(
    async (conversationId: string) => {
      setDeletingId(conversationId);
      setConvsError(null);
      try {
        await deleteGenieConversation(getAccessToken, conversationId);
        setConversations((prev) => prev.filter((item) => item.id !== conversationId));
        if (activeConversationId === conversationId) {
          handleNewChat();
        }
      } catch (err) {
        if (isApiError(err)) {
          setConvsError({ message: err.userMessage, requestId: err.requestId });
        } else {
          setConvsError({
            message: "Could not delete that conversation. Please try again.",
            requestId: null,
          });
        }
      } finally {
        setDeletingId(null);
      }
    },
    [getAccessToken, activeConversationId, handleNewChat],
  );

  const shouldRefreshCartAfterTurn = useCallback((res: GenieChatResponse): boolean => {
    if (res.cart !== null) return true;
    return res.tool_calls.some(
      (tc) => tc.status === "ok" && CART_MUTATING_TOOLS.has(tc.tool_name),
    );
  }, []);

  const executeSend = useCallback(
    async (rawText: string, reuseClientMessageId?: string, targetConvId?: string | null) => {
      const text = rawText.trim();
      if (!text || sending) return;

      const clientMessageId = reuseClientMessageId ?? generateClientMessageId();
      const conversationId = targetConvId !== undefined ? targetConvId : activeConversationId;
      const tempUserId = `pending-user-${clientMessageId}`;

      setSending(true);
      setFailedAttempt(null);
      setThreadError(null);

      // Optimistically show customer message (removed cleanly on failure for safe retry)
      setMessages((prev) => [
        ...prev,
        {
          id: tempUserId,
          role: "user",
          content: text,
        },
      ]);

      try {
        const res = await sendGenieMessage(getAccessToken, {
          message: text,
          conversation_id: conversationId,
          client_message_id: clientMessageId,
        });

        setLastDisclaimer(res.data_disclaimer);

        const assistantMsg: GenieRenderMessage = {
          id: `assistant-${res.client_message_id ?? clientMessageId}-${Date.now()}`,
          role: "assistant",
          content: res.assistant_message,
          deduplicated: res.deduplicated,
          restaurants: res.restaurants,
          dishes: res.dishes,
          order_preview: res.order_preview,
          orders: res.orders,
          tool_calls: res.tool_calls,
          pending_actions: res.pending_actions,
          warnings: res.warnings,
          prompt_injection_detected: res.prompt_injection_detected,
          model: res.model,
        };

        setMessages((prev) => [...prev, assistantMsg]);

        if (res.conversation_id) {
          const isNew = res.conversation_id !== activeConversationId;
          setActiveConversationId(res.conversation_id);
          if (isNew) {
            justCreatedConvIdRef.current = res.conversation_id;
            setUrlConversation(res.conversation_id);
          }
          // Refresh sidebar titles, message counts, and timestamps from backend
          void loadConversations();
        }

        if (shouldRefreshCartAfterTurn(res)) {
          void refreshCart();
        }
      } catch (err) {
        // Remove optimistic user message so Retry does not double-display it
        setMessages((prev) => prev.filter((item) => item.id !== tempUserId));
        setInput((current) => current || text);

        if (isApiError(err)) {
          setFailedAttempt({
            text,
            clientMessageId,
            conversationId,
            message: err.userMessage,
            requestId: err.requestId,
          });
        } else {
          setFailedAttempt({
            text,
            clientMessageId,
            conversationId,
            message: "We could not send your message. Please retry in a moment.",
            requestId: null,
          });
        }
      } finally {
        setSending(false);
      }
    },
    [
      activeConversationId,
      getAccessToken,
      loadConversations,
      refreshCart,
      sending,
      setUrlConversation,
      shouldRefreshCartAfterTurn,
    ],
  );

  function handleSubmit() {
    const trimmed = input.trim();
    if (!trimmed || sending || trimmed.length > MAX_MESSAGE_CHARS) return;
    setInput("");
    void executeSend(trimmed);
  }

  function handleComposerKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      handleSubmit();
    }
  }

  function handleRetryFailed() {
    if (!failedAttempt || sending) return;
    const attempt = failedAttempt;
    if (input.trim() === attempt.text) {
      setInput("");
    }
    void executeSend(attempt.text, attempt.clientMessageId, attempt.conversationId);
  }

  const dietBadge = useMemo(() => formatDietBadge(profile?.diet ?? null), [profile]);
  const hasRestrictions =
    Boolean(dietBadge) || Boolean(profile?.allergens.length) || Boolean(profile?.city) || Boolean(profile?.budget);

  return (
    <div className="mx-auto max-w-6xl px-3 sm:px-6 lg:px-8 py-4 sm:py-6 overflow-x-clip">
      <div className="flex flex-col lg:flex-row gap-4 lg:gap-6 items-stretch min-w-0">
        <GenieConversationSidebar
          mobileOpen={mobileSidebarOpen}
          onCloseMobile={() => setMobileSidebarOpen(false)}
          conversations={conversations}
          activeConversationId={activeConversationId}
          loading={convsLoading}
          error={convsError}
          deletingId={deletingId}
          onRetryLoad={() => void loadConversations()}
          onNewChat={handleNewChat}
          onSelectConversation={handleSelectConversation}
          onDeleteConversation={handleDeleteConversation}
        />

        {/* Main chat column */}
        <section
          aria-label="Twiggy Genie assistant"
          className="flex-1 min-w-0 flex flex-col surface-card rounded-2xl overflow-hidden min-h-[calc(100dvh-7.5rem)]"
        >
          {/* Top toolbar */}
          <div className="border-b border-border/80 bg-surface/95 px-4 sm:px-5 py-3 space-y-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2 min-w-0">
              <div className="flex items-center gap-2 min-w-0">
                <button
                  type="button"
                  onClick={() => setMobileSidebarOpen(true)}
                  aria-label="Open conversation history"
                  className="lg:hidden inline-flex h-9 items-center gap-1.5 rounded-xl border border-border-strong bg-ivory/70 px-2.5 text-xs font-medium text-charcoal hover:bg-ivory-deep cursor-pointer shrink-0"
                >
                  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" className="h-3.5 w-3.5" aria-hidden="true">
                    <path d="M4 7h16M4 12h12M4 17h8" />
                  </svg>
                  History
                </button>
                <div className="min-w-0">
                  <h1 className="font-display text-base sm:text-lg font-semibold tracking-[-0.02em] text-charcoal truncate">
                    Ask Genie
                  </h1>
                  <p className="text-[11px] text-charcoal-subtle hidden sm:block">
                    Grounded food discovery, dietary-safe menus, cart edits &amp; confirmed ordering
                  </p>
                </div>
              </div>

              <div className="flex items-center gap-2 shrink-0">
                {itemCount > 0 && cart?.restaurant_id && (
                  <Link
                    href={`/restaurants/${encodeURIComponent(cart.restaurant_id)}`}
                    className="inline-flex h-8 items-center gap-1.5 rounded-full border border-accent-border bg-accent-soft px-2.5 text-xs font-semibold text-accent-hover hover:bg-accent/15 whitespace-nowrap"
                  >
                    <span>Cart ({itemCount})</span>
                    <span className="tabular-nums">· ₹{cart.subtotal.amount_inr}</span>
                  </Link>
                )}
                <Link
                  href="/orders"
                  className="inline-flex h-8 items-center rounded-xl border border-border-strong bg-surface px-2.5 text-xs font-medium text-charcoal hover:bg-ivory-deep/70 whitespace-nowrap"
                >
                  Orders
                </Link>
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={handleNewChat}
                  className="lg:hidden h-8 px-2.5 text-xs"
                >
                  New
                </Button>
              </div>
            </div>

            {/* Active profile guardrails summary */}
            {hasRestrictions && (
              <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
                <span className="text-charcoal-subtle font-medium mr-0.5">
                  Active guardrails:
                </span>
                {dietBadge && (
                  <span className="rounded-full border border-diet-green-border bg-diet-green-soft px-2 py-0.5 font-medium text-diet-green">
                    {dietBadge}
                  </span>
                )}
                {profile?.allergens.map((token) => (
                  <span
                    key={token}
                    className="rounded-full border border-warn-border bg-warn-soft px-2 py-0.5 font-medium text-warn"
                  >
                    No {formatAllergenLabel(token)}
                  </span>
                ))}
                {profile?.city && (
                  <span className="rounded-full border border-border-strong bg-surface-subtle px-2 py-0.5 text-charcoal-muted">
                    {profile.city}
                  </span>
                )}
                {profile?.budget && (
                  <span className="rounded-full border border-border-strong bg-surface-subtle px-2 py-0.5 text-charcoal-muted tabular-nums">
                    Budget ₹{profile.budget}
                  </span>
                )}
                <Link
                  href="/profile"
                  className="ml-auto font-medium text-accent hover:text-accent-hover whitespace-nowrap"
                >
                  Edit
                </Link>
              </div>
            )}
          </div>

          {/* Scrollable transcript area */}
          <div className="flex-1 overflow-y-auto px-3 sm:px-5 py-5 space-y-4 bg-ivory/45 min-h-0">
            {threadLoading ? (
              <div className="flex min-h-[16rem] items-center justify-center">
                <Spinner size="md" label="Loading conversation…" />
              </div>
            ) : (
              <>
                {threadError && (
                  <Alert variant="error" title="Could not open conversation" requestId={threadError.requestId}>
                    {threadError.message}
                  </Alert>
                )}

                {messages.length === 0 && !threadError ? (
                  <div className="mx-auto max-w-2xl py-4 sm:py-10 space-y-6">
                    <div className="text-center space-y-2.5">
                      <span className="inline-flex items-center gap-1.5 rounded-full border border-accent-border bg-accent-soft px-3 py-1 text-xs font-medium text-accent-hover">
                        AI food-commerce assistant
                      </span>
                      <h2 className="font-display text-2xl sm:text-3xl font-bold tracking-[-0.025em] text-charcoal">
                        What are you in the mood for?
                      </h2>
                      <p className="text-sm text-charcoal-muted leading-relaxed max-w-lg mx-auto">
                        I search verified restaurant records, apply your saved dietary and
                        allergen rules automatically, and always ask for your explicit
                        confirmation before placing or cancelling an order.
                      </p>
                    </div>

                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                      {SUGGESTED_PROMPTS.map((item) => (
                        <button
                          key={item.title}
                          type="button"
                          disabled={sending || !profileReady}
                          onClick={() => void executeSend(item.prompt)}
                          className="group rounded-2xl border border-border bg-surface p-4 text-left transition-all hover:border-accent-border hover:bg-accent-soft/35 cursor-pointer disabled:opacity-60"
                        >
                          <p className="font-display text-sm font-semibold text-charcoal group-hover:text-accent-hover">
                            {item.title}
                          </p>
                          <p className="mt-1 text-xs text-charcoal-muted leading-relaxed">
                            {item.prompt}
                          </p>
                        </button>
                      ))}
                    </div>
                  </div>
                ) : (
                  messages.map((msg) => (
                    <GenieMessageCard
                      key={msg.id}
                      message={msg}
                      onOrderCompleted={() => void refreshCart()}
                    />
                  ))
                )}

                {sending && (
                  <div className="flex justify-start" role="status" aria-live="polite">
                    <div className="surface-card rounded-2xl rounded-bl-md px-4 py-3 inline-flex items-center gap-2.5">
                      <Spinner size="sm" className="text-accent" />
                      <span className="text-xs font-medium text-charcoal-muted">
                        Genie is checking menus &amp; your preferences…
                      </span>
                    </div>
                  </div>
                )}

                {failedAttempt && (
                  <Alert variant="error" title="Message failed" requestId={failedAttempt.requestId}>
                    <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2.5">
                      <span className="text-xs sm:text-sm">{failedAttempt.message}</span>
                      <Button
                        size="sm"
                        variant="secondary"
                        disabled={sending}
                        onClick={handleRetryFailed}
                        className="self-start sm:self-auto shrink-0"
                      >
                        Retry message
                      </Button>
                    </div>
                  </Alert>
                )}

                <div ref={bottomRef} />
              </>
            )}
          </div>

          {/* Sticky composer footer with mobile safe-area inset */}
          <div className="border-t border-border/80 bg-surface px-3 sm:px-5 pt-3 pb-[calc(0.75rem+env(safe-area-inset-bottom))] space-y-2">
            <div className="flex items-end gap-2 min-w-0">
              <label htmlFor="genie-message-input" className="sr-only">
                Message Twiggy Genie
              </label>
              <textarea
                ref={textareaRef}
                id="genie-message-input"
                rows={2}
                value={input}
                onChange={(event) => setInput(event.target.value)}
                onKeyDown={handleComposerKeyDown}
                maxLength={MAX_MESSAGE_CHARS}
                disabled={sending || !profileReady}
                placeholder={
                  profileReady
                    ? "Ask for restaurants, safe dishes, cart updates, or an order preview…"
                    : "Loading your saved preferences…"
                }
                className="flex-1 min-w-0 resize-none rounded-xl border border-border-strong bg-ivory/60 px-3.5 py-2.5 text-sm text-charcoal placeholder:text-charcoal-subtle/75 focus:outline-none focus:ring-2 focus:ring-accent/35 focus:border-accent disabled:opacity-60 leading-snug"
              />
              <Button
                variant="primary"
                size="md"
                loading={sending}
                disabled={!profileReady || !input.trim() || input.trim().length > MAX_MESSAGE_CHARS}
                onClick={handleSubmit}
                className="h-11 px-4 sm:px-5 shrink-0"
              >
                Send
              </Button>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-charcoal-subtle">
              <p className="leading-snug min-w-0 break-words">
                {lastDisclaimer
                  ? lastDisclaimer
                  : "Enter to send · Shift+Enter for a new line. Orders always require explicit confirmation."}
              </p>
              {input.length > MAX_MESSAGE_CHARS - 400 && (
                <span className="tabular-nums shrink-0 font-mono">
                  {input.length}/{MAX_MESSAGE_CHARS}
                </span>
              )}
            </div>
          </div>
        </section>
      </div>
    </div>
  );
}
