from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.backup import snapshot
from app.config import Settings
from app.main import create_app


def add(client, payload, key=None):
    return client.post(
        "/api/v1/collection",
        json=payload,
        headers={
            "X-FigDex-Request": "1",
            "Idempotency-Key": key or str(uuid4()),
        },
    )


def test_original_replica_and_duplicates(client):
    original = add(client, {"name": "Jay", "origin": "lego", "condition": "used", "quantity": 3})
    assert original.status_code == 201
    figure_id = original.json()["figure_id"]
    replica = add(
        client,
        {
            "figure_id": figure_id,
            "origin": "replica",
            "condition": "new",
            "quantity": 2,
        },
    )
    assert replica.status_code == 201
    page = client.get("/api/v1/collection").json()
    assert page["total"] == 2
    assert [(item["origin"], item["quantity"]) for item in page["items"]] == [
        ("lego", 3),
        ("replica", 2),
    ]
    assert client.get("/api/v1/statistics").json() == {
        "copies": 5,
        "variants": 1,
        "groups": 2,
        "duplicates": 3,
    }


def test_variant_gallery_combines_origins_without_losing_copies(client):
    original = add(client, {
        "name": "Jay ZX", "origin": "lego", "condition": "used", "quantity": 2,
    })
    figure_id = original.json()["figure_id"]
    add(client, {"figure_id": figure_id, "origin": "replica", "condition": "used"})
    add(client, {"figure_id": figure_id, "origin": "lego", "condition": "damaged"})
    page = client.get("/api/v1/collection/variants").json()
    assert page["total"] == 1
    card = page["items"][0]
    assert card["figure_id"] == figure_id
    assert {key: card[key] for key in (
        "quantity", "lego", "replica", "third_party", "damaged"
    )} == {"quantity": 4, "lego": 3, "replica": 1, "third_party": 0, "damaged": 1}
    replica_filter = client.get("/api/v1/collection/variants?origin=replica").json()
    assert replica_filter["total"] == 1
    assert replica_filter["items"][0]["quantity"] == 4
    assert client.put(
        f"/api/v1/favorites/{figure_id}", headers={"X-FigDex-Request": "1"}
    ).status_code == 200
    assert client.get("/api/v1/collection/variants?favorites_only=true").json()["total"] == 1
    assert client.delete(
        f"/api/v1/favorites/{figure_id}", headers={"X-FigDex-Request": "1"}
    ).status_code == 200
    assert client.get("/api/v1/collection/variants?favorites_only=true").json()["total"] == 0
    assert client.get("/api/v1/statistics").json()["copies"] == 4


def test_concurrent_retry_is_atomic(client):
    key = str(uuid4())
    payload = {"name": "Wilkołak", "origin": "third_party", "condition": "used"}
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: add(client, payload, key), range(2)))
    assert [r.status_code for r in results] == [201, 201]
    assert results[0].json() == results[1].json()
    assert client.get("/api/v1/statistics").json()["copies"] == 1
    assert add(client, {**payload, "quantity": 2}, key).status_code == 409


@pytest.mark.parametrize(
    "override",
    [
        {"quantity": 0},
        {"quantity": -1},
        {"quantity": True},
        {"name": "  "},
        {"origin": "unknown"},
        {"condition": "unknown"},
        {"completeness": "unknown"},
    ],
)
def test_invalid_item_never_writes(client, override):
    result = add(client, {"name": "Jay", "origin": "lego", "condition": "used", **override})
    assert result.status_code == 422
    assert client.get("/api/v1/statistics").json()["copies"] == 0


def test_same_name_is_not_automatically_merged(client):
    for _ in range(2):
        assert (
            add(client, {"name": "Jay", "origin": "lego", "condition": "used"}).status_code == 201
        )
    assert client.get("/api/v1/statistics").json()["variants"] == 2


def test_missing_identity_rolls_back(client):
    assert (
        add(
            client,
            {
                "figure_id": str(uuid4()),
                "origin": "lego",
                "condition": "used",
            },
        ).status_code
        == 404
    )
    assert client.get("/api/v1/statistics").json()["copies"] == 0


def test_search_pagination_and_literal_wildcards(client):
    for name in ["Jay", "Jay 100%", "Zane"]:
        add(client, {"name": name, "origin": "lego", "condition": "used"})
    result = client.get("/api/v1/collection", params={"q": "jay", "page_size": 1, "page": 2})
    assert result.json()["total"] == 2
    assert result.json()["items"][0]["name"] == "Jay 100%"
    assert client.get("/api/v1/collection", params={"q": "%"}).json()["total"] == 1


def test_restart_snapshot_and_restore(client, data_dir, tmp_path):
    add(client, {"name": "Bez zdjęcia i ceny", "origin": "replica", "condition": "damaged"})
    assert (
        client.put(
            "/api/v1/settings",
            json={"language": "en"},
            headers={
                "X-FigDex-Request": "1",
            },
        ).status_code
        == 200
    )
    with TestClient(
        create_app(Settings(data_dir=data_dir)), base_url="http://localhost"
    ) as restarted:
        assert restarted.get("/api/v1/statistics").json()["copies"] == 1
        assert restarted.get("/api/v1/settings").json()["language"] == "en"
    backup = tmp_path / "snapshot.sqlite"
    snapshot(data_dir / "collection.sqlite", backup)
    restored_dir = tmp_path / "restored"
    restored_dir.mkdir()
    snapshot(backup, restored_dir / "collection.sqlite")
    with TestClient(
        create_app(Settings(data_dir=restored_dir)), base_url="http://localhost"
    ) as restored:
        assert restored.get("/api/v1/collection").json()["items"][0]["name"] == "Bez zdjęcia i ceny"
        assert restored.get("/api/v1/settings").json()["language"] == "en"
    with pytest.raises(FileExistsError):
        snapshot(data_dir / "collection.sqlite", backup)


def test_browser_request_protection(client):
    assert client.put("/api/v1/settings", json={"language": "en"}).status_code == 403
    for headers in [
        {"Origin": "https://evil.example"},
        {"Origin": "null"},
        {"Sec-Fetch-Site": "cross-site"},
    ]:
        assert (
            client.put(
                "/api/v1/settings",
                json={"language": "en"},
                headers={
                    "X-FigDex-Request": "1",
                    **headers,
                },
            ).status_code
            == 403
        )
    assert client.get("/api/v1/health", headers={"Host": "evil.example"}).status_code == 400
    assert (
        client.options(
            "/api/v1/collection",
            headers={
                "Origin": "https://evil.example",
                "Access-Control-Request-Method": "POST",
            },
        ).headers.get("access-control-allow-origin")
        is None
    )


def test_offline_endpoints_never_call_providers(client, monkeypatch):
    import httpx

    def forbid_network(*args, **kwargs):
        raise AssertionError("Unexpected provider request")

    monkeypatch.setattr(httpx.AsyncClient, "get", forbid_network)
    for path in ["health", "statistics", "collection", "settings", "integrations"]:
        assert client.get(f"/api/v1/{path}").status_code == 200
    assert client.get("/api/v1/catalog/search", params={"q": "Jay", "page": 1}).status_code == 503
