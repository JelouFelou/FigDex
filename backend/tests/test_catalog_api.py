import json
from pathlib import Path
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.providers.rebrickable import RebrickableProvider


def test_catalog_search_is_transient_and_set_lookup_uses_fixed_host(data_dir):
    fixture = json.loads((Path(__file__).parent / "fixtures/rebrickable.json").read_text())
    requests = []

    def handle(request):
        requests.append(request)
        assert request.url.host == "rebrickable.com"
        assert request.headers["Authorization"] == "key fixture-key"
        return httpx.Response(200, json=fixture)

    upstream = httpx.AsyncClient(transport=httpx.MockTransport(handle))
    with TestClient(
        create_app(Settings(data_dir=data_dir), RebrickableProvider(upstream, "fixture-key")),
        base_url="http://localhost",
    ) as client:
        search = client.get("/api/v1/catalog/search", params={"q": "Jay", "page": 1})
        assert search.status_code == 200
        assert search.json()["items"][0]["name"] == "Synthetic Jay"
        assert search.json()["items"][0]["season"] is None
        assert client.get("/api/v1/statistics").json()["copies"] == 0
        sets = client.get("/api/v1/catalog/sets/70614-1/figures")
        assert sets.status_code == 200
        assert requests[1].url.path == "/api/v3/lego/sets/70614-1/minifigs/"
        assert client.get("/api/v1/catalog/sets/70614/figures").status_code == 503
    assert len(requests) == 2


def test_missing_key_and_invalid_query_are_explicit(client):
    assert (
        client.get("/api/v1/catalog/search", params={"q": "Jay", "page": 1}).json()["code"]
        == "catalog_key_missing"
    )
    assert client.get("/api/v1/catalog/search", params={"q": "J", "page": 1}).status_code == 422


def test_catalog_choice_creates_only_selected_figure_and_is_idempotent(data_dir):
    fixture = json.loads((Path(__file__).parent / "fixtures/rebrickable.json").read_text())

    def handle(request):
        assert request.url.path == "/api/v3/lego/minifigs/fig-900001/"
        return httpx.Response(200, json=fixture["results"][0])

    upstream = httpx.AsyncClient(transport=httpx.MockTransport(handle))
    with TestClient(
        create_app(Settings(data_dir=data_dir), RebrickableProvider(upstream, "fixture-key")),
        base_url="http://localhost",
    ) as client:
        status = client.get(
            "/api/v1/catalog/status", params={"ids": "fig-900001,fig-900002"}
        ).json()
        assert status == {
            "fig-900001": {"quantity": 0, "lego": 0, "replica": 0,
                           "third_party": 0, "damaged": 0, "wishlist": False},
            "fig-900002": {"quantity": 0, "lego": 0, "replica": 0,
                           "third_party": 0, "damaged": 0, "wishlist": False},
        }
        key = str(uuid4())
        endpoint = "/api/v1/catalog/figures/fig-900001/collection"
        headers = {"Idempotency-Key": key, "X-FigDex-Request": "1"}
        payload = {"origin": "lego", "condition": "used", "quantity": 2}
        first = client.post(endpoint, json=payload, headers=headers)
        assert first.status_code == 201
        assert client.post(endpoint, json=payload, headers=headers).json() == first.json()
        assert client.get("/api/v1/statistics").json()["copies"] == 2
        assert client.get("/api/v1/catalog/status", params={"ids": "fig-900001"}).json()[
            "fig-900001"
        ]["quantity"] == 2
        wishlist = client.post(
            "/api/v1/catalog/figures/fig-900001/wishlist",
            json={"desired_origin": "lego", "quantity_remaining": 1},
            headers={"Idempotency-Key": str(uuid4()), "X-FigDex-Request": "1"},
        )
        assert wishlist.status_code == 201
        assert wishlist.json()["figure_id"] == first.json()["figure_id"]
        assert client.get("/api/v1/catalog/status", params={"ids": "fig-900001"}).json()[
            "fig-900001"
        ]["wishlist"] is True
        assert client.get("/api/v1/statistics").json()["variants"] == 1
