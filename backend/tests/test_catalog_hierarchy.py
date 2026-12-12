"""Catalog folders, owned progress and durable user corrections."""

import csv
import io
import json
from uuid import uuid4

import httpx
from PIL import Image

from app.artwork_registry import artwork_for, load_artwork_registry
from app.backup import bundle, restore_bundle
from app.catalog_hierarchy import load_tree
from app.catalog_index import build_index


def write_csv(directory, name, headers, rows):
    with (directory / f"{name}.csv").open("w", encoding="utf-8", newline="") as output:
        writer = csv.writer(output)
        writer.writerow(headers)
        writer.writerows(rows)


def catalog(data_dir):
    source = data_dir / "source"
    source.mkdir()
    write_csv(source, "themes", ["id", "name", "parent_id"], [
        [1, "Ninjago", ""], [2, "Masters", 1], [3, "Possession", 2],
        [4, "Star Wars", ""],
    ])
    write_csv(source, "sets", ["set_num", "name", "year", "theme_id"], [
        ["100-1", "Pilots", 2011, 1], ["101-1", "Snakes", 2012, 2],
        ["102-1", "Ghosts", 2015, 3], ["200-1", "Galaxy", 2016, 4],
    ])
    write_csv(source, "minifigs", ["fig_num", "name", "num_parts", "img_url"], [
        ["fig-1", "Jay", 4, "https://cdn.rebrickable.com/media/sets/fig-1.jpg"],
        ["fig-2", "Lloyd", 4, "https://cdn.rebrickable.com/media/sets/fig-2.jpg"],
        ["fig-3", "Clone", 4, "https://cdn.rebrickable.com/media/sets/fig-3.jpg"],
    ])
    write_csv(source, "inventories", ["id", "version", "set_num"], [
        [1, 1, "100-1"], [2, 1, "101-1"], [3, 1, "102-1"], [4, 1, "200-1"],
    ])
    write_csv(source, "inventory_minifigs", ["inventory_id", "fig_num", "quantity"], [
        [1, "fig-1", 1], [2, "fig-1", 1], [3, "fig-2", 1], [4, "fig-3", 1],
    ])
    build_index(source, data_dir)


def test_real_tree_depth_dedup_years_and_breadcrumbs(client, data_dir):
    catalog(data_dir)
    root = client.get("/api/v1/catalog/tree").json()
    assert [item["name"] for item in root["children"]] == ["Ninjago", "Star Wars"]
    branch = client.get("/api/v1/catalog/tree?folder_id=1").json()
    assert branch["folder"]["total"] == 2
    assert {item["name"] for item in branch["children"]} == {"Masters", "Pozostałe linie"}
    assert [item["year"] for item in branch["years"]] == [2011, 2015]
    assert sum(item["total"] for item in branch["years"]) == branch["total"]
    assert len(client.get("/api/v1/catalog/browse?folder_id=1").json()["items"]) == 2
    deep = client.get("/api/v1/catalog/tree?folder_id=3").json()
    assert [item["name"] for item in deep["breadcrumbs"]] == [
        "Ninjago", "Masters", "Possession",
    ]
    assert deep["folder"]["total"] == 1
    assert load_tree(data_dir).themes[1]["auto_cover_ids"]


def test_figure_details_use_catalog_set_links_without_changing_collection(client, data_dir):
    catalog(data_dir)
    before = client.get("/api/v1/statistics").json()
    result = client.get("/api/v1/catalog/figures/fig-1/details")
    assert result.status_code == 200
    assert result.json() == {
        "external_id": "fig-1", "name": "Jay", "num_parts": 4, "first_year": 2011,
        "sets": [
            {"set_num": "100-1", "name": "Pilots", "year": 2011, "quantity": 1},
            {"set_num": "101-1", "name": "Snakes", "year": 2012, "quantity": 1},
        ],
    }
    assert client.get("/api/v1/catalog/figures/fig-999/details").status_code == 404
    assert client.get("/api/v1/statistics").json() == before


