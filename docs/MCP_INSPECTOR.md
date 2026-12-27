# MCP Inspector verification (local only)

This guide documents manual verification for the existing authenticated Streamable HTTP MCP endpoint. It does not add or expose lifecycle simulator tools. Run it against a local backend and isolated test database, never against production. The guide does not claim that graphical Inspector verification has already been performed.

## Start a local backend

Configure the backend with an isolated local PostgreSQL or SQLite database, local JWT settings, and `MCP_ENABLED=true`. Start the existing API from `backend/`:

```powershell
.\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000
```

Use `http://127.0.0.1:8000/mcp` as the Streamable HTTP endpoint. Do not point the Inspector at a hosted service for this procedure.

## Authenticate

Use a disposable local test identity and a token issued by the local evaluator token endpoint. Keep any local test credential in your shell or Inspector session; do not paste it into this document, source control, or screenshots. If local MCP auth is configured for Supabase customer JWTs, use a disposable local Supabase test identity instead.

## Discover and inspect tools

Initialize the connection, then inspect the tool list and each input schema. The expected public tool names are exactly:

`search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`.

`place_order` is listed for schema inspection only. Do not invoke it during this guide.

## Safe calls

Use `search_restaurants` with a known dataset city and a small page size, `get_menu` with a known restaurant ID, and `view_cart` for the disposable identity. These calls do not create an order. If an existing order ID is available in the isolated database, `track_order` is also read only. Do not call `add_to_cart`, `preview_order`, `cancel_order`, or `place_order` during manual verification.

Check that response fields are structured as documented, dietary restrictions are applied for the test identity, and restaurant/dish text is returned as data rather than treated as instructions.

## Error checks

Verify that a missing or invalid bearer token is rejected, malformed tool arguments return a tool error without stack details, an unknown restaurant returns a safe not-found error, and an unknown order cannot disclose another user's order. Confirm Streamable HTTP uses the expected JSON or event-stream response and JSON-RPC error envelope.

## Automation and manual status

The automated protocol, authentication, discovery, isolation and tool behavior checks live in `backend/app/tests/test_mcp.py`. Graphical MCP Inspector use is a manual step and remains pending until a person runs this guide in the Inspector.
