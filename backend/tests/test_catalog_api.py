import json
from pathlib import Path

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
