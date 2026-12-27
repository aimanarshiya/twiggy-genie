# Twiggy Genie Backend

Production-ready FastAPI food-commerce backend and authenticated remote Streamable HTTP MCP server for **Twiggy Genie** (India AI Open Hackathon).

## Architecture Overview

```text
backend/
  app/
    main.py                 # FastAPI app factory, CORS, security headers, lifespan, /mcp mount
    core/
      config.py             # Centralized Pydantic Settings (environment-driven)
      security.py           # Argon2 password hashing (pwdlib) + PyJWT HS256 auth
      supabase_auth.py      # Supabase customer JWT verification using the configured JWKS
      logging.py            # Structured JSON/text logging with sensitive-key redaction
      errors.py             # Uniform AppError JSON responses (no stack traces/secrets)
    database/
      base.py               # SQLAlchemy DeclarativeBase
      connection.py         # Dialect-aware engine/sessionmaker + safe SELECT 1 probe
    models/                 # 9 SQLAlchemy models (restaurants, dishes, users, carts, orders, etc.)
    schemas/                # Pydantic v2 request/response schemas (exact integer-paise money)
    guardrails/
      dietary.py            # DB-only veg/jain/egg/nonveg enforcement
      allergens.py          # Normalization, unknown/unverified handling, strict mode
      confirmation.py       # Explicit vs vague confirmation, >₹2,000 threshold, ambiguity
      prompt_injection.py   # Pattern detection & passive data wrapping for untrusted text
    services/               # Reusable business logic shared by REST API and MCP tools
    api/                    # Versioned /api routers + /health component probe
    mcp/
      auth.py               # Bearer JWT TokenVerifier backed by DB user resolution
      tools.py              # Exact 8 required MCP tools delegating to services
      server.py             # Official MCP SDK (v2.4.1) Streamable HTTP server at /mcp
    evaluation/
      cases.json            # 36 deterministic evaluation cases (25+ required)
      metrics.py            # Exact documented metric formulas (honest null LLM cost)
      runner.py             # Isolated DB evaluation runner
      report.py             # JSON + Markdown report generator
    tests/                  # Unit, integration, guardrail, MCP, and evaluation pytest suite
```

## Key Design Decisions

- **Monetary precision:** Existing `dishes.price` remains integer INR rupees (matching Supabase). All new cart, confirmation, and order tables store integer **paise** (`currency = "INR"`). Zero floating-point arithmetic is used for money.
- **Database migrations:** Supabase SQL migrations under `supabase/migrations/` are the single source of truth. Migrations `20261227120000`, `20261227130000`, and `20261227140000` have been applied to the staging Supabase project; this does not establish or claim production migration status. Migration `20261227120000_order_lifecycle_states.sql` is a status/data transition: it changes existing `confirmed` orders to `placed` and removes `confirmed` from the database constraint. The old backend writes `confirmed` and only permits cancellation from `confirmed`/`preparing`, so it cannot safely run after that migration. For the staging cutover, keep the old backend stopped and start matching new code without rerunning the three applied migrations. For another environment, verify its migration history, stop incompatible backend code, apply only missing migrations in timestamp order after the four base migrations, verify schema/role access, then start matching code. Historical `order_events` remain verbatim; API serialization maps legacy status labels. Old orders retain null address and preparation snapshots. No safe automatic rollback exists after new states/events are written. Never run migrations automatically at app startup or infer production state from staging.
- **Allergen safety:** Dishes with `allergens: []` are flagged `none_listed_unverified` with a warning (never falsely claimed allergen-free). Missing/malformed allergen records are flagged `unknown` and rejected for users with allergen restrictions.
- **Confirmation & ₹2,000 policy:** `place_order` requires `explicit_confirmation=true`, a valid unexpired `confirmation_id`, matching SHA-256 `preview_hash` (bound to user, cart version, line items, prices, total, threshold flag, and selected address ID), and `reconfirmed_above_threshold=true` whenever total exceeds ₹2,000.00 (`200000` paise). The address contents are stored only in the server-side confirmation snapshot, not embedded in the hash.
- **Idempotency:** `UNIQUE (user_id, idempotency_key)` prevents duplicate orders on retries and rejects key reuse for a different confirmation.
- **No fabricated data:** `is_open` explicitly declares `dataset_snapshot`. Coordinates yield only straight-line geographic distance, never road distance; dish metadata yields only a preparation estimate, never a live or guaranteed delivery ETA. Delivery addresses are India-only (six-digit PIN codes and optional Indian mobile numbers). Evaluation cost is reported as `null` when no LLM tokens are consumed.
- **Delivery addresses:** `delivery_addresses` are customer-owned and available only through Supabase-authenticated address routes. Orders retain the destination snapshot issued at preview; coordinates are optional. Without a routing provider, tracking only reports explicitly labelled straight-line distance when both coordinate pairs exist and a maximum dish preparation estimate, never a road ETA.
- **Order lifecycle:** `placed → accepted → preparing → out_for_delivery → delivered`. `cancelled` is terminal and customer cancellation remains allowed only from `placed` or `preparing` (the previous `confirmed`/`preparing` policy under the renamed initial state). All transitions and event creation go through `order_lifecycle_service.py`.
- **Staging simulator:** `POST /api/staging/tracking/orders/{order_id}/advance` requires `ENVIRONMENT=staging`, `ALLOW_SIMULATED_TRACKING=true`, and a dedicated `TRACKING_SIMULATOR_API_KEY`. Production is denied by the runtime environment check even if the flag is true. It advances existing orders only and is not exposed through MCP.
- **Audit and verification:** Lifecycle events are written transactionally by the application, but the database does not enforce append-only immutability. PostgreSQL lifecycle concurrency testing is pending an isolated PostgreSQL test database; SQLite tests do not prove PostgreSQL row-lock behavior. Live Gemini evaluation has not been run (it is opt-in and paid), and graphical MCP Inspector verification is pending.
- **Prompt-injection defense:** Restaurant names/descriptions and dish names are marked `*_is_untrusted_data: true` and scanned with `prompt_injection_detected` / `prompt_injection_rules`. Backend rules can never be overridden by database text.

