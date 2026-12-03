from io import BytesIO

from PIL import Image

from app.backup import bundle, restore_bundle
from app.config import Settings
from app.main import create_app
from tests.test_collection import add


def sample_png() -> bytes:
    output = BytesIO()
    Image.new("RGB", (900, 600), "#70529a").save(output, format="PNG")
    return output.getvalue()


def upload(client, figure_id: str, origin: str, data: bytes, content_type="image/png"):
    return client.put(
        f"/api/v1/collection/{figure_id}/{origin}/photo",
        content=data,
        headers={"X-FigDex-Request": "1", "Content-Type": content_type},
    )


def test_user_photo_is_resized_deduplicated_and_bound_to_origin(client, data_dir):
    figure = add(client, {"name": "Jay", "origin": "lego", "condition": "used"}).json()["figure_id"]
    add(client, {"figure_id": figure, "origin": "replica", "condition": "used"})
    data = sample_png()
    first = upload(client, figure, "lego", data)
    assert first.status_code == 200
    result = first.json()
    assert (result["width"], result["height"]) == (900, 600)
    assert upload(client, figure, "lego", data).json()["media_id"] == result["media_id"]
    assert upload(client, figure, "replica", data).json()["media_id"] == result["media_id"]
    cards = client.get("/api/v1/collection").json()["items"]
    assert len(cards) == 2
    assert {card["image_url"] for card in cards} == {result["image_url"]}
    for size in (256, 512):
        response = client.get(result["image_url"].replace("/256", f"/{size}"))
        assert response.status_code == 200
        assert response.headers["content-type"] == "image/webp"
        with Image.open(BytesIO(response.content)) as image:
            assert image.size == (size, round(size * 2 / 3))
    assert len(list((data_dir / "user-media").rglob("*.png"))) == 1


def test_upload_rejects_bad_image_and_does_not_change_collection(client):
    figure = add(client, {"name": "Kai", "origin": "lego", "condition": "used"}).json()["figure_id"]
    assert upload(client, figure, "lego", b"not an image").status_code == 422
    assert upload(client, figure, "lego", b"<svg />", "image/svg+xml").status_code == 415
    assert upload(client, figure, "lego", b"x" * (10 * 1024 * 1024 + 1)).status_code == 413
    assert upload(client, figure, "replica", sample_png()).status_code == 404
    assert client.get("/api/v1/collection").json()["items"][0]["image_url"] is None


def test_bundle_restores_database_and_own_photo_without_secret(client, data_dir, tmp_path):
    figure = add(
        client, {"name": "Zane", "origin": "lego", "condition": "used"}
    ).json()["figure_id"]
    photo = upload(client, figure, "lego", sample_png()).json()
    (data_dir / "secret.env").write_text("do not archive", encoding="utf8")
    archive = tmp_path / "complete.figback"
    bundle(data_dir, archive)
    import zipfile

    with zipfile.ZipFile(archive) as content:
        assert "secret.env" not in content.namelist()
        assert "collection.sqlite" in content.namelist()
        assert any(name.startswith("user-media/") for name in content.namelist())
    restored = tmp_path / "restored"
    restore_bundle(archive, restored)
    from fastapi.testclient import TestClient

    with TestClient(create_app(Settings(data_dir=restored)), base_url="http://localhost") as app:
        cards = app.get("/api/v1/collection").json()["items"]
        assert cards[0]["name"] == "Zane"
        assert cards[0]["image_url"] == photo["image_url"]
        assert app.get(photo["image_url"]).status_code == 200
