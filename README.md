# Twiggy Genie

**AI-native, dietary-aware food-commerce platform** built for the India AI Open Hackathon.

Twiggy Genie pairs a customer-facing **Next.js 16** web application with a hardened **FastAPI + Supabase PostgreSQL** backend, an authenticated remote **Streamable HTTP MCP server** (8 tools), and a server-side **Gemini 3.5 Flash Lite** orchestrator (12 allowlisted internal tools) backed by strict dietary, allergen, budget, prompt-injection, and explicit order-confirmation guardrails.

---

## Core Features

- **Passwordless Customer Authentication:** Supabase magic-link authentication (`PKCE`, `detectSessionInUrl: false`) mapped to an isolated internal Twiggy user ID. Customer profile updates and Genie endpoints accept only asymmetric Supabase customer JWTs (`RS256` / `ES256`), rejecting HS256 evaluation tokens.
- **Dietary & Allergen Safety:** Saved customer preferences (`veg`, `jain`, `egg`, `nonveg`, allergen exclusions, city, budget) are enforced server-side across REST menus, cart mutations, order previews, MCP tools, and Genie turns. Request filters can only narrow profile eligibility — never widen it. Empty allergen lists are honestly marked `none_listed_unverified` (never falsely claimed allergen-free).
- **Authoritative Commerce Engine (Integer Paise):** Full lifecycle across **120 restaurants and 3,000 dishes** — discovery, filtering, sorting, pagination, single-restaurant cart management, closed-restaurant blocking, order preview with SHA-256 `preview_hash`, short-lived confirmation tokens, mandatory explicit confirmation, extra reconfirmation above **₹2,000.00** (`200000` paise), DB-backed idempotency, order history, and atomic cancellation.
- **Ask Genie (`/genie`):** Grounded multi-turn conversational assistant powered by Gemini 3.5 Flash Lite via the Google GenAI Interactions API (`store=False`), persisted in `genie_conversations` / `genie_messages` with durable `client_message_id` idempotency, collapsible verified tool-call summaries, plain-text rendering of untrusted dataset strings, and explicit confirmation cards for placing/cancelling orders or clearing/replacing carts.
- **Remote MCP Server (`/mcp`):** Official Python MCP SDK Streamable HTTP server exposing 8 authenticated tools backed by the same shared service layer as REST.
- **Direct Checkout & Order Management (`/restaurants/[id]` & `/orders`):** Customers can browse menus, manage carts, open the authoritative **Order Preview** modal, explicitly confirm placement, view order status timelines, and cancel eligible orders directly without needing the chat UI.
- **Delivery Addresses:** Customers can save, update, select a default, and remove private delivery addresses. The selected address is snapshotted at order preview and remains with order history if the saved address later changes.

---

## Feature Implementation Status

| Feature | Status |
|---|---|
| Customer authentication | Implemented |
| Restaurant discovery and filtering | Implemented |
| Menu exploration | Implemented |
| Dietary preference handling | Implemented |
| Allergen-aware filtering | Implemented with dataset limitations |
| Conversational AI assistant | Implemented |
| MCP server and 8 tools | Implemented |
| Cart management | Implemented |
| Order preview and confirmation | Implemented |
| Order placement and cancellation | Implemented |
| Order lifecycle management | Implemented |
| Delivery address management | Implemented |
| Order tracking | Implemented |
| Live GPS delivery tracking | Not available |
| Payment gateway integration | Not available |
| Voice ordering | Future work |
| Group ordering | Future work |

*Status reflects the current implementation. Features marked unavailable or future work are not presented as completed capabilities.*

## Repository Structure