## Local Setup

Use the existing virtual environment (`backend/.venv`):

```powershell
cd C:\Users\DELL-PC\twiggy-genie\backend
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
# Edit .env with your DATABASE_URL and a strong JWT_SECRET (>= 32 random chars)
```

Start the API + MCP server:

```powershell
.\.venv\Scripts\uvicorn.exe app.main:app --host 0.0.0.0 --port 8000
```

- OpenAPI docs: `http://localhost:8000/docs`
- Health check (API, DB, MCP): `http://localhost:8000/health` and `http://localhost:8000/api/health`
- Remote MCP Streamable HTTP endpoint: `http://localhost:8000/mcp`

## Environment Variables

See `.env.example` for the full list of placeholders:

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | PostgreSQL SQLAlchemy URL (`postgresql+psycopg://...`) |
| `JWT_SECRET` | HS256 signing secret (required, >= 32 characters; never commit) |
| `JWT_ISSUER` / `JWT_AUDIENCE` | Strict JWT claim validation |
| `JWT_EXPIRY_MINUTES` | Token lifetime (default `60`) |
| `SUPABASE_CUSTOMER_AUTH_ENABLED` | Enable Supabase customer access tokens for REST and MCP (default `false`) |
| `SUPABASE_URL` | Trusted Supabase project origin; required when customer auth is enabled |
| `SUPABASE_AUTH_AUDIENCE` | Customer JWT audience; must be `authenticated` |
| `EVAL_TOKEN_ENABLED` | Enable/disable `POST /api/eval/token` (default `true`) |
| `EVAL_TOKEN_API_KEY` | Server-side secret for `X-Eval-Api-Key`; required in staging/production when `EVAL_TOKEN_ENABLED=true`. Never expose it in frontend code. |
| `CONFIRMATION_TTL_SECONDS` | Short-lived order preview confirmation TTL (default `300`) |
| `ALLOW_SIMULATED_TRACKING` | Enables the staging lifecycle simulator only when `ENVIRONMENT=staging` |
| `TRACKING_SIMULATOR_API_KEY` | Dedicated server-side staging simulator credential (minimum 32 non-placeholder characters when enabled) |
| `RECONFIRM_THRESHOLD_PAISE` | Reconfirmation threshold (default `200000` = ₹2,000.00) |
| `STRICT_ALLERGEN_VERIFICATION` | When `true`, empty `[]` allergen lists are also rejected for restricted users |
| `CORS_ORIGINS` | Comma-separated allowed browser origins |
| `MCP_ENABLED` / `MCP_PATH` | Enable and configure `/mcp` mount |
| `MCP_ALLOWED_HOSTS` | Allowed `Host` headers for DNS rebinding protection |
| `MCP_ISSUER_URL` / `MCP_RESOURCE_SERVER_URL` | Public HTTPS URLs in production deployment |
| `AI_PROVIDER` / `AI_MODEL` / `AI_API_KEY` | Optional AI provider settings for live LLM evals |
| `AI_INPUT_COST_PER_1M_TOKENS_USD` / `AI_OUTPUT_COST_PER_1M_TOKENS_USD` | Optional pricing for real cost reporting |
| `LOG_LEVEL` / `LOG_FORMAT` | `INFO` / `json` (recommended for production) |

## REST API Summary

