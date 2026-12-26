"use client";

import { useState } from "react";
import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import type { GenieConversationSummary } from "@/lib/api/types";

function formatShortDate(iso: string | null): string {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  const now = new Date();
  const sameDay =
    date.getFullYear() === now.getFullYear()
    && date.getMonth() === now.getMonth()
    && date.getDate() === now.getDate();
  if (sameDay) {
    return date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  }
  return date.toLocaleDateString([], { month: "short", day: "numeric" });
}

interface SidebarContentProps {
  conversations: GenieConversationSummary[];
  activeConversationId: string | null;
  loading: boolean;
  error: { message: string; requestId: string | null } | null;
  deletingId: string | null;
  onRetryLoad: () => void;
  onNewChat: () => void;
  onSelectConversation: (conversationId: string) => void;
  onDeleteConversation: (conversationId: string) => Promise<void>;
  onCloseDrawer?: () => void;
}

function SidebarContent({
  conversations,
  activeConversationId,
  loading,
  error,
  deletingId,
  onRetryLoad,
  onNewChat,
  onSelectConversation,
  onDeleteConversation,
  onCloseDrawer,
}: SidebarContentProps) {
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);

  return (
    <div className="flex h-full flex-col min-h-0">
      <div className="flex items-center justify-between gap-2 pb-3 border-b border-border/70">
        <h2 className="font-display text-sm font-semibold text-charcoal">Conversations</h2>
        {onCloseDrawer && (
          <button
            type="button"
            onClick={onCloseDrawer}
            aria-label="Close conversation history"
            className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-border bg-surface text-charcoal-muted hover:text-charcoal cursor-pointer"
          >
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" className="h-4 w-4" aria-hidden="true">
              <path d="M6 6l12 12M18 6L6 18" />
            </svg>
          </button>
        )}
      </div>

      <div className="pt-3 pb-3">
        <Button
          variant="primary"
          size="sm"
          fullWidth
          onClick={() => {
            onNewChat();
            onCloseDrawer?.();
          }}
        >
          + New chat
        </Button>
      </div>

      <div className="flex-1 overflow-y-auto space-y-1.5 pr-0.5 min-h-0">
        {loading && conversations.length === 0 ? (
          <div className="space-y-2 py-1" aria-label="Loading conversations">
            {[1, 2, 3].map((n) => (
              <div
                key={n}
                className="h-14 rounded-xl bg-ivory-deep/80 animate-pulse"
              />
            ))}
          </div>
        ) : error ? (
          <div className="space-y-2 py-1">
            <Alert variant="error" requestId={error.requestId}>
              <p className="text-xs">{error.message}</p>
            </Alert>
            <Button variant="secondary" size="sm" fullWidth onClick={onRetryLoad}>
              Retry
            </Button>
          </div>
        ) : conversations.length === 0 ? (
          <p className="rounded-xl border border-dashed border-border-strong bg-surface-subtle px-3 py-5 text-center text-xs text-charcoal-subtle leading-relaxed">
            Your saved Genie chats will appear here after your first message.
          </p>
        ) : (
          conversations.map((conv) => {
            const isActive = conv.id === activeConversationId;
            const isConfirming = confirmDeleteId === conv.id;
            const isDeleting = deletingId === conv.id;
            const title = conv.title?.trim() || "Untitled chat";
            const timestamp = formatShortDate(conv.last_message_at || conv.updated_at);

            return (
              <div
                key={conv.id}
                className={[
                  "rounded-xl border transition-colors",
                  isActive
                    ? "border-accent-border bg-accent-soft/65"
                    : "border-transparent hover:border-border hover:bg-surface",
                ].join(" ")}
              >
                {isConfirming ? (
                  <div className="p-2.5 space-y-2">
                    <p className="text-[11px] font-medium text-charcoal leading-snug">
                      Delete this conversation permanently?
                    </p>
                    <div className="flex items-center gap-1.5">
                      <Button
                        size="sm"
                        variant="danger"
                        loading={isDeleting}
                        onClick={async () => {
                          await onDeleteConversation(conv.id);
                          setConfirmDeleteId(null);
                        }}
                        className="h-8 px-2.5 text-xs flex-1"
                      >
                        Delete
                      </Button>
                      <Button
                        size="sm"
                        variant="secondary"
                        disabled={isDeleting}
                        onClick={() => setConfirmDeleteId(null)}
                        className="h-8 px-2.5 text-xs flex-1"
                      >
                        Cancel
                      </Button>
                    </div>
                  </div>
                ) : (
                  <div className="flex items-start gap-1 p-1.5">
                    <button
                      type="button"
                      onClick={() => {
                        onSelectConversation(conv.id);
                        onCloseDrawer?.();
                      }}
                      className="flex-1 min-w-0 rounded-lg px-2 py-1.5 text-left cursor-pointer"
                    >
                      <p
                        className={`truncate text-xs font-medium leading-snug ${
                          isActive ? "text-accent-hover" : "text-charcoal"
                        }`}
                      >
                        {title}
                      </p>
                      <p className="mt-0.5 flex items-center gap-1.5 text-[11px] text-charcoal-subtle tabular-nums">
                        <span>{conv.message_count} msgs</span>
                        {timestamp && (
                          <>
                            <span aria-hidden="true">·</span>
                            <span>{timestamp}</span>
                          </>
                        )}
                      </p>
                    </button>
                    <button
                      type="button"
                      aria-label={`Delete conversation ${title}`}
                      onClick={() => setConfirmDeleteId(conv.id)}
                      className="mt-1 inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-lg text-charcoal-subtle hover:bg-danger-soft hover:text-danger transition-colors cursor-pointer"
                    >
                      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" className="h-3.5 w-3.5" aria-hidden="true">
                        <path d="M3 6h18" />
                        <path d="M8 6V4h8v2" />
                        <path d="M19 6l-1 14H6L5 6" />
                      </svg>
                    </button>
                  </div>
                )}
              </div>
            );
          })
        )}
      </div>
    </div>
  );
}

export function GenieConversationSidebar({
  mobileOpen,
  onCloseMobile,
  ...props
}: Omit<SidebarContentProps, "onCloseDrawer"> & {
  mobileOpen: boolean;
  onCloseMobile: () => void;
}) {
  return (
    <>
      {/* Desktop persistent sidebar */}
      <aside
        aria-label="Conversation history"
        className="hidden lg:flex lg:w-72 lg:shrink-0 flex-col surface-card rounded-2xl p-4 h-[calc(100dvh-7.5rem)] sticky top-20"
      >
        <SidebarContent {...props} />
      </aside>

      {/* Mobile slide-over drawer */}
      {mobileOpen && (
        <div
          className="fixed inset-0 z-50 lg:hidden"
          role="dialog"
          aria-modal="true"
          aria-label="Conversation history"
        >
          <button
            type="button"
            aria-label="Close history backdrop"
            onClick={onCloseMobile}
            className="absolute inset-0 bg-charcoal/40 backdrop-blur-[1px] cursor-pointer"
          />
          <aside className="relative z-10 flex h-full w-[min(20rem,88vw)] flex-col bg-ivory border-r border-border p-4 shadow-xl">
            <SidebarContent {...props} onCloseDrawer={onCloseMobile} />
          </aside>
        </div>
      )}
    </>
  );
}