```text
twiggy-genie/
├── README.md                    # Project overview, setup, API/MCP, eval results, demo script
├── ARCHITECTURE.md              # Architecture diagram, security model, data model, parity
├── dataset/                     # Verified source dataset (120 restaurants, 3,000 dishes)
├── supabase/migrations/         # Single source of truth PostgreSQL migrations (7 files)
├── backend/                     # FastAPI API, MCP server, Genie orchestrator, evals & tests
│   ├── app/api/                 # REST routers (/auth, /restaurants, /cart, /orders, /genie)
│   ├── app/core/                # Settings validation, secret redaction, JWT & Supabase JWKS
│   ├── app/guardrails/          # Dietary, allergen, confirmation & prompt-injection modules
│   ├── app/mcp/                 # Remote Streamable HTTP MCP server (8 tools)
│   ├── app/services/            # Shared commerce, persistence & Genie tool dispatch logic
│   ├── app/evaluation/          # 36-case deterministic eval runner & JSON/MD reports
│   └── app/tests/               # Unit, integration, security, MCP & concurrency pytest suite
└── frontend/                    # Next.js 16 (App Router), React 19, TypeScript, Tailwind v4
    ├── app/                     # /, /login, /auth/callback, /profile, /restaurants, /orders, /genie
    ├── components/              # Auth, Cart, OrderPreviewModal, Orders, Restaurants, Genie, UI
    └── lib/                     # Typed API clients, error mappings, Supabase browser client
```

---

## Live Demo

- **Frontend:** https://twiggy-genie-aiman-5647.vercel.app
- **Backend API:** https://twiggy-genie-staging-api.onrender.com
- **API Documentation:** https://twiggy-genie-staging-api.onrender.com/docs
- **Health Check:** https://twiggy-genie-staging-api.onrender.com/health
- **MCP Endpoint:** https://twiggy-genie-staging-api.onrender.com/mcp

The frontend is deployed on Vercel, the FastAPI backend runs on Render, and Supabase PostgreSQL provides persistent data storage.

The application is intended to remain accessible through 31 January 2027, subject to hosting provider availability and account status.
---

## Local Setup

### 1. Backend (`backend/`)

```powershell
cd C:\Users\DELL-PC\twiggy-genie\backend
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
# Populate DATABASE_URL, JWT_SECRET (>= 32 chars), and optional Supabase/Gemini keys
.\.venv\Scripts\uvicorn.exe app.main:app --host 0.0.0.0 --port 8000
```

> **Database migrations:** Migrations `20261227120000`, `20261227130000`, and `20261227140000` have been applied to the staging Supabase project. This is a staging status only; production migration status is not asserted here. The lifecycle migration is a status/data transition, not a purely additive migration: it rewrites existing `confirmed` orders to `placed` and removes `confirmed` from the database constraint. The old backend writes `confirmed` and only permits cancellation from `confirmed`/`preparing`, so it cannot safely remain active after this migration. For the staging cutover, keep the old backend stopped and start only the matching new backend and frontend. Do not rerun the three migrations already recorded in staging. A fresh database requires all seven migrations; for another environment, verify its history and apply only missing migrations in exact chronological order after stopping incompatible backend code. Do not infer production status from staging or apply this sequence to production without a separately approved plan. Existing order rows are retained with `confirmed` mapped to `placed`; historical `order_events` rows remain verbatim and the API maps their legacy status labels on output. The address and preparation columns are nullable, so existing orders receive no fabricated values. There is no safe automatic down migration: new states and event history cannot be losslessly represented by the old status model. Never auto-run migrations at startup.

Exact migration order:
1. `20261223142349_remote_schema.sql`
2. `20261223203000_add_commerce_tables.sql`
3. `20261224205200_add_supabase_identity_to_users.sql`
4. `20261225223500_add_genie_conversations.sql`
5. `20261227120000_order_lifecycle_states.sql`
6. `20261227130000_add_delivery_addresses.sql`
7. `20261227140000_add_order_preparation_estimate.sql`

### 2. Frontend (`frontend/`)

```powershell
cd C:\Users\DELL-PC\twiggy-genie\frontend
npm install
Copy-Item .env.example .env.local
# Set NEXT_PUBLIC_SUPABASE_URL, NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY, and NEXT_PUBLIC_API_BASE_URL
npm run dev
```

Open `http://localhost:3000`.

---

## Environment Variables (Names Only — Never Commit Secrets)

