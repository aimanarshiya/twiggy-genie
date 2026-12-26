# Twiggy Genie — System Architecture

## 1. High-Level Architecture

```mermaid
flowchart LR
    User["Customer Browser (Next.js 16 / React 19)"]
    SupaAuth["Supabase Auth (Magic Link PKCE / JWKS)"]
    API["FastAPI Backend (Render Staging)"]
    MCP["Remote MCP Server (/mcp, Streamable HTTP)"]
    Genie["Gemini 3.5 Flash Lite (Interactions API, store=False)"]
    DB["Supabase PostgreSQL (RLS Enabled)"]

    User -->|"Magic link sign-in"| SupaAuth
    User -->|"HTTPS + Bearer JWT"| API
    MCPClient["External MCP Client"] -->|"HTTPS + Bearer JWT"| MCP
    API -->|"Verify RS256/ES256 JWKS"| SupaAuth
    MCP -->|"Verify Bearer JWT"| SupaAuth
    API -->|"Server-side tool loop"| Genie
    API -->|"Shared Services Layer"| DB
    MCP -->|"Shared Services Layer"| DB
```

**Core invariant:** The browser never holds Gemini API keys, database credentials, JWT secrets, or Supabase service-role keys, and never executes commerce mutations directly against Supabase. Every read/write affecting customer data flows through the FastAPI service layer.

---

## 2. Shared Service Layer & Parity (REST / MCP / Genie)

All three interfaces delegate to the exact same backend services in `backend/app/services/`:

- `restaurant_service.py` — Discovery, filtering, sorting, pagination, untrusted-data tagging.
- `menu_service.py` — Menu retrieval with centralized **profile diet + allergen intersection** (`requested_diet` and `profile_allergens` cannot be widened by request parameters).
- `cart_service.py` — Single-restaurant active cart, `SELECT ... FOR UPDATE` row locking, atomic upserts, version increments, rollback safety, and empty-cart normalization.
- `order_service.py` — Integer-paise totals, short-lived `OrderConfirmation` snapshots, SHA-256 `preview_hash`, explicit confirmation & >₹2,000 reconfirmation gate, and DB-backed idempotency.
- `order_tracking_service.py` — Ownership-scoped order reads and atomic conditional cancellation (`WHERE status IN ('confirmed', 'preparing')`).
- `genie_persistence_service.py` — Ownership-scoped conversations, last-12-message Gemini context window, reply-target validation, hard deletion cascade, and durable `client_message_id` idempotency.

| Interface | Tools / Surface | Auth Requirement |
|---|---|---|
| REST (`/api/*`) | Full customer & commerce API | Public catalog; Bearer for cart/orders; Supabase-only JWT for `PATCH /api/auth/me` & `/api/genie/*` |
| Remote MCP (`/mcp`) | Exact 8 tools (`search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`) | Per-request Bearer token verification |
| Internal Genie | 12 allowlisted in-process tools (adds `update_cart_item`, `remove_cart_item`, `clear_cart`, `list_orders`) | Strictly `get_current_supabase_customer` |

---

## 3. Authentication & Identity Isolation

- **Customer JWTs:** Issued by Supabase Auth via magic-link PKCE (`detectSessionInUrl: false`, sole callback ownership in `AuthCallbackClient.tsx`). Backend verifies asymmetric `RS256` / `ES256` signatures via the trusted Supabase JWKS endpoint and maps `(supabase_sub)` → stable internal `users.id`.
- **Evaluation Tokens:** Separate HS256 issuer (`POST /api/eval/token`) strictly for fresh evaluation identities (`409 USER_ID_ALREADY_EXISTS` prevents account takeover). In `staging` and `production`, requires `X-Eval-Api-Key` or must be disabled (`EVAL_TOKEN_ENABLED=false`).
- **Endpoint Separation:** `PATCH /api/auth/me` and all `/api/genie/*` routes require `get_current_supabase_customer`, rejecting HS256 evaluation tokens with `401`.
- **User Isolation:** Every cart, confirmation, order, conversation, and message query is filtered by the authenticated `current_user.user_id`. Client-supplied user IDs, prices, totals, dietary flags, or confirmation booleans are rejected (`extra="forbid"`).

