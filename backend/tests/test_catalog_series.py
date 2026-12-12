import io

import httpx
from PIL import Image

from app.catalog_hierarchy import load_tree
from app.catalog_index import build_index
from app.catalog_overrides import update_overrides
from tests.test_catalog_hierarchy import catalog


def test_missing_cover_photo_does_not_remove_figure_or_block_replacement_url(data_dir, monkeypatch):
    catalog(data_dir)
    tree = load_tree(data_dir)
    old_url = tree.figures["fig-1"]["image_url"]
    monkeypatch.setattr("app.catalog_hierarchy.UNAVAILABLE_COVER_IMAGES", {old_url})
    assert tree.cover_ids({"fig-1"}, ["fig-1"]) == []
    assert "fig-1" in tree.figures_in(1)
    tree.figures["fig-1"]["image_url"] = "https://cdn.rebrickable.com/media/new.jpg"
    assert tree.cover_ids({"fig-1"}, ["fig-1"]) == ["fig-1"]


def test_series_use_published_set_identity_not_release_year_and_preserve_manual_moves(data_dir):
    catalog(data_dir)
    source = data_dir / "source"
    with (source / "sets.csv").open("a", encoding="utf-8") as file:
        file.write("71768-1,Reviewed Crystalized product,2022,1\n")
        file.write("999-1,Unclassified same year product,2022,1\n")
        file.write("71827-1,Reviewed Dragons Rising product,2025,1\n")
    with (source / "inventories.csv").open("a", encoding="utf-8") as file:
        file.write("10,1,71768-1\n11,1,999-1\n12,1,71827-1\n")
    with (source / "minifigs.csv").open("a", encoding="utf-8") as file:
        file.write("fig-4,Unlabelled figure,4,\nfig-5,Another unlabelled figure,4,\n")
    with (source / "inventory_minifigs.csv").open("a", encoding="utf-8") as file:
        file.write("10,fig-4,1\n11,fig-5,1\n12,fig-1,1\n")
    build_index(source, data_dir)
    tree = load_tree(data_dir)
    assert tree.figures_in(900000018) == {"fig-4"}
    assert "fig-5" in tree.figures_in(900000099)
    assert tree.figures_in(900000033) == {"fig-1"}
    assert tree.figures_in(900000021) == {"fig-1"}
    assert tree.first_year(900000033, "fig-1") == 2025
    assert tree.first_year(900000021, "fig-1") == 2025
    assert tree.first_year(1, "fig-1") == 2011
    assert tree.grouping(900000018) == "figures"
    update_overrides(data_dir, lambda data: data["figures"].update({
        "fig-4": {"theme_id": 4, "character": "My identity"},
    }))
    moved = load_tree(data_dir)
    assert not moved.figures_in(900000018)
    assert "fig-4" in moved.figures_in(4)
    assert moved.character_for(4, "fig-4") == "My identity"


def test_artwork_proxy_validates_declared_jpeg_and_separates_logo_cache(client, monkeypatch):
    output = io.BytesIO()
    Image.new("RGB", (320, 180)).save(output, "JPEG")
    jpeg = output.getvalue()
    entries = {"image_url": "https://example.test/negotiated.png", "media_type": "image/jpeg",
               "fallback_logo": {"image_url": "https://example.test/logo.svg"}}
    monkeypatch.setattr("app.main.artwork_for", lambda _key: entries)
    original_client = httpx.AsyncClient
    calls = []

    def handle(request):
        calls.append(request.url.path)
        if request.url.path.endswith(".svg"):
            return httpx.Response(200, headers={"content-type": "image/svg+xml"},
                                  content=b'<svg xmlns="http://www.w3.org/2000/svg"/>')
        return httpx.Response(200, headers={"content-type": "image/jpeg"}, content=jpeg)

    monkeypatch.setattr(httpx, "AsyncClient", lambda **_kwargs: original_client(
        transport=httpx.MockTransport(handle)))
    assert client.get("/api/v1/catalog/artwork/1").content == jpeg
    assert client.get("/api/v1/catalog/artwork/1?variant=logo").headers[
        "content-type"] == "image/svg+xml"
    assert client.get("/api/v1/catalog/artwork/1").content == jpeg
    assert calls == ["/negotiated.png", "/logo.svg"]