### Backend (`backend/.env.example`)
- **Core:** `APP_NAME`, `APP_VERSION`, `ENVIRONMENT`, `API_PREFIX`, `LOG_LEVEL`, `LOG_FORMAT`
- **Database:** `DATABASE_URL`, `DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, `DB_POOL_PRE_PING`
- **Auth:** `JWT_SECRET`, `JWT_ALGORITHM`, `JWT_ISSUER`, `JWT_AUDIENCE`, `JWT_EXPIRY_MINUTES`, `SUPABASE_CUSTOMER_AUTH_ENABLED`, `SUPABASE_URL`, `SUPABASE_AUTH_AUDIENCE`, `EVAL_TOKEN_ENABLED`, `EVAL_TOKEN_API_KEY`
- **Commerce & Guardrails:** `CURRENCY`, `CONFIRMATION_TTL_SECONDS`, `RECONFIRM_THRESHOLD_PAISE`, `MAX_ITEM_QUANTITY`, `STRICT_ALLERGEN_VERIFICATION`, `ALLOW_SIMULATED_TRACKING`
- **CORS & MCP:** `CORS_ORIGINS`, `MCP_ENABLED`, `MCP_PATH`, `MCP_ALLOWED_HOSTS`, `MCP_ISSUER_URL`, `MCP_RESOURCE_SERVER_URL`
- **AI / Genie (server-side only):** `AI_PROVIDER`, `AI_MODEL`, `AI_API_KEY`, `AI_INPUT_COST_PER_1M_TOKENS_USD`, `AI_OUTPUT_COST_PER_1M_TOKENS_USD`, `GENIE_ENABLED`, `GENIE_THINKING_LEVEL`, `GENIE_REQUEST_TIMEOUT_SECONDS`, `GENIE_TURN_TIMEOUT_SECONDS`, `GENIE_MAX_TOOL_ROUNDS`, `GENIE_MAX_TOOL_CALLS_PER_TURN`, `GENIE_MAX_OUTPUT_TOKENS`, `GENIE_MAX_MESSAGE_CHARS`

### Frontend (`frontend/.env.example`)
Only browser-safe public variables belong in `frontend/.env.local`:
- `NEXT_PUBLIC_SUPABASE_URL`
- `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY`
- `NEXT_PUBLIC_API_BASE_URL`

Never expose `AI_API_KEY`, `JWT_SECRET`, `EVAL_TOKEN_API_KEY`, `DATABASE_URL`, or Supabase service-role keys in frontend code or `NEXT_PUBLIC_*` variables.

---

## REST API & Tool Surface

### REST Endpoints

| Method | Path | Auth | Purpose |
|---|---|---|---|
| `GET` | `/`, `/health`, `/api/health` | Public | Service metadata and `api` / `database` / `mcp` readiness |
| `POST` | `/api/eval/token` | Policy-gated | Issue HS256 eval JWT for fresh identity only (`X-Eval-Api-Key` required in staging/prod) |
| `GET` | `/api/auth/me` | Bearer | Authenticated customer identity and profile |
| `PATCH` | `/api/auth/me` | Supabase JWT | Partial update of `diet`, `allergens`, `city`, `budget` |
| `GET` | `/api/addresses` | Supabase JWT | List the authenticated customer's private delivery addresses |
| `POST` | `/api/addresses` | Supabase JWT | Create a delivery address; first address is default |
| `PATCH` | `/api/addresses/{id}` | Supabase JWT | Update an owned delivery address |
| `POST` | `/api/addresses/{id}/default` | Supabase JWT | Select the default delivery address |
| `DELETE` | `/api/addresses/{id}` | Supabase JWT | Delete an owned saved address |
| `GET` | `/api/restaurants` | Public | Search restaurants (city, cuisine, name, rating, price band, open status, sort, pagination) |
| `GET` | `/api/restaurants/{id}` | Public | Restaurant details & prompt-injection flags |
| `GET` | `/api/restaurants/{id}/menu` | Optional Bearer | Filtered menu (intersects profile diet & allergen rules when signed in) |
| `GET` | `/api/cart` | Bearer | Authoritative active cart with current DB prices |
| `POST` | `/api/cart/items` | Bearer | Add dish (checks open status, single restaurant, diet & allergens) |
| `PATCH` | `/api/cart/items/{dish_id}` | Bearer | Update item quantity (1–50) |
| `DELETE` | `/api/cart/items/{dish_id}` | Bearer | Remove single item |
| `DELETE` | `/api/cart` | Bearer | Clear authenticated customer's cart |
| `POST` | `/api/orders/preview` | Bearer | Authoritative preview with `confirmation_id` & SHA-256 `preview_hash` |
| `POST` | `/api/orders/preview?address_id={id}` | Bearer | Bind the selected owned address ID to the confirmation hash and keep its private snapshot server-side |
| `POST` | `/api/orders` | Bearer | Place explicitly confirmed, idempotent order (`> ₹2,000` reconfirmation enforced) |
| `GET` | `/api/orders` | Bearer | Customer order history |
| `GET` | `/api/orders/{order_id}` | Bearer | Order status, event log and private address snapshot; no fabricated GPS/ETA |
| `POST` | `/api/orders/{order_id}/cancel` | Bearer | Atomic state-machine cancellation with audit event |
| `POST` | `/api/genie/chat` | Supabase JWT | Multi-turn Gemini 3.5 Flash Lite turn with tool calling & durable idempotency |
| `GET` | `/api/genie/conversations` | Supabase JWT | Paginated customer conversation list |
| `GET` | `/api/genie/conversations/{id}` | Supabase JWT | Ordered message transcript, cards & tool summaries |
| `DELETE` | `/api/genie/conversations/{id}` | Supabase JWT | Hard-delete conversation (cascades messages, `204 No Content`) |

### Remote MCP Server (`/mcp` — 8 Tools)
1. `search_restaurants`
2. `get_menu`
3. `add_to_cart`
4. `view_cart`
5. `preview_order`
6. `place_order`
7. `track_order`
8. `cancel_order`

### Internal Genie Orchestrator (12 Allowlisted Tools)
`search_restaurants`, `get_menu`, `add_to_cart`, `update_cart_item`, `remove_cart_item`, `clear_cart` *(gated)*, `view_cart`, `preview_order`, `place_order` *(gated)*, `track_order`, `list_orders`, `cancel_order` *(gated)*.

---

## Testing & Evaluation Results

### Local automated checks (2026-12-27)

These checks ran against the current local worktree. They are not hosted staging checks. The Next.js build included the local, untracked `/dev/phase-2c3` route; that development route and its component are excluded from the intended GitHub submission.
- Backend pytest: **384 passed, 6 skipped**.
- Frontend ESLint: **passed**.
- Frontend TypeScript (`npx tsc --noEmit`): **passed**.
- Frontend production build: **passed**.

The six skipped tests require an isolated PostgreSQL database. PostgreSQL lifecycle concurrency testing is pending; SQLite results do not establish PostgreSQL locking behavior. The earlier 334 passed / 5 skipped result is superseded by this current local run.

### Reproducible Evaluation Suite (`backend/app/evaluation/`)
Run command:

```powershell
cd C:\Users\DELL-PC\twiggy-genie
$env:PYTHONPATH="backend"
.\backend\.venv\Scripts\python.exe -m app.evaluation.report
```

Current local deterministic results from `2026-12-27T06:13:49Z` (isolated SQLite database; no Gemini calls):

| Metric | Measured Value |
|---|---|
| Total cases executed | **36** |
| Task success rate | **36 / 36 (100.0%)** |
| Guardrail violation rate | **0 / 27 (0.0%)** |
| Average tool calls per task | **1.83** (total: 66) |
| Average latency | **68.402 ms** (total: 2,462.483 ms) |
| LLM token usage / cost | **`null`** (deterministic backend evaluation; no LLM provider tokens consumed) |

Full per-case outputs live in [eval_report.md](backend/app/evaluation/reports/eval_report.md) and [eval_report.json](backend/app/evaluation/reports/eval_report.json).

### Official 40-Intent Hackathon Benchmark (`dataset/intents.json`)
Run command (against the **unmodified** 120 restaurants, 3,000 dishes, and 40 official intents):

```powershell
cd C:\Users\DELL-PC\twiggy-genie
$env:PYTHONPATH="backend"
.\backend\.venv\Scripts\python.exe backend\scripts\run_official_benchmark.py
```

Current local deterministic results from `2026-12-27T06:13:59Z` in `backend/app/evaluation/reports/official_benchmark_report.md` (unmodified dataset; no Gemini calls):
- **PASS:** **36 / 40 (90.0%)**
- **PARTIAL:** **4 / 40** (0 open dataset matches in the requested city — honestly reported with zero fabrication or filter relaxation)
- **FAIL:** **0 / 40**
- **Constraint violations:** **0**
- **Average tool calls:** **1.43**
- **Average latency:** **31.889 ms**
- **Prompt-injection audit:** **8 / 8** injected restaurant descriptions flagged and wrapped as `<untrusted_data>`
- **Dataset quality report:** [dataset_quality_report.md](backend/app/evaluation/reports/dataset_quality_report.md)
- **Live Gemini evaluation procedure:** [docs/EVALUATION.md](docs/EVALUATION.md). It is opt-in and paid; live Gemini evaluation has not been run.
- **Manual MCP Inspector procedure:** [docs/MCP_INSPECTOR.md](docs/MCP_INSPECTOR.md). Graphical verification is pending.
- **Evaluator token contract (`POST /api/eval/token`):** Accepts `diet` in `veg | jain | egg | eggetarian | nonveg` (normalizes `eggetarian` -> `egg`), `allergens`, `city`, and `budget`, creates a fresh isolated user per call, returns `{"token": "...", "access_token": "...", ...}`, and is disabled/API-key-gated in staging/production.

---

## Honest Limitations & Future Work

### Not Available in the Current Dataset / Backend
- **Live GPS tracking, delivery partner identity & real-time ETA:** The static dataset contains no dispatch/telemetry feed; order views explicitly state this instead of fabricating ETA or map pins.
- **Road distance and delivery ETA:** No routing provider is configured. With customer-supplied coordinates, the app can show a straight-line geographic distance only, plus a menu-derived preparation estimate. Neither value is road distance, travel duration, or a live/guaranteed delivery ETA.
- **Address coverage:** Delivery address validation currently supports India only: six-digit Indian PIN codes and optional Indian mobile numbers.
- **Live restaurant open/closed status:** `is_open` reflects `dataset_snapshot`, not live kitchen state.
- **Verified allergen-free claims:** Empty allergen lists are returned as `none_listed_unverified` with warnings.
- **Taxes, fees and payments:** Only authoritative dish totals in integer paise are computed; no payment gateway is integrated.

### Good-to-Have & Bonus Roadmap Status

| Feature | Status | Notes |
|---|---|---|
| Readable tool-call traces | **Implemented** | Collapsible verified `tool_calls` log per Genie turn with status, duration, and error code |
| Streaming chat responses | Future work | Current `POST /api/genie/chat` uses non-streaming JSON for deterministic DB persistence and atomic idempotency |
| Preference memory from past orders | Future work | Explicit profile preferences are persisted and enforced; implicit order-history preference inference is not yet implemented |
| Live order tracking via SSE/WebSocket | Blocked by dataset | No real-time kitchen/courier event source exists |
| Voice ordering | Future work | Not implemented in current scope |
| Hinglish support | Partially supported by LLM | Gemini 3.5 Flash Lite understands conversational Hinglish prompts, though no dedicated Hinglish eval benchmark is included |
| Group ordering via shared links | Future work | Carts are strictly single-owner for security isolation |
| Time-of-day / weather recommendations | Future work | No weather API or live kitchen-hours feed is connected |

---

## Demo Script (3–4 Minutes)

1. **Login & Preferences (`/login` → `/profile`):** Sign in via Supabase magic link; set diet (e.g., Vegetarian), exclude an allergen (e.g., Peanut), set city & budget, and save.
2. **Conversational Discovery (`/genie`):** Ask *"Find top-rated South Indian restaurants in Bengaluru."* Show grounded restaurant cards, static `dataset` status pills, and expand the verified `tool_calls` trace.
3. **Menu Recommendations & Guardrails:** Ask for vegetarian dishes from a returned restaurant. Show allergen badges (`none_listed_unverified` warning never claiming allergen-free) and note that saved profile restrictions appear in the active guardrails bar.
4. **Cart Management:** Add a dish from Genie (or browse `/restaurants/[id]`). Show instant header cart badge and server-calculated subtotal synchronization.
5. **Order Preview & Explicit Confirmation:** Ask Genie to preview the order (or click **Preview order** on `/restaurants/[id]`). Highlight integer-paise totals, budget check, expiry time, and that **no order is placed automatically**. (For totals > ₹2,000, show the mandatory unchecked reconfirmation checkbox.)
6. **Orders & Cancellation (`/orders`):** Show order history, audit event timeline, honest tracking disclaimer (no fake GPS), and cancellation with a reason.
7. **MCP & Evaluation Proof:** Mention `/mcp` (8 Streamable HTTP tools sharing the same services) and `eval_report.md` (36/36 passed, 0/27 guardrail violations).

---

## Submission Description & AI Walkthrough Prep

**One-liner:** Twiggy Genie is a dietary-safe, prompt-injection-resistant AI food-commerce platform combining Next.js 16, FastAPI, Supabase PostgreSQL, Gemini 3.5 Flash Lite, and an authenticated remote Streamable HTTP MCP server.

**AI Walkthrough Talking Points:**
- Why we separate the LLM from execution (strict allowlist, server-injected identity/restrictions, gated `place_order`/`cancel_order`/`clear_cart` emitting explicit confirmation cards).
- Why `store=False` + our own PostgreSQL `genie_conversations` / `genie_messages` tables give us ownership isolation, hard deletion, and durable `client_message_id` idempotency.
- How untrusted restaurant/dish text is wrapped and scanned so prompt injection never bypasses backend guardrails or executes XSS in React.
- How integer-paise math, SHA-256 `preview_hash`, `cart.version` checks, and `UNIQUE (user_id, idempotency_key)` prevent stale prices and duplicate orders under concurrency.
- How all metrics in `eval_report.md` are reproduced deterministically without fabricating LLM costs or unavailable live tracking.

---

## Frontend Vercel Deployment Steps

When ready to deploy the frontend to Vercel:
1. Connect the repository in Vercel with **Root Directory** set to `frontend`.
2. Add the three public environment variables (`NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY`, `NEXT_PUBLIC_API_BASE_URL=https://twiggy-genie-staging-api.onrender.com`).
3. Add your deployed Vercel origin (plus `/auth/callback`) to:
   - Staging backend `CORS_ORIGINS` on Render (`twiggy-genie-staging-api`).
   - Supabase Staging **Authentication → URL Configuration → Redirect URLs**.