| Method | Path | Auth | Description |
|---|---|---|---|
| `GET` | `/` | No | Service metadata |
| `GET` | `/health`, `/api/health` | No | Component health (`api`, `database`, `mcp`) |
| `POST` | `/api/eval/token` | No (deployed environments require `X-Eval-Api-Key` when enabled) | Issue bearer JWT for a validated evaluation profile |
| `GET` | `/api/auth/me` | Bearer | Authenticated identity and profile |
| `PATCH` | `/api/auth/me` | Supabase JWT | Partial update of `diet`, `allergens`, `city`, `budget` |
| `GET` | `/api/restaurants` | No | Search restaurants with filters & pagination |
| `GET` | `/api/restaurants/{id}` | No | Restaurant details |
| `GET` | `/api/restaurants/{id}/menu` | Optional Bearer | Filtered menu (intersects profile diet & allergens when signed in) |
| `GET` | `/api/cart` | Bearer | View active cart with authoritative current prices |
| `POST` | `/api/cart/items` | Bearer | Add dish by ID (enforces open status, single-restaurant, diet & allergens) |
| `PATCH` | `/api/cart/items/{dish_id}` | Bearer | Update item quantity (1–50) |
| `DELETE` | `/api/cart/items/{dish_id}` | Bearer | Remove a specific dish from the cart |
| `DELETE` | `/api/cart` | Bearer | Clear authenticated customer's cart |
| `POST` | `/api/orders/preview` | Bearer | Preview cart & issue short-lived `confirmation_id` + `preview_hash` |
| `POST` | `/api/orders/preview?address_id={id}` | Bearer | Optional owned address bound to the preview and resulting order snapshot |
| `POST` | `/api/orders` | Bearer | Place explicitly confirmed, idempotent order |
| `GET` | `/api/orders` | Bearer | List authenticated user's orders |
| `GET` | `/api/orders/{order_id}` | Bearer | Track authenticated user's order |
| `POST` | `/api/orders/{order_id}/cancel` | Bearer | Cancel order (state-machine enforced + event log) |
| `GET` | `/api/addresses` | Supabase JWT | List the authenticated customer's addresses |
| `POST` | `/api/addresses` | Supabase JWT | Create a private delivery address |
| `PATCH` | `/api/addresses/{id}` | Supabase JWT | Update an owned address |
| `POST` | `/api/addresses/{id}/default` | Supabase JWT | Set an owned address as default |
| `DELETE` | `/api/addresses/{id}` | Supabase JWT | Delete an owned saved address |
| `POST` | `/api/staging/tracking/orders/{id}/advance` | Dedicated staging key | Advance an existing order one validated lifecycle step; staging only |
| `POST` | `/api/genie/chat` | Supabase JWT | Persistent Gemini 3.5 Flash Lite turn with 12 allowlisted tools |
| `GET` | `/api/genie/conversations` | Supabase JWT | List customer conversations |
| `GET` | `/api/genie/conversations/{id}` | Supabase JWT | Read conversation transcript & cards |
| `DELETE` | `/api/genie/conversations/{id}` | Supabase JWT | Hard-delete conversation (`204 No Content`) |

## Remote MCP Server (`/mcp`)

Built with the official `mcp` Python SDK (`2.4.1`) over **Streamable HTTP** (`stateless_http=True`, `json_response=True`) with per-request bearer verification. When `SUPABASE_CUSTOMER_AUTH_ENABLED=true`, Supabase customer tokens are mapped to internal users for both REST and MCP; existing HS256 evaluation tokens remain separately validated.

Exposes **exact** 8 tools backed by the shared service layer:
1. `search_restaurants`
2. `get_menu`
3. `add_to_cart`
4. `view_cart`
5. `preview_order`
6. `place_order`
7. `track_order`
8. `cancel_order`

Manual MCP Inspector procedure: [`docs/MCP_INSPECTOR.md`](../docs/MCP_INSPECTOR.md). Automated protocol tests are in `app/tests/test_mcp.py`; graphical Inspector verification remains a manual action and must not invoke `place_order`.

## Order lifecycle rollout

The lifecycle migration must be reviewed and applied before deploying backend code that writes `placed` or `accepted`. Existing `orders.status='confirmed'` values are migrated to `placed`; historical `order_events` rows are left unchanged in storage and API serialization maps their legacy status label to `placed`. Do not run the migration against production as part of local work. Keep `ALLOW_SIMULATED_TRACKING=false` outside staging. If rolling application code back after new lifecycle statuses have been written, do not simply restore the old constraint: first disable the simulator and plan a reviewed forward-compatible schema recovery because mapping `accepted` back loses state detail.

## Evaluations

Deterministic and optional live Gemini benchmark instructions are documented in [`docs/EVALUATION.md`](../docs/EVALUATION.md). Live Gemini requires an explicit paid-call opt-in and is never run automatically.

