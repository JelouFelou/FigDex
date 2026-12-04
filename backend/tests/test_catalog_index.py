"""The local CSV index can be rebuilt without changing user data."""

import csv
import gzip
import json
import sqlite3
from uuid import uuid4

import httpx
import pytest

from app.catalog_index import CatalogImportError, build_index, figures, open_index, search, themes
from app.catalog_sync import due, status, sync


def write_csv(directory, name, headers, rows):
    with (directory / f"{name}.csv").open("w", encoding="utf-8", newline="") as output:
        writer = csv.writer(output)
        writer.writerow(headers)
        writer.writerows(rows)


def sample_exports(directory):
    directory.mkdir()
    write_csv(directory, "themes", ["id", "name", "parent_id"], [
        [1, "Ninjago", ""], [2, "Possession", 1], [3, "Star Wars", ""],
    ])
    write_csv(directory, "sets", ["set_num", "name", "year", "theme_id", "img_url"], [
        ["70614-1", "Lightning Jet", 2017, 1, ""],
        ["70734-1", "Master Wu Dragon", 2015, 2, ""],
        ["75001-1", "Republic Troopers", 2013, 3, ""],
    ])
    write_csv(directory, "minifigs", ["fig_num", "name", "num_parts", "img_url"], [
        ["fig-1", "Jay ZX", 5, "https://cdn.rebrickable.com/media/one.jpg"],
        ["fig-2", "Jay Possession", 6, ""],
        ["fig-3", "Clone Trooper", 4, ""],
    ])
    write_csv(directory, "inventories", ["id", "version", "set_num"], [
        [10, 1, "70614-1"], [11, 2, "70614-1"],
        [20, 1, "70734-1"], [30, 1, "75001-1"],
    ])
    write_csv(directory, "inventory_minifigs", ["inventory_id", "fig_num", "quantity"], [
        [10, "fig-3", 1], [11, "fig-1", 1], [20, "fig-2", 2],
        [30, "fig-3", 1],
    ])


def test_index_import_search_themes_and_latest_inventory(tmp_path):
    source = tmp_path / "source"
    sample_exports(source)
    data = tmp_path / "data"
    counts = build_index(source, data)
    assert counts["figures"] == 3 and counts["figure_sets"] == 3
    with open_index(data) as db:
        assert db is not None
        assert {row["fig_num"] for row in search(db, "Jay")["items"]} == {
            "fig-1", "fig-2",
        }
        assert [row["fig_num"] for row in search(db, "70614")["items"]] == ["fig-1"]
        assert [row["fig_num"] for row in search(db, "Jay 2015")["items"]] == ["fig-2"]
        assert [row["fig_num"] for row in search(db, "Ninjago Possession")["items"]] == [
            "fig-2"
        ]
        assert [row["fig_num"] for row in search(db, "Jay", theme_id=3)["items"]] == []
        assert {row["name"]: row["total"] for row in themes(db)} == {
            "Ninjago": 2, "Possession": 1, "Star Wars": 1,
        }
        assert figures(db, theme_id=1)["total"] == 2
        quantity = db.execute(
            "SELECT quantity FROM figure_sets WHERE fig_num='fig-2'"
        ).fetchone()[0]
        assert quantity == 2


def test_bad_rebuild_preserves_last_good_index(tmp_path):
    source = tmp_path / "source"
    sample_exports(source)
    data = tmp_path / "data"
    build_index(source, data)
    write_csv(source, "themes", ["wrong"], [["broken"]])
    with pytest.raises(CatalogImportError, match="Unexpected columns"):
        build_index(source, data)
    with open_index(data) as db:
        assert db is not None and figures(db)["total"] == 3
    with sqlite3.connect(data / "catalog.sqlite") as db:
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


def test_index_api_is_explicitly_unavailable_until_loaded(client, data_dir):
    initial = client.get("/api/v1/catalog/index/status").json()
    assert initial["ready"] is False and initial["figures"] == 0
    assert client.get("/api/v1/catalog/index/figures").status_code == 503
    source = data_dir / "source"
    sample_exports(source)
    build_index(source, data_dir)
    status = client.get("/api/v1/catalog/index/status").json()
    assert status["ready"] is True and status["figures"] == 3 and status["themes"] == 3
    result = client.get("/api/v1/catalog/index/search?q=Jay%202015").json()
    assert [item["external_id"] for item in result["items"]] == ["fig-2"]
    assert client.get("/api/v1/statistics").json()["copies"] == 0