---

## 4. Database Schema & Migrations

Migrations in `supabase/migrations/` are the single source of truth (never auto-executed on app startup):

1. `20261223142349_remote_schema.sql` — Base catalog (`restaurants`: 120 rows, `dishes`: 3,000 rows; `dishes.price` integer INR).
2. `20261223203000_add_commerce_tables.sql` — `users`, `carts`, `cart_items`, `order_confirmations`, `orders`, `order_items`, `order_events`. RLS enabled with direct privileges restricted to trusted server role.
3. `20261224205200_add_supabase_identity_to_users.sql` — Nullable Supabase identity mapping and `is_active` flag preserving internal foreign keys.
4. `20261225223500_add_genie_conversations.sql` — `genie_conversations` and `genie_messages` with cascade hard-delete, `ix_genie_conversations_user_last_msg` / `ix_genie_conversations_user_status_last_msg` indexes, RLS policies, and PostgreSQL trigger enforcing same-conversation/same-user/user-role reply integrity.

**Money representation:** All commerce tables store exact integer **paise** (`currency = "INR"`). Zero floating-point arithmetic is used for totals or comparisons.

---

## 5. Safety & Confirmation State Machine

```mermaid
stateDiagram-v2
    [*] --> ActiveCart: Add valid dish (open restaurant)
    ActiveCart --> ActiveCart: Update / remove / add items (version++)
    ActiveCart --> OrderPreview: POST /api/orders/preview
    OrderPreview --> Rejected: Expired / hash mismatch / cart version changed
    OrderPreview --> NeedsReconfirm: Total > ₹2,000 (200000 paise)
    NeedsReconfirm --> Confirmed: explicit_confirmation + reconfirmed_above_threshold
    OrderPreview --> Confirmed: Total <= ₹2,000 + explicit_confirmation
    Confirmed --> Preparing: (backend status transition)
    Confirmed --> Cancelled: Atomic conditional UPDATE + order_cancelled event
    Preparing --> Cancelled: Atomic conditional UPDATE + order_cancelled event
    Preparing --> OutForDelivery
    OutForDelivery --> Delivered
```

- **Prompt-Injection Defense:** Restaurant names, descriptions, and dish names are scanned by `app/guardrails/prompt_injection.py`, wrapped as passive untrusted data for Gemini, flagged with `prompt_injection_detected`, and rendered strictly as escaped React text nodes (`zero dangerouslySetInnerHTML`).
- **Gated Genie Tools:** `place_order`, `cancel_order`, and `clear_cart` (plus cross-restaurant `add_to_cart` conflicts) can **never** mutate state autonomously inside the model loop; they return `GeniePendingAction` cards that execute authoritative REST calls only after an explicit button click in the UI.
- **No Fabricated Telemetry:** `is_open` reports `dataset_snapshot`; `OrderOut.tracking_note` explicitly states that live GPS, delivery partner identity, and real-time ETA are unavailable.

---

## 6. Deployment & Configuration Safety

- Fail-fast validation in `backend/app/core/config.py` runs for both `ENVIRONMENT=staging` and `ENVIRONMENT=production`.
- Sensitive fields use `SecretStr` and custom Pydantic validation redaction so secrets never leak through `str(exc)`, `repr(exc)`, or `exc.errors()`.
- `MCP_ALLOWED_HOSTS` parses IPv4/IPv6/CIDR and rejects wildcards, `localhost`, loopback addresses, and `testserver`.
- Deployed `DATABASE_URL` must use `postgresql://` or `postgresql+psycopg://` (SQLite is restricted to `development` / `test`).
- Gemini client uses `store=False`, `attempts=1` (no hidden retries consuming turn budgets), `thinking_level="low"`, 30s per-round timeout, and 90s turn deadline.