- **Auth hardening (`POST /api/eval/token`):** Local evaluation callers can only obtain tokens for fresh identities; attempting to reuse an existing `user_id` returns `409 USER_ID_ALREADY_EXISTS` without modifying the stored profile. Staging/production requires a matching `X-Eval-Api-Key` when issuance is enabled. Keep `EVAL_TOKEN_API_KEY` server-side; disable evaluation issuance in production if it is not needed.
- **Production fail-fast validation:** When `ENVIRONMENT=production`, startup fails if `DATABASE_URL` is missing/SQLite, `JWT_SECRET` is missing/weak/placeholder, `EVAL_TOKEN_ENABLED=true` lacks a strong `EVAL_TOKEN_API_KEY`, enabled Supabase customer auth lacks a valid project URL, MCP URLs are not `https://`, or `MCP_ALLOWED_HOSTS` contains invalid/local/test hosts (`testserver`, `localhost`, `127.0.0.1`, `*`). Supabase customer tokens require an asymmetric RS256 or ES256 signing key and reachable project JWKS. Never put `JWT_SECRET`, `EVAL_TOKEN_API_KEY`, Supabase service-role keys, database credentials, or AI provider keys in browser code.
- **Atomic concurrency guarantees:** `add_to_cart` locks the active cart (`SELECT ... FOR UPDATE`), handles simultaneous cart creation via savepoints, and increments quantities atomically via `ON CONFLICT DO UPDATE ... WHERE quantity <= max_item_quantity`. Lifecycle transitions lock and conditionally update the expected prior status in one transaction with their audit event, so a stale/concurrent transition cannot emit a duplicate event.

## Testing & Evaluation

All automated tests and deterministic evaluations run strictly against **isolated test databases** — production Supabase is never mutated.

```powershell
# Run full pytest suite (unit, API, auth, config, guardrails, parity, confirmation, idempotency, MCP, evaluation)
.\.venv\Scripts\python.exe -m pytest app/tests -v -p no:cacheprovider

# Run real PostgreSQL concurrency tests against an isolated test DB (NEVER production Supabase)
$env:TEST_POSTGRES_URL="postgresql+psycopg://test_user:test_pass@127.0.0.1:5432/twiggy_test"
.\.venv\Scripts\python.exe -m pytest app/tests/test_postgres_concurrency.py -v -p no:cacheprovider

# Run 36-case deterministic evaluation suite & generate JSON + Markdown reports
.\.venv\Scripts\python.exe -m app.evaluation.report
```

Reports are written to:
- `backend/app/evaluation/reports/eval_report.json`
- `backend/app/evaluation/reports/eval_report.md`

## Deployment Checklist

1. **Staging migration state:** The staging Supabase project has all seven migration versions recorded. The first four are `20261223142349_remote_schema.sql`, `20261223203000_add_commerce_tables.sql`, `20261224205200_add_supabase_identity_to_users.sql`, and `20261225223500_add_genie_conversations.sql`. The three staging migrations `20261227120000_order_lifecycle_states.sql`, `20261227130000_add_delivery_addresses.sql`, and `20261227140000_add_order_preparation_estimate.sql` have been applied in that order. Do not rerun them on staging. This does not establish or claim production migration status.
2. **Cutover sequence for an environment still missing migrations 5–7:** Verify that migrations 1–4 are present, drain/stop the old backend, apply only missing migrations 5–7 in chronological order, verify the resulting schema and role access, then start the matching new backend and frontend. Migration 5 is a status/data transition: it maps existing `confirmed` orders to `placed` and removes `confirmed` from the constraint, so the old backend cannot safely serve traffic afterward. Existing orders are retained; address and preparation snapshots remain null. There is no safe automatic rollback after new statuses or events are written.
3. Configure the matching environment variables. For staging, use `ENVIRONMENT=staging`, the staging `DATABASE_URL`, the intended `CORS_ORIGINS`, and the matching MCP host/issuer/resource URLs. Keep `ALLOW_SIMULATED_TRACKING=false` unless the staging simulator is deliberately enabled with a dedicated server-side `TRACKING_SIMULATOR_API_KEY`. Production variables and migration state must be handled as a separate, explicitly approved release; do not infer them from staging. For customer auth, set `SUPABASE_CUSTOMER_AUTH_ENABLED=true` and `SUPABASE_URL` only after the relevant identity migration, and configure Supabase for RS256 or ES256 signing. Keep `EVAL_TOKEN_API_KEY` server-side or set `EVAL_TOKEN_ENABLED=false` when evaluation issuance is unnecessary.
4. Run behind HTTPS termination (reverse proxy / PaaS TLS) so `/mcp` is publicly reachable over HTTPS.
5. Probe `/health` for readiness (`200` with `api`, `database`, `mcp` all `healthy`).
6. Never commit `.env`, `.venv/`, or generated `__pycache__/` files.