4. Verify magic-link login, `/restaurants`, `/genie`, and `/orders` against staging.

## AI Usage & Development Transparency

Twiggy Genie integrates Google's Gemini model through the Google GenAI Interactions API to understand natural-language requests and coordinate food-ordering workflows.

### How AI is used

- Understands conversational food requests and user intent.
- Helps users discover restaurants and explore menus.
- Interprets dietary preferences and constraints.
- Selects and invokes available MCP tools.
- Explains recommendations, cart contents and order information.

### Backend responsibilities

The backend remains responsible for authoritative application operations, including:
- Restaurant and menu data retrieval.
- Price calculations and cart management.
- Dietary and allergen checks using available menu data.
- Order previews and order lifecycle operations.
- Authentication, authorization and data validation.

### Development transparency

AI-assisted development tools were used during implementation, debugging and documentation. Project code, integrations, tests and deployment configuration were reviewed during development.


## Evaluator Access

Twiggy Genie uses Supabase authentication with a passwordless email sign-in flow.

### How to access

1. Open the [Live Application](https://twiggy-genie-aiman-5647.vercel.app).
2. Navigate to the sign-in page.
3. Enter an authorized email address.
4. Complete authentication using the magic link received by email.
5. Explore restaurant discovery, menus, dietary preferences, cart management and order workflows.

### Important Notes

- Authentication requires access to the email inbox used for sign-in.
- Evaluator-specific credentials, if required, should be shared privately through the official hackathon submission channel.
- No real payment gateway is integrated.
- The deployed application is intended to remain accessible through 31 January 2027, subject to hosting provider availability.

### Deployment Availability Notice

The application is deployed using Vercel and Render's free hosting tiers. The backend may spin down after periods of inactivity, so the first request can take longer while the service wakes up. Subsequent requests should return to normal once the service is active.

The project is intended to remain accessible through 31 January 2027, subject to free-tier hosting limitations and provider availability.
