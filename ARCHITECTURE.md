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
- `order_service.py` — Integer-paise totals, short-lived `OrderConfirmation` snapshots, SHA-256 `preview_hash` bound to cart contents and the selected address ID (without hashing address PII), explicit confirmation & >₹2,000 reconfirmation gate, and DB-backed idempotency. The private address snapshot is stored server-side; a newer preview for the same active cart supersedes earlier unconsumed confirmations.
- `order_tracking_service.py` — Ownership-scoped order reads and customer cancellation through the centralized lifecycle service.
- `genie_persistence_service.py` — Ownership-scoped conversations, last-12-message Gemini context window, reply-target validation, hard deletion cascade, and durable `client_message_id` idempotency.

The order lifecycle service owns all order state changes: `placed → accepted → preparing → out_for_delivery → delivered`, with cancellation as a separate terminal path. The staging simulator is not available through customer APIs or MCP.

`address_service.py` owns customer-scoped saved addresses, default selection, and order-preview destination snapshots. Tracking reports only a straight-line distance when both coordinate pairs are present; preparation is a menu-data estimate, and no road ETA is available without a routing provider.

Delivery addresses are India-only: six-digit Indian PIN codes and optional Indian mobile numbers. PostgreSQL lifecycle concurrency coverage is pending because the integration test requires an isolated PostgreSQL test database; SQLite tests do not prove PostgreSQL row-lock behavior.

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
5. `20261227120000_order_lifecycle_states.sql` — **status/data transition**: rewrites existing `orders.status='confirmed'` values to `placed` and replaces the status constraint. Historical `order_events` remain unchanged; serialization maps their legacy `confirmed` labels to `placed`. The old backend writes `confirmed` and only cancels `confirmed`/`preparing` orders, so it cannot safely serve traffic after this migration.
6. `20261227130000_add_delivery_addresses.sql` — adds customer-owned address storage and a nullable order address snapshot.
7. `20261227140000_add_order_preparation_estimate.sql` — adds a nullable preparation estimate snapshot.

Migrations `20261227120000`, `20261227130000`, and `20261227140000` have been applied to the staging Supabase project. This does not establish or claim production migration status. The lifecycle migration requires a coordinated cutover because the old backend writes `confirmed` and cannot safely operate after the status constraint changes. For staging, keep the old backend stopped and run the matching new backend/frontend; do not rerun migrations 5–7. For a fresh or separate environment, verify its own migration history, stop incompatible backend code, apply only missing migrations 5–7 in order after migrations 1–4 are present, verify schema and role access, then start matching application code. Existing orders remain; their address snapshots and preparation estimates remain null. There is no safe automatic rollback after orders enter new statuses: the old status constraint and semantics cannot represent those states and new events without a lossy mapping.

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
    Placed --> Accepted: Staging simulator
    Accepted --> Preparing: Staging simulator
    Placed --> Cancelled: Atomic expected-state update + event
    Preparing --> Cancelled: Atomic expected-state update + event
    Preparing --> OutForDelivery: Staging simulator
    OutForDelivery --> Delivered: Staging simulator
```

- **Prompt-Injection Defense:** Restaurant names, descriptions, and dish names are scanned by `app/guardrails/prompt_injection.py`, wrapped as passive untrusted data for Gemini, flagged with `prompt_injection_detected`, and rendered strictly as escaped React text nodes (`zero dangerouslySetInnerHTML`).
- **Gated Genie Tools:** `place_order`, `cancel_order`, and `clear_cart` (plus cross-restaurant `add_to_cart` conflicts) can **never** mutate state autonomously inside the model loop; they return `GeniePendingAction` cards that execute authoritative REST calls only after an explicit button click in the UI.
- **No Fabricated Telemetry:** `is_open` reports `dataset_snapshot`. Without a routing provider, there is no road distance or ETA. With customer-supplied coordinates the app may show a labelled straight-line distance; preparation uses dish metadata and is not a guaranteed delivery time.
- **Simulator Isolation:** `/api/staging/tracking/orders/{id}/advance` requires staging, `ALLOW_SIMULATED_TRACKING=true`, and a dedicated key. Production is rejected even if the flag is enabled. The simulator is not exposed through customer APIs or MCP.
- **Order Event Audit:** The application writes a lifecycle event in the same transaction as each successful transition. This is an application-level audit log; the database does not enforce append-only immutability.
- **Verification limits:** The deterministic benchmark values in the README are current local deterministic results, not live Gemini results or staging verification. Live Gemini evaluation has not been executed, graphical MCP Inspector verification is pending, and PostgreSQL lifecycle concurrency testing is pending an isolated test database.

---

## 6. Deployment & Configuration Safety

- Fail-fast validation in `backend/app/core/config.py` runs for both `ENVIRONMENT=staging` and `ENVIRONMENT=production`.
- Sensitive fields use `SecretStr` and custom Pydantic validation redaction so secrets never leak through `str(exc)`, `repr(exc)`, or `exc.errors()`.
- `MCP_ALLOWED_HOSTS` parses IPv4/IPv6/CIDR and rejects wildcards, `localhost`, loopback addresses, and `testserver`.
- Deployed `DATABASE_URL` must use `postgresql://` or `postgresql+psycopg://` (SQLite is restricted to `development` / `test`).
- Gemini client uses `store=False`, `attempts=1` (no hidden retries consuming turn budgets), `thinking_level="low"`, 30s per-round timeout, and 90s turn deadline.
