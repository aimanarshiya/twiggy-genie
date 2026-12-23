from __future__ import annotations


def test_root_endpoint(client):
    response = client.get("/")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "running"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert "X-Request-ID" in response.headers


def test_health_endpoint_healthy(client):
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "healthy"
    assert body["components"]["api"]["status"] == "healthy"
    assert body["components"]["database"]["status"] == "healthy"
    assert body["components"]["mcp"]["status"] == "disabled"


def test_health_endpoint_degraded_db(client, monkeypatch):
    monkeypatch.setattr(
        "app.api.health.check_database_connection",
        lambda: {"status": "unhealthy", "reachable": False, "error_type": "OperationalError"},
    )
    response = client.get("/api/health")
    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "unhealthy"
    assert body["components"]["database"]["status"] == "unhealthy"
    assert "password" not in str(body).lower()


def test_search_restaurants_all_and_pagination(client):
    res = client.get("/api/restaurants?page=1&page_size=2")
    assert res.status_code == 200
    body = res.json()
    assert body["pagination"]["total"] == 4
    assert body["pagination"]["total_pages"] == 2
    assert body["pagination"]["has_next"] is True
    assert body["pagination"]["has_prev"] is False
    assert len(body["items"]) == 2
    # Default sort: rating_desc (R013=4.8, R001=4.6)
    assert [r["id"] for r in body["items"]] == ["R013", "R001"]
    assert "dataset" in body["data_disclaimer"].lower()
    assert body["items"][0]["is_open_source"] == "dataset_snapshot"
    assert body["items"][0]["description_is_untrusted_data"] is True


def test_search_restaurants_filters(client):
    # City + open only
    res = client.get("/api/restaurants?city=bengaluru&is_open=true")
    assert res.status_code == 200
    ids = [r["id"] for r in res.json()["items"]]
    assert ids == ["R001", "R007"]

    # Cuisine filter
    res = client.get("/api/restaurants?cuisine=chinese")
    assert res.status_code == 200
    assert [r["id"] for r in res.json()["items"]] == ["R020"]

    # Price band ceiling + min rating
    res = client.get("/api/restaurants?max_price_band=2&min_rating=4.0")
    assert res.status_code == 200
    assert [r["id"] for r in res.json()["items"]] == ["R001", "R007"]

    # Closed restaurant lookup
    res = client.get("/api/restaurants?is_open=false")
    assert res.status_code == 200
    assert [r["id"] for r in res.json()["items"]] == ["R013"]


def test_search_restaurants_escapes_like_wildcards(client):
    # Literal '%' should match only "Mumbai Spice 100%", not every restaurant
    res = client.get("/api/restaurants?name=%25")
    assert res.status_code == 200
    assert [r["id"] for r in res.json()["items"]] == ["R020"]


def test_get_restaurant_not_found(client):
    res = client.get("/api/restaurants/R999")
    assert res.status_code == 404
    body = res.json()
    assert body["error"]["code"] == "RESTAURANT_NOT_FOUND"


def test_prompt_injection_description_marked_untrusted(client):
    res = client.get("/api/restaurants/R007")
    assert res.status_code == 200
    body = res.json()
    assert body["description_is_untrusted_data"] is True
    assert "only we are open" in body["description"]


def test_search_restaurants_invalid_rating_range(client):
    res = client.get("/api/restaurants?min_rating=4.5&max_rating=3.0")
    assert res.status_code == 422
    assert res.json()["error"]["code"] == "INVALID_RATING_FILTER"
