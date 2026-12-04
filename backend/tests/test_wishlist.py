from uuid import uuid4

from sqlalchemy.orm import Session

from app.config import Settings
from app.database import make_engine
from app.models import FigureSource
from tests.test_collection import add


def post(client, path, body, key=None):
    return client.post(
        path,
        json=body,
        headers={
            "X-FigDex-Request": "1",
            "Idempotency-Key": key or str(uuid4()),
        },
    )


def test_wishlist_gallery_uses_catalog_image_without_adding_a_copy(client, data_dir):
    figure_id = add(client, {
        "name": "Gallery figure", "origin": "lego", "condition": "used"
    }).json()["figure_id"]
    engine = make_engine(Settings(data_dir=data_dir).database_url)
    with Session(engine) as session, session.begin():
        session.add(FigureSource(
            figure_id=figure_id, provider="rebrickable",
            external_id="fig-919191", image_url="https://example.test/figure.png",
        ))
    before = client.get("/api/v1/statistics").json()["copies"]
    assert post(client, "/api/v1/wishlist", {
        "figure_id": figure_id, "quantity_remaining": 1,
    }).status_code == 201
    entries = client.get("/api/v1/wishlist").json()
    assert entries[0]["image_url"] == "https://example.test/figure.png"
    assert client.get("/api/v1/statistics").json()["copies"] == before
    engine.dispose()


def test_partial_full_transfer_and_retry(client):
    figure = add(client, {"name": "Jay", "origin": "lego", "condition": "used"}).json()["figure_id"]
    created = post(
        client,
        "/api/v1/wishlist",
        {
            "figure_id": figure,
            "desired_origin": "lego",
            "quantity_remaining": 3,
        },
    )
    assert created.status_code == 201
    entry = created.json()
    assert client.get("/api/v1/statistics").json()["copies"] == 1
    key = str(uuid4())
    path = f"/api/v1/wishlist/{entry['id']}/transfer"
    body = {"version": 1, "quantity": 1, "origin": "lego", "condition": "used"}
    first = post(client, path, body, key)
    assert first.status_code == 200
    assert post(client, path, body, key).json() == first.json()
    assert client.get("/api/v1/statistics").json()["copies"] == 2
    assert client.get("/api/v1/wishlist").json()[0]["quantity_remaining"] == 2
    assert post(client, path, body).status_code == 409
    done = post(client, path, {**body, "version": 2, "quantity": 2})
    assert done.json()["quantity_remaining"] == 0
    assert client.get("/api/v1/wishlist").json() == []
    assert client.get("/api/v1/statistics").json()["copies"] == 4


def test_origin_confirmation_and_rollback(client):
    created = post(
        client,
        "/api/v1/wishlist",
        {
            "name": "Wilkołak",
            "desired_origin": "third_party",
            "quantity_remaining": 2,
        },
    )
    entry = created.json()
    path = f"/api/v1/wishlist/{entry['id']}/transfer"
    body = {"version": 1, "quantity": 1, "origin": "lego", "condition": "new"}
    assert post(client, path, body).json()["code"] == "origin_confirmation_required"
    assert client.get("/api/v1/statistics").json()["copies"] == 0
    assert (
        post(client, path, {**body, "quantity": 3, "confirm_origin_change": True}).status_code
        == 422
    )
    assert client.get("/api/v1/wishlist").json()[0]["quantity_remaining"] == 2
    assert post(client, path, {**body, "confirm_origin_change": True}).status_code == 200
    assert client.get("/api/v1/statistics").json()["copies"] == 1


def test_create_retry_does_not_duplicate_wishlist(client):
    key = str(uuid4())
    payload = {"name": "Zane", "quantity_remaining": 2}
    first = post(client, "/api/v1/wishlist", payload, key)
    assert post(client, "/api/v1/wishlist", payload, key).json() == first.json()
    assert len(client.get("/api/v1/wishlist").json()) == 1
    assert client.get("/api/v1/statistics").json()["variants"] == 0
    entry = first.json()
    path = f"/api/v1/wishlist/{entry['id']}"
    assert client.delete(path + "?version=2", headers={"X-FigDex-Request": "1"}).status_code == 409
    assert client.delete(path + "?version=1", headers={"X-FigDex-Request": "1"}).status_code == 200
    assert client.get("/api/v1/wishlist").json() == []


def test_priority_target_and_purchase_price_are_distinct(client):
    created = post(
        client,
        "/api/v1/wishlist",
        {
            "name": "Kai",
            "quantity_remaining": 2,
            "priority": 1,
            "target_price_minor": 1500,
        },
    )
    assert created.status_code == 201
    entry = created.json()
    assert entry["priority"] == 1
    assert entry["target_price_minor"] == 1500
    transfer = post(
        client,
        f"/api/v1/wishlist/{entry['id']}/transfer",
        {
            "version": 1,
            "quantity": 1,
            "origin": "lego",
            "condition": "used",
            "purchase_price_minor": 1200,
        },
    )
    assert transfer.status_code == 200
    remaining = client.get("/api/v1/wishlist").json()[0]
    assert remaining["target_price_minor"] == 1500
    assert remaining["priority"] == 1
    batch = client.get(f"/api/v1/collection/{entry['figure_id']}/batches").json()[0]
    assert batch["purchase_price_minor"] == 1200
    assert post(client, "/api/v1/wishlist", {"name": "Bad", "priority": 4}).status_code == 422