def test_year_is_scoped_to_theme_and_first_appearance(client, data_dir):
    catalog(data_dir)
    source = data_dir / "source"
    with (source / "sets.csv").open("a", encoding="utf-8") as output:
        output.write("201-1,Jay in space,2024,4\n")
    with (source / "inventories.csv").open("a", encoding="utf-8") as output:
        output.write("5,1,201-1\n")
    with (source / "inventory_minifigs.csv").open("a", encoding="utf-8") as output:
        output.write("5,fig-1,1\n")
    build_index(source, data_dir)
    ninja = client.get("/api/v1/catalog/tree?folder_id=1").json()
    space = client.get("/api/v1/catalog/tree?folder_id=4").json()
    assert sum(item["total"] for item in ninja["years"]) == ninja["total"]
    assert sum(item["total"] for item in space["years"]) == space["total"]
    assert {item["year"] for item in space["years"]} == {2016, 2024}
    assert client.get("/api/v1/catalog/browse?folder_id=1&year=2024").json()["total"] == 0
    assert client.get("/api/v1/catalog/browse?folder_id=4&year=2024").json()["total"] == 1


def test_additional_categories_are_one_navigation_root_without_completion_goal(client, data_dir):
    catalog(data_dir)
    source = data_dir / "source"
    with (source / "themes.csv").open("a", encoding="utf-8") as output:
        output.write("5,Books,\n")
    with (source / "sets.csv").open("a", encoding="utf-8") as output:
        output.write("201-1,Book,2024,5\n")
    with (source / "inventories.csv").open("a", encoding="utf-8") as output:
        output.write("5,1,201-1\n")
    with (source / "inventory_minifigs.csv").open("a", encoding="utf-8") as output:
        output.write("5,fig-1,1\n")
    build_index(source, data_dir)
    root = client.get("/api/v1/catalog/tree?all_themes=true").json()
    extra = next(item for item in root["children"] if item["name"] == "Kategorie dodatkowe")
    assert extra["completion_goal"] is False
    child = client.get(f"/api/v1/catalog/tree?folder_id={extra['id']}").json()
    assert [item["name"] for item in child["children"]] == ["Books"]
    assert child["total"] == 1
    assert client.get("/api/v1/catalog/browse?folder_id=1").json()["total"] == 2


def test_empty_themes_are_filtered_by_branch_and_appear_after_import(client, data_dir):
    catalog(data_dir)
    source = data_dir / "source"
    with (source / "themes.csv").open("a", encoding="utf-8") as output:
        output.write("5,Empty,\n6,Parent,\n7,Child,6\n")
    with (source / "sets.csv").open("a", encoding="utf-8") as output:
        output.write("201-1,Child set,2024,7\n")
    with (source / "inventories.csv").open("a", encoding="utf-8") as output:
        output.write("5,1,201-1\n")
    with (source / "inventory_minifigs.csv").open("a", encoding="utf-8") as output:
        output.write("5,fig-3,1\n")
    build_index(source, data_dir)
    root = client.get("/api/v1/catalog/tree?all_themes=true").json()
    assert {item["name"] for item in root["children"]} == {
        "Ninjago", "Star Wars", "Parent",
    }
    assert client.get("/api/v1/catalog/tree?folder_id=6").json()["children"][0][
        "name"] == "Child"
    with (source / "sets.csv").open("a", encoding="utf-8") as output:
        output.write("202-1,New set,2025,5\n")
    with (source / "inventories.csv").open("a", encoding="utf-8") as output:
        output.write("6,1,202-1\n")
    with (source / "inventory_minifigs.csv").open("a", encoding="utf-8") as output:
        output.write("6,fig-1,1\n")
    build_index(source, data_dir)
    root = client.get("/api/v1/catalog/tree?all_themes=true").json()
    assert any(item["name"] == "Empty" and item["total"] == 1
               for item in root["children"])


def test_artwork_defers_composition_until_fallback(client, data_dir, monkeypatch):
    catalog(data_dir)
    monkeypatch.setattr("app.catalog_hierarchy.artwork_for", lambda folder_id: (
        {"image_url": "https://assets.lego.com/test.svg", "kind": "logo"}
        if folder_id == 1 else None
    ))
    folder = client.get("/api/v1/catalog/tree?folder_id=1").json()["folder"]
    assert folder["artwork"] and folder["cover_ids"] == []
    fallback = client.get("/api/v1/catalog/folders/1/cover/fallback").json()
    assert fallback["cover_ids"]