def test_catalog_sync_downloads_once_and_reuses_unchanged_index(tmp_path):
    source = tmp_path / "source"
    sample_exports(source)
    data = tmp_path / "data"
    calls = []

    def respond(request):
        calls.append((request.method, request.url.path))
        name = request.url.path.rsplit("/", 1)[-1].removesuffix(".csv.gz")
        headers = {"etag": f'"{name}-1"', "last-modified": "Thu, 03 Dec 2026 10:00:00 GMT"}
        if request.method == "HEAD":
            return httpx.Response(200, headers=headers)
        return httpx.Response(200, headers=headers, content=gzip.compress(
            (source / f"{name}.csv").read_bytes()
        ))

    with httpx.Client(transport=httpx.MockTransport(respond)) as http:
        first = sync(data, client=http)
        assert first["changed"] is True and first["counts"]["figures"] == 3
        assert status(data)["last_synced"]
        assert due(data) is False
        calls.clear()
        second = sync(data, force=True, client=http)
        assert second["changed"] is True
        calls.clear()
        third = sync(data, client=http)
        assert third["changed"] is False
        assert calls == []
        state_path = data / "catalog_sync.json"
        state = json.loads(state_path.read_text(encoding="utf-8"))
        state["next_check"] = "2000-01-01T00:00:00+00:00"
        state_path.write_text(json.dumps(state), encoding="utf-8")
        checked = sync(data, client=http)
        assert checked["changed"] is False
        assert len(calls) == 5 and all(method == "HEAD" for method, _ in calls)


def test_catalog_add_uses_local_index_without_api_key(client, data_dir):
    source = data_dir / "source"
    sample_exports(source)
    build_index(source, data_dir)
    created = client.post(
        "/api/v1/catalog/figures/fig-1/collection",
        json={"origin": "lego", "condition": "used", "quantity": 1},
        headers={"X-FigDex-Request": "1", "Idempotency-Key": str(uuid4())},
    )
    assert created.status_code == 201
    assert client.get("/api/v1/statistics").json()["copies"] == 1
    theme_items = client.get("/api/v1/catalog/index/themes").json()["items"]
    assert next(item for item in theme_items if item["name"] == "Ninjago")["owned_original"] == 1


def test_failed_catalog_refresh_keeps_previous_index(tmp_path):
    source = tmp_path / "source"
    sample_exports(source)
    data = tmp_path / "data"

    def good(request):
        name = request.url.path.rsplit("/", 1)[-1].removesuffix(".csv.gz")
        headers = {"etag": '"first"'}
        if request.method == "HEAD":
            return httpx.Response(200, headers=headers)
        return httpx.Response(200, headers=headers, content=gzip.compress(
            (source / f"{name}.csv").read_bytes()
        ))

    with httpx.Client(transport=httpx.MockTransport(good)) as http:
        assert sync(data, client=http)["ready"] is True

    def bad(request):
        if request.method == "HEAD":
            return httpx.Response(200, headers={"etag": '"second"'})
        return httpx.Response(503)

    with httpx.Client(transport=httpx.MockTransport(bad)) as http:
        failed = sync(data, force=True, client=http)
    assert failed["ready"] is True and failed["error"]
    with open_index(data) as db:
        assert db is not None and figures(db)["total"] == 3


def test_bookmark_is_simple_and_lego_add_clears_it(client, data_dir):
    source = data_dir / "source"
    sample_exports(source)
    build_index(source, data_dir)
    headers = {"X-FigDex-Request": "1"}
    path = "/api/v1/catalog/bookmarks/fig-1"
    assert client.put(path, headers=headers).json() == {"wishlisted": True}
    assert client.put(path, headers=headers).json() == {"wishlisted": True}
    assert client.get("/api/v1/catalog/index/bookmarks").json()["total"] == 1
    assert client.get("/api/v1/catalog/index/bookmarks?q=Ninjago").json()["total"] == 1
    replica = client.post(
        "/api/v1/catalog/figures/fig-1/collection",
        json={"origin": "replica", "condition": "used", "quantity": 1},
        headers={**headers, "Idempotency-Key": str(uuid4())},
    )
    assert replica.status_code == 201
    assert client.get("/api/v1/catalog/index/bookmarks").json()["total"] == 1
    original = client.post(
        "/api/v1/catalog/figures/fig-1/collection",
        json={"origin": "lego", "condition": "used", "quantity": 1},
        headers={**headers, "Idempotency-Key": str(uuid4())},
    )
    assert original.status_code == 201
    assert client.get("/api/v1/catalog/index/bookmarks").json()["total"] == 0