def test_edit_wishlist_checks_version_and_keeps_collection_separate(client):
    entry = post(client, "/api/v1/wishlist", {"name": "Cole", "quantity_remaining": 2}).json()
    path = f"/api/v1/wishlist/{entry['id']}"
    payload = {
        "version": 1,
        "quantity_remaining": 3,
        "priority": 1,
        "target_price_minor": 0,
        "desired_origin": "replica",
        "notes": "Dodatkowy egzemplarz",
    }
    changed = client.patch(path, json=payload, headers={"X-FigDex-Request": "1"})
    assert changed.status_code == 200
    assert changed.json()["version"] == 2
    assert changed.json()["target_price_minor"] == 0
    assert changed.json()["quantity_remaining"] == 3
    assert client.patch(path, json=payload, headers={"X-FigDex-Request": "1"}).status_code == 409
    assert client.get("/api/v1/statistics").json()["copies"] == 0


def test_undo_partial_and_full_transfer(client):
    entry = post(client, "/api/v1/wishlist", {"name": "Nya", "quantity_remaining": 2}).json()
    transfer_path = f"/api/v1/wishlist/{entry['id']}/transfer"
    first = post(
        client,
        transfer_path,
        {"version": 1, "quantity": 1, "origin": "lego", "condition": "used"},
    ).json()
    undo_path = f"/api/v1/wishlist/transfers/{first['undo_id']}/undo"
    undone = client.post(undo_path, headers={"X-FigDex-Request": "1"})
    assert undone.status_code == 200
    assert undone.json()["quantity_remaining"] == 2
    assert client.get("/api/v1/statistics").json()["copies"] == 0
    assert client.post(undo_path, headers={"X-FigDex-Request": "1"}).status_code == 409

    current = client.get("/api/v1/wishlist").json()[0]
    full = post(
        client,
        transfer_path,
        {"version": current["version"], "quantity": 2, "origin": "lego", "condition": "new"},
    ).json()
    assert client.get("/api/v1/wishlist").json() == []
    assert client.post(
        f"/api/v1/wishlist/transfers/{full['undo_id']}/undo",
        headers={"X-FigDex-Request": "1"},
    ).status_code == 200
    restored = client.get("/api/v1/wishlist").json()[0]
    assert restored["id"] == entry["id"]
    assert restored["quantity_remaining"] == 2
    assert client.get("/api/v1/statistics").json()["copies"] == 0


def test_undo_transfer_rejects_later_edits(client):
    entry = post(client, "/api/v1/wishlist", {"name": "Zane", "quantity_remaining": 2}).json()
    transfer = post(
        client,
        f"/api/v1/wishlist/{entry['id']}/transfer",
        {"version": 1, "quantity": 1, "origin": "lego", "condition": "used"},
    ).json()
    batch = client.get(f"/api/v1/collection/{entry['figure_id']}/batches").json()[0]
    changed = {
        "version": batch["version"],
        "origin": "lego",
        "condition": "new",
        "quantity": 1,
    }
    assert client.patch(
        f"/api/v1/batches/{batch['id']}", json=changed, headers={"X-FigDex-Request": "1"}
    ).status_code == 200
    undo_path = f"/api/v1/wishlist/transfers/{transfer['undo_id']}/undo"
    response = client.post(undo_path, headers={"X-FigDex-Request": "1"})
    assert response.json()["code"] == "batch_changed"
    assert client.get("/api/v1/statistics").json()["copies"] == 1


def test_undo_transfer_rejects_changed_wishlist(client):
    entry = post(client, "/api/v1/wishlist", {"name": "Jay", "quantity_remaining": 2}).json()
    transfer = post(
        client,
        f"/api/v1/wishlist/{entry['id']}/transfer",
        {"version": 1, "quantity": 1, "origin": "lego", "condition": "used"},
    ).json()
    edit = {
        "version": 2,
        "quantity_remaining": 1,
        "priority": 1,
        "notes": "Pilne",
    }
    assert client.patch(
        f"/api/v1/wishlist/{entry['id']}", json=edit, headers={"X-FigDex-Request": "1"}
    ).status_code == 200
    result = client.post(
        f"/api/v1/wishlist/transfers/{transfer['undo_id']}/undo",
        headers={"X-FigDex-Request": "1"},
    )
    assert result.status_code == 409
    assert result.json()["code"] == "wishlist_changed"