def test_user_reparent_move_figure_and_cycle_guard(client, data_dir):
    catalog(data_dir)
    headers = {"X-FigDex-Request": "1"}
    moved = client.patch("/api/v1/catalog/folders/2", headers=headers,
                         json={"name": "Masters of Spinjitzu", "parent_id": 4})
    assert moved.status_code == 200
    assert client.get("/api/v1/catalog/tree?folder_id=1").json()["folder"]["total"] == 1
    assert client.get("/api/v1/catalog/tree?folder_id=4").json()["folder"]["total"] == 3
    assert client.patch("/api/v1/catalog/folders/4", headers=headers,
                        json={"parent_id": 3}).status_code == 422
    changed = client.patch("/api/v1/catalog/figures/fig-2/classification",
                           headers=headers, json={"theme_id": 1, "character": "Lloyd"})
    assert changed.status_code == 200
    assert client.get("/api/v1/catalog/tree?folder_id=1").json()["folder"]["total"] == 2
    characters = client.get("/api/v1/catalog/tree?folder_id=1").json()["characters"]
    assert characters[0]["name"] == "Reszta"
    assert client.get("/api/v1/catalog/figures/fig-2/classification").json()[
        "character"
    ] == "Lloyd"
    assert client.delete("/api/v1/catalog/folders/2/overrides", headers=headers).status_code == 200
    restored_path = client.get("/api/v1/catalog/tree?folder_id=3").json()["breadcrumbs"]
    assert restored_path[1]["name"] == "Masters"


def test_user_folder_can_classify_without_fake_source_season(client, data_dir):
    catalog(data_dir)
    headers = {"X-FigDex-Request": "1"}
    created = client.post("/api/v1/catalog/folders", headers=headers,
                          json={"name": "My verified series", "parent_id": 1})
    assert created.status_code == 201
    folder_id = created.json()["folder"]["id"]
    assert folder_id < 0
    assert client.patch("/api/v1/catalog/figures/fig-2/classification",
                        headers=headers, json={"theme_id": folder_id}).status_code == 200
    branch = client.get(f"/api/v1/catalog/tree?folder_id={folder_id}").json()
    assert branch["folder"]["total"] == 1
    assert [item["name"] for item in branch["breadcrumbs"]] == [
        "Ninjago", "My verified series",
    ]
    assert client.delete(f"/api/v1/catalog/folders/{folder_id}", headers=headers).status_code == 409
    assert client.patch(f"/api/v1/catalog/folders/{folder_id}", headers=headers,
                        json={"hidden": True}).status_code == 200
    assert client.get("/api/v1/catalog/tree?folder_id=1").json()["hidden_child_count"] == 1
    visible = client.get("/api/v1/catalog/tree?folder_id=1").json()["children"]
    assert all(item["id"] != folder_id for item in visible)
    revealed = client.get("/api/v1/catalog/tree?folder_id=1&show_hidden=true").json()["children"]
    assert any(item["id"] == folder_id and item["hidden"] for item in revealed)
    assert client.patch(f"/api/v1/catalog/folders/{folder_id}", headers=headers,
                        json={"hidden": False}).status_code == 200


def test_custom_cover_and_overrides_survive_bundle(client, data_dir, tmp_path):
    catalog(data_dir)
    image = Image.new("RGB", (640, 360), "#7744aa")
    output = io.BytesIO()
    image.save(output, format="PNG")
    response = client.put("/api/v1/catalog/folders/1/cover",
                          headers={"X-FigDex-Request": "1", "Content-Type": "image/png"},
                          content=output.getvalue())
    assert response.status_code == 200
    assert client.get("/api/v1/catalog/folders/1/cover").headers["content-type"] == "image/webp"
    archive = tmp_path / "catalog.figback"
    bundle(data_dir, archive)
    restored = tmp_path / "restored"
    restore_bundle(archive, restored)
    assert json.loads((restored / "catalog-overrides.json").read_text())[
        "folders"]["1"]["cover_hash"]


def test_reviewed_artwork_registry_has_stable_ids_and_direct_urls():
    entries = load_artwork_registry()
    assert len(entries) >= 29
    assert artwork_for(435)["kind"] == "logo"
    assert artwork_for(435)["image_url"].startswith("https://assets.lego.com/logos/")
    assert artwork_for(435)["cache_allowed"] is True
    assert artwork_for(435)["cache_scope"] == "memory_only"
    assert artwork_for(672)["title"] == "Creator 3-in-1"
    assert artwork_for(324)["use_basis"] == "LEGO Fair Play reference"
    assert artwork_for(900000006)["source_url"].endswith("/ninjago/universe")
    assert artwork_for(611)["kind"] == "poster"
    assert artwork_for(-1) is None


