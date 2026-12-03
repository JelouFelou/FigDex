from tests.test_collection import add

HEADERS = {"X-FigDex-Request": "1"}


def test_favorite_is_per_origin_and_last_delete_undo_restores_it(client):
    figure = add(client, {"name": "Jay", "origin": "lego", "condition": "used"}).json()["figure_id"]
    add(client, {"figure_id": figure, "origin": "replica", "condition": "used"})
    lego = f"/api/v1/favorites/{figure}/lego"
    assert client.put(lego, headers=HEADERS).json() == {"favorite": True}
    assert client.put(lego, headers=HEADERS).status_code == 200
    all_cards = client.get("/api/v1/collection").json()["items"]
    assert [(card["origin"], card["favorite"]) for card in all_cards] == [
        ("lego", True),
        ("replica", False),
    ]
    assert client.get("/api/v1/collection?favorites_only=true").json()["total"] == 1
    batch = next(
        item
        for item in client.get(f"/api/v1/collection/{figure}/batches").json()
        if item["origin"] == "lego"
    )
    deleted = client.post(
        f"/api/v1/batches/{batch['id']}/delete", headers=HEADERS, json={"version": batch["version"]}
    )
    assert deleted.status_code == 200
    assert client.get("/api/v1/collection?favorites_only=true").json()["total"] == 0
    assert (
        client.post(f"/api/v1/undo/{deleted.json()['undo_id']}", headers=HEADERS).status_code == 200
    )
    assert client.get("/api/v1/collection?favorites_only=true").json()["total"] == 1
    assert client.delete(lego, headers=HEADERS).json() == {"favorite": False}
    assert client.delete(lego, headers=HEADERS).status_code == 200


def test_favorite_requires_owned_group(client):
    figure = add(client, {"name": "Zane", "origin": "lego", "condition": "used"}).json()[
        "figure_id"
    ]
    assert client.put(f"/api/v1/favorites/{figure}/replica", headers=HEADERS).status_code == 404


def test_moving_last_batch_removes_old_origin_favorite(client):
    figure = add(client, {"name": "Kai", "origin": "lego", "condition": "used"}).json()["figure_id"]
    client.put(f"/api/v1/favorites/{figure}/lego", headers=HEADERS)
    batch = client.get(f"/api/v1/collection/{figure}/batches").json()[0]
    response = client.patch(
        f"/api/v1/batches/{batch['id']}",
        headers=HEADERS,
        json={
            "version": batch["version"],
            "origin": "replica",
            "condition": "used",
            "quantity": 1,
        },
    )
    assert response.status_code == 200
    assert client.get("/api/v1/collection?favorites_only=true").json()["total"] == 0
    add(client, {"figure_id": figure, "origin": "lego", "condition": "used"})
    assert client.get("/api/v1/collection?favorites_only=true").json()["total"] == 0
