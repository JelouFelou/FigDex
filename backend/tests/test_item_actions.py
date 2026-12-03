from uuid import uuid4

from tests.test_collection import add

HEADERS = {"X-FigDex-Request": "1"}


def test_split_edit_delete_and_undo(client):
    created = add(client, {"name": "Jay", "origin": "lego", "condition": "used", "quantity": 3})
    figure = created.json()["figure_id"]
    batch = client.get(f"/api/v1/collection/{figure}/batches").json()[0]
    changed = client.patch(
        f"/api/v1/batches/{batch['id']}",
        headers=HEADERS,
        json={
            "version": batch["version"],
            "scope": "one",
            "origin": "lego",
            "condition": "damaged",
            "quantity": 1,
        },
    )
    assert changed.status_code == 200
    batches = client.get(f"/api/v1/collection/{figure}/batches").json()
    assert sorted((part["quantity"], part["condition"]) for part in batches) == [
        (1, "damaged"),
        (2, "used"),
    ]
    assert client.get("/api/v1/collection").json()["items"][0]["quantity"] == 3
    deleted = client.post(
        f"/api/v1/batches/{changed.json()['id']}/delete",
        headers=HEADERS,
        json={
            "version": changed.json()["version"],
            "scope": "batch",
        },
    )
    assert deleted.status_code == 200
    assert client.get("/api/v1/statistics").json()["copies"] == 2
    undo_id = deleted.json()["undo_id"]
    assert client.post(f"/api/v1/undo/{undo_id}", headers=HEADERS).status_code == 200
    assert client.get("/api/v1/statistics").json()["copies"] == 3
    assert client.post(f"/api/v1/undo/{undo_id}", headers=HEADERS).status_code == 409


def test_stale_edit_and_delete_cannot_overwrite_changes(client):
    figure = add(client, {"name": "Zane", "origin": "lego", "condition": "used"}).json()[
        "figure_id"
    ]
    batch = client.get(f"/api/v1/collection/{figure}/batches").json()[0]
    path = f"/api/v1/batches/{batch['id']}"
    payload = {"version": 1, "origin": "lego", "condition": "new", "quantity": 1}
    assert client.patch(path, headers=HEADERS, json=payload).status_code == 200
    assert client.patch(path, headers=HEADERS, json=payload).status_code == 409
    assert client.post(path + "/delete", headers=HEADERS, json={"version": 1}).status_code == 409
    assert client.get("/api/v1/statistics").json()["copies"] == 1


def test_deleting_one_copy_retains_figure_and_undo_restores_count(client):
    figure = add(
        client, {"name": "R2", "origin": "lego", "condition": "used", "quantity": 3}
    ).json()["figure_id"]
    batch = client.get(f"/api/v1/collection/{figure}/batches").json()[0]
    result = client.post(
        f"/api/v1/batches/{batch['id']}/delete",
        headers=HEADERS,
        json={
            "version": 1,
            "scope": "one",
        },
    )
    assert result.status_code == 200
    assert client.get("/api/v1/statistics").json()["copies"] == 2
    assert (
        client.post(f"/api/v1/undo/{result.json()['undo_id']}", headers=HEADERS).status_code == 200
    )
    assert client.get("/api/v1/statistics").json()["copies"] == 3


def test_unknown_batch_is_404(client):
    assert client.get(f"/api/v1/collection/{uuid4()}/batches").status_code == 404
