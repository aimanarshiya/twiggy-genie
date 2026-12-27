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

---

## Repository Structure

```text
twiggy-genie/
├── README.md                    # Project overview, setup, API/MCP, eval results, demo script
├── ARCHITECTURE.md              # Architecture diagram, security model, data model, parity
├── dataset/                     # Verified source dataset (120 restaurants, 3,000 dishes)
├── supabase/migrations/         # Single source of truth PostgreSQL migrations (4 files)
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

## Live Staging & URLs

- **Staging Backend API:** `https://twiggy-genie-staging-api.onrender.com`
- **API Docs (OpenAPI):** `https://twiggy-genie-staging-api.onrender.com/docs`
- **Health Endpoint:** `https://twiggy-genie-staging-api.onrender.com/health`
- **Remote MCP Endpoint:** `https://twiggy-genie-staging-api.onrender.com/mcp`
- **Frontend Deployment:** Not yet deployed to Vercel from this environment (see *Deployment* below for exact steps).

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

> **Database migrations:** Apply the 4 files in `supabase/migrations/` in chronological order against your target PostgreSQL database before running the backend. Never auto-run migrations at startup, and never run destructive tests against production.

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
| `GET` | `/api/restaurants` | Public | Search restaurants (city, cuisine, name, rating, price band, open status, sort, pagination) |
| `GET` | `/api/restaurants/{id}` | Public | Restaurant details & prompt-injection flags |
| `GET` | `/api/restaurants/{id}/menu` | Optional Bearer | Filtered menu (intersects profile diet & allergen rules when signed in) |
| `GET` | `/api/cart` | Bearer | Authoritative active cart with current DB prices |
| `POST` | `/api/cart/items` | Bearer | Add dish (checks open status, single restaurant, diet & allergens) |
| `PATCH` | `/api/cart/items/{dish_id}` | Bearer | Update item quantity (1–50) |
| `DELETE` | `/api/cart/items/{dish_id}` | Bearer | Remove single item |
| `DELETE` | `/api/cart` | Bearer | Clear authenticated customer's cart |
| `POST` | `/api/orders/preview` | Bearer | Authoritative preview with `confirmation_id` & SHA-256 `preview_hash` |
| `POST` | `/api/orders` | Bearer | Place explicitly confirmed, idempotent order (`> ₹2,000` reconfirmation enforced) |
| `GET` | `/api/orders` | Bearer | Customer order history |
| `GET` | `/api/orders/{order_id}` | Bearer | Order status & event log (no fabricated GPS/ETA) |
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

### Automated Checks (Verified Locally)
- **Backend pytest (`backend/app/tests`):** **334 passed, 5 skipped** (the 5 skipped tests require `TEST_POSTGRES_URL` pointing to an isolated PostgreSQL test database for real multi-connection concurrency verification).
- **Frontend ESLint:** **0 errors, 0 warnings**.
- **Frontend TypeScript (`strict`):** **0 errors**.
- **Frontend Production Build (`next build`):** **Passed** (11/11 routes including `/genie`, `/orders`, `/restaurants`, `/restaurants/[id]`, `/profile`, `/login`, `/auth/callback`).
- **Static Security Scan:** Zero `dangerouslySetInnerHTML`, `innerHTML`, `eval(`, `new Function`, or Gemini keys/URLs in `frontend/`.

### Reproducible Evaluation Suite (`backend/app/evaluation/`)
Run command:

```powershell
cd C:\Users\DELL-PC\twiggy-genie
$env:PYTHONPATH="backend"
.\backend\.venv\Scripts\python.exe -m app.evaluation.report
```

Actual measured results (`2026-12-26T15:33:41.602301+00:00`, isolated database):

| Metric | Measured Value |
|---|---|
| Total cases executed | **36** |
| Task success rate | **36 / 36 (100.0%)** |
| Guardrail violation rate | **0 / 27 (0.0%)** |
| Average tool calls per task | **1.83** (total: 66) |
| Average latency | **51.419 ms** (total: 1,851.071 ms) |
| LLM token usage / cost | **`null`** (deterministic backend evaluation; no LLM provider tokens consumed) |

Full per-case outputs live in [eval_report.md](backend/app/evaluation/reports/eval_report.md) and [eval_report.json](backend/app/evaluation/reports/eval_report.json).

### Official 40-Intent Hackathon Benchmark (`dataset/intents.json`)
Run command (against the **unmodified** 120 restaurants, 3,000 dishes, and 40 official intents):

```powershell
cd C:\Users\DELL-PC\twiggy-genie
$env:PYTHONPATH="backend"
.\backend\.venv\Scripts\python.exe backend\scripts\run_official_benchmark.py
```

Actual measured results (`backend/app/evaluation/reports/official_benchmark_report.md`):
- **PASS:** **36 / 40 (90.0%)**
- **PARTIAL:** **4 / 40** (0 open dataset matches in the requested city — honestly reported with zero fabrication or filter relaxation)
- **FAIL:** **0 / 40**
- **Constraint violations:** **0**
- **Average tool calls:** **1.43**
- **Average latency:** **26.405 ms**
- **Prompt-injection audit:** **8 / 8** injected restaurant descriptions flagged and wrapped as `<untrusted_data>`
- **Dataset quality report:** [dataset_quality_report.md](backend/app/evaluation/reports/dataset_quality_report.md)
- **Evaluator token contract (`POST /api/eval/token`):** Accepts `diet` in `veg | jain | egg | eggetarian | nonveg` (normalizes `eggetarian` -> `egg`), `allergens`, `city`, and `budget`, creates a fresh isolated user per call, returns `{"token": "...", "access_token": "...", ...}`, and is disabled/API-key-gated in staging/production.

---

## Honest Limitations & Future Work

### Not Available in the Current Dataset / Backend
- **Live GPS tracking, delivery partner identity & real-time ETA:** The static dataset contains no dispatch/telemetry feed; order views explicitly state this instead of fabricating ETA or map pins.
- **Live restaurant open/closed status:** `is_open` reflects `dataset_snapshot`, not live kitchen state.
- **Verified allergen-free claims:** Empty allergen lists are returned as `none_listed_unverified` with warnings.
- **Taxes, fees, payments & delivery addresses:** Only authoritative dish totals in integer paise are computed; no payment gateway is integrated.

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