def test_cover_mode_keeps_custom_image_and_survives_folder_reset(
        client, data_dir, monkeypatch):
    catalog(data_dir)
    monkeypatch.setattr("app.catalog_hierarchy.artwork_for", lambda folder_id: (
        {"image_url": "https://assets.lego.com/test.svg", "kind": "logo"}
        if folder_id == 1 else None
    ))
    headers = {"X-FigDex-Request": "1"}
    initial = client.get("/api/v1/catalog/tree?folder_id=1").json()["folder"]
    assert initial["artwork"]["kind"] == "logo"
    assert initial["cover_mode"] == "default"
    assert client.put("/api/v1/catalog/folders/1/cover/mode", headers=headers,
                      json={"mode": "custom"}).status_code == 422

    output = io.BytesIO()
    Image.new("RGB", (640, 360), "#7744aa").save(output, format="PNG")
    assert client.put("/api/v1/catalog/folders/1/cover", headers={
        **headers, "Content-Type": "image/png",
    }, content=output.getvalue()).status_code == 200
    custom = client.get("/api/v1/catalog/tree?folder_id=1").json()["folder"]
    assert custom["cover_mode"] == "custom" and custom["cover_url"]
    for mode in ("auto", "default", "custom"):
        response = client.put("/api/v1/catalog/folders/1/cover/mode", headers=headers,
                              json={"mode": mode})
        assert response.status_code == 200
        folder = client.get("/api/v1/catalog/tree?folder_id=1").json()["folder"]
        assert folder["cover_mode"] == mode
        assert folder["cover_url"] == custom["cover_url"]
        assert folder["artwork"] == initial["artwork"]
    assert client.patch("/api/v1/catalog/folders/1", headers=headers,
                        json={"name": "Renamed", "parent_id": 4}).status_code == 200
    assert client.delete("/api/v1/catalog/folders/1/overrides",
                         headers=headers).status_code == 200
    reset = client.get("/api/v1/catalog/tree?folder_id=1").json()["folder"]
    assert reset["name"] == "Ninjago"
    assert reset["cover_mode"] == "custom" and reset["cover_url"]


def test_artwork_proxy_accepts_reviewed_svg_and_rejects_bad_image(client, monkeypatch):
    original_client = httpx.AsyncClient
    entries = {
        435: {"image_url": "https://assets.lego.com/ninjago.svg"},
        749: {"image_url": "https://assets.lego.com/dreamzzz.png"},
    }
    monkeypatch.setattr("app.main.artwork_for", lambda folder_id: entries.get(folder_id))
    def handle(request):
        if request.url.path.endswith(".svg"):
            return httpx.Response(
                200, headers={"content-type": "image/svg+xml"},
                content=b'<svg xmlns="http://www.w3.org/2000/svg" fill="currentColor"/>',
            )
        return httpx.Response(200, headers={"content-type": "image/png"},
                              content=b"not an image")
    monkeypatch.setattr(httpx, "AsyncClient", lambda **_kwargs: original_client(
        transport=httpx.MockTransport(handle)
    ))
    valid = client.get("/api/v1/catalog/artwork/435")
    assert valid.status_code == 200
    assert valid.headers["content-type"] == "image/svg+xml"
    assert b'fill="#fff"' in valid.content
    assert client.get("/api/v1/catalog/artwork/749").status_code == 502
    assert client.get("/api/v1/catalog/artwork/999999").status_code == 404


def test_browse_prioritizes_owned_but_filter_keeps_folder_total(client, data_dir):
    catalog(data_dir)
    headers = {"X-FigDex-Request": "1", "Idempotency-Key": str(uuid4())}
    added = client.post("/api/v1/catalog/figures/fig-2/collection",
                        headers=headers,
                        json={"origin": "replica", "condition": "used", "quantity": 2})
    assert added.status_code == 201
    branch = client.get("/api/v1/catalog/tree?folder_id=1").json()["folder"]
    assert branch["total"] == 2 and branch["owned_replica"] == 1
    root = client.get("/api/v1/catalog/browse").json()
    assert root["items"][0]["external_id"] == "fig-2"
    normal = client.get("/api/v1/catalog/browse?owned_first=false").json()
    assert normal["items"][0]["external_id"] == "fig-3"
    missing = client.get("/api/v1/catalog/browse?folder_id=1&filter_by=missing").json()
    assert missing["total"] == 1
    assert client.get("/api/v1/catalog/tree?folder_id=1").json()["folder"] == branch
    status = client.get("/api/v1/catalog/status?ids=fig-2").json()["fig-2"]
    assert status["quantity"] == 2
    assert status["replica"] == 2
    assert status["lego"] == 0
    assert status["damaged"] == 0
