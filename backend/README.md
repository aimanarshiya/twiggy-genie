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
- **Database migrations:** Supabase SQL migrations under `supabase/migrations/` are the single source of truth (apply in order): `20261223142349_remote_schema.sql`, `20261223203000_add_commerce_tables.sql`, `20261224205200_add_supabase_identity_to_users.sql`, then `20261225223500_add_genie_conversations.sql`. Never run migrations automatically at app startup.
- **Allergen safety:** Dishes with `allergens: []` are flagged `none_listed_unverified` with a warning (never falsely claimed allergen-free). Missing/malformed allergen records are flagged `unknown` and rejected for users with allergen restrictions.
- **Confirmation & ₹2,000 policy:** `place_order` requires `explicit_confirmation=true`, a valid unexpired `confirmation_id`, matching SHA-256 `preview_hash` (bound to user, cart version, line items, prices, total, and threshold flag), and `reconfirmed_above_threshold=true` whenever total exceeds ₹2,000.00 (`200000` paise).
- **Idempotency:** `UNIQUE (user_id, idempotency_key)` prevents duplicate orders on retries and rejects key reuse for a different confirmation.
- **No fabricated data:** `is_open` explicitly declares `dataset_snapshot`. Order tracking never invents GPS coordinates, delivery partner identity, or live ETA. Evaluation cost is reported as `null` when no LLM tokens are consumed.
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
| `POST` | `/api/orders` | Bearer | Place explicitly confirmed, idempotent order |
| `GET` | `/api/orders` | Bearer | List authenticated user's orders |
| `GET` | `/api/orders/{order_id}` | Bearer | Track authenticated user's order |
| `POST` | `/api/orders/{order_id}/cancel` | Bearer | Cancel order (state-machine enforced + event log) |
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

- **Auth hardening (`POST /api/eval/token`):** Local evaluation callers can only obtain tokens for fresh identities; attempting to reuse an existing `user_id` returns `409 USER_ID_ALREADY_EXISTS` without modifying the stored profile. Staging/production requires a matching `X-Eval-Api-Key` when issuance is enabled. Keep `EVAL_TOKEN_API_KEY` server-side; disable evaluation issuance in production if it is not needed.
- **Production fail-fast validation:** When `ENVIRONMENT=production`, startup fails if `DATABASE_URL` is missing/SQLite, `JWT_SECRET` is missing/weak/placeholder, `EVAL_TOKEN_ENABLED=true` lacks a strong `EVAL_TOKEN_API_KEY`, enabled Supabase customer auth lacks a valid project URL, MCP URLs are not `https://`, or `MCP_ALLOWED_HOSTS` contains invalid/local/test hosts (`testserver`, `localhost`, `127.0.0.1`, `*`). Supabase customer tokens require an asymmetric RS256 or ES256 signing key and reachable project JWKS. Never put `JWT_SECRET`, `EVAL_TOKEN_API_KEY`, Supabase service-role keys, database credentials, or AI provider keys in browser code.
- **Atomic concurrency guarantees:** `add_to_cart` locks the active cart (`SELECT ... FOR UPDATE`), handles simultaneous cart creation via savepoints, and increments quantities atomically via `ON CONFLICT DO UPDATE ... WHERE quantity <= max_item_quantity`. `cancel_order` uses an atomic conditional `UPDATE ... WHERE status IN ('confirmed', 'preparing')` so only one caller cancels and emits `order_cancelled`.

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

1. Review and apply `20261223142349_remote_schema.sql`, `20261223203000_add_commerce_tables.sql`, and `20261224205200_add_supabase_identity_to_users.sql` to the target database in order **before deploying this backend version**. The last migration adds nullable Supabase identity mapping and `is_active`; the code reads `is_active` even for existing evaluation-token authentication. It preserves internal user IDs and cart/order foreign keys.
2. Set production environment variables (`ENVIRONMENT=production`, `DATABASE_URL`, strong `JWT_SECRET`, `CORS_ORIGINS`, `MCP_ALLOWED_HOSTS`, `MCP_ISSUER_URL`, `MCP_RESOURCE_SERVER_URL`). For customer auth, set `SUPABASE_CUSTOMER_AUTH_ENABLED=true` and `SUPABASE_URL` only after the migration; configure the Supabase project for RS256 or ES256 signing. Keep `EVAL_TOKEN_API_KEY` server-side or set `EVAL_TOKEN_ENABLED=false` when evaluation issuance is unnecessary.
3. Run behind HTTPS termination (reverse proxy / PaaS TLS) so `/mcp` is publicly reachable over HTTPS.
4. Probe `/health` for readiness (`200` with `api`, `database`, `mcp` all `healthy`).
5. Never commit `.env`, `.venv/`, or generated `__pycache__/` files.
