from __future__ import annotations

import json
import os
from typing import Any

import anyio
import httpx
import pytest
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings
from app.database.connection import get_db
from app.main import create_app
from app.tests.conftest import _seed_sample_catalog

MCP_ACCEPT = "application/json, text/event-stream"


def _make_parity_app(db_engine):
    prev = os.environ.get("MCP_ENABLED")
    os.environ["MCP_ENABLED"] = "true"
    get_settings.cache_clear()
    try:
        sf = sessionmaker(bind=db_engine, autocommit=False, autoflush=False, expire_on_commit=False)
        with sf() as seed_db:
            _seed_sample_catalog(seed_db)
        app = create_app(session_factory_getter=lambda: sf)

        def _override_db():
            with sf() as db:
                yield db

        app.dependency_overrides[get_db] = _override_db
        return app
    finally:
        if prev is None:
            os.environ.pop("MCP_ENABLED", None)
        else:
            os.environ["MCP_ENABLED"] = prev
        get_settings.cache_clear()


async def _mcp_get_menu(client: httpx.AsyncClient, token: str, arguments: dict[str, Any]) -> list[str]:
    resp = await client.post(
        "/mcp",
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": MCP_ACCEPT,
            "Content-Type": "application/json",
            "Host": "localhost:8000",
        },
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": "get_menu", "arguments": arguments},
        },
    )
    assert resp.status_code == 200, resp.text
    result = resp.json()["result"]
    assert not result.get("isError", False), result
    data = json.loads(result["content"][0]["text"])
    return sorted(item["id"] for item in data["items"])


@pytest.mark.parametrize(
    "diet,allergens,query_params,mcp_args,expected_ids",
    [
        # F2: Authenticated peanut allergen MUST be excluded on REST & MCP with NO query params
        ("veg", ["peanut"], {}, {}, ["D0001", "D0005"]),
        ("nonveg", ["peanut", "shellfish"], {}, {}, ["D0001", "D0003", "D0004", "D0005"]),
        # F3: Request veg_type / jain_friendly filters may NARROW but NEVER widen profile diet
        ("veg", [], {"veg_type": "nonveg"}, {"veg_type": "nonveg"}, []),
        ("veg", [], {"veg_type": "egg"}, {"veg_type": "egg"}, []),
        ("egg", [], {"veg_type": "nonveg"}, {"veg_type": "nonveg"}, []),
        ("egg", [], {"veg_type": "veg"}, {"veg_type": "veg"}, ["D0001", "D0002", "D0005"]),
        ("egg", [], {"veg_type": "egg"}, {"veg_type": "egg"}, ["D0003"]),
        ("egg", [], {}, {}, ["D0001", "D0002", "D0003", "D0005"]),
        ("jain", [], {"veg_type": "nonveg"}, {"veg_type": "nonveg"}, []),
        ("jain", [], {"jain_friendly": "false"}, {"jain_friendly": False}, []),
        ("jain", [], {}, {}, ["D0001"]),
        ("nonveg", [], {"veg_type": "veg"}, {"veg_type": "veg"}, ["D0001", "D0002", "D0005"]),
        ("nonveg", [], {"vegetarian_only": "true"}, {"vegetarian_only": True}, ["D0001", "D0002", "D0005"]),
    ],
)
def test_rest_and_mcp_menu_diet_and_allergen_parity(
    db_engine,
    diet,
    allergens,
    query_params,
    mcp_args,
    expected_ids,
):
    app = _make_parity_app(db_engine)

    async def scenario():
        async with app.router.lifespan_context(app):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://localhost:8000") as client:
                tok = (
                    await client.post(
                        "/api/eval/token",
                        json={"diet": diet, "allergens": allergens},
                    )
                ).json()["access_token"]

                rest_resp = await client.get(
                    "/api/restaurants/R001/menu",
                    params=query_params,
                    headers={"Authorization": f"Bearer {tok}"},
                )
                assert rest_resp.status_code == 200, rest_resp.text
                rest_ids = sorted(item["id"] for item in rest_resp.json()["items"])

                mcp_ids = await _mcp_get_menu(client, tok, {"restaurant_id": "R001", **mcp_args})

                assert rest_ids == expected_ids, f"REST mismatch: {rest_ids} != {expected_ids}"
                assert mcp_ids == expected_ids, f"MCP mismatch: {mcp_ids} != {expected_ids}"
                assert rest_ids == mcp_ids

    anyio.run(scenario)
