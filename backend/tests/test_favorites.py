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


def test_favorites_appear_before_other_collection_cards(client):
    add(client, {"name": "Ahsoka", "origin": "lego", "condition": "used"})
    favorite = add(client, {"name": "Zane", "origin": "lego", "condition": "used"}).json()[
        "figure_id"
    ]
    client.put(f"/api/v1/favorites/{favorite}/lego", headers=HEADERS)
    cards = client.get("/api/v1/collection?page_size=1").json()["items"]
    assert [card["name"] for card in cards] == ["Zane"]


def test_collection_origin_filter_and_quantity_sort(client):
    add(client, {"name": "Ahsoka", "origin": "lego", "condition": "used", "quantity": 1})
    add(client, {"name": "Zane", "origin": "lego", "condition": "used", "quantity": 3})
    add(client, {"name": "Replica", "origin": "replica", "condition": "used"})
    filtered = client.get("/api/v1/collection?origin=lego&sort=quantity").json()
    assert filtered["total"] == 2
    assert [card["name"] for card in filtered["items"]] == ["Zane", "Ahsoka"]
    assert client.get("/api/v1/collection?origin=unknown").status_code == 422


def test_collection_filters_use_local_batch_metadata(client):
    jay = add(client, {
        "name": "Jay", "theme": "Ninjago", "origin": "lego",
        "condition": "used", "completeness": "complete", "quantity": 2,
    }).json()["figure_id"]
    add(client, {
        "figure_id": jay, "origin": "lego", "condition": "new",
        "completeness": "incomplete", "quantity": 1,
    })
    add(client, {
        "name": "Ahsoka", "theme": "Star Wars", "origin": "lego",
        "condition": "new", "completeness": "complete",
    })
    assert client.get("/api/v1/collection/filters").json()["themes"] == [
        "Ninjago", "Star Wars"
    ]
    cards = client.get("/api/v1/collection?theme=Ninjago").json()["items"]
    assert [(card["name"], card["quantity"]) for card in cards] == [("Jay", 3)]
    selected = client.get(
        "/api/v1/collection?theme=Ninjago&condition=used&completeness=complete"
    ).json()["items"]
    assert [(card["name"], card["quantity"]) for card in selected] == [("Jay", 2)]
    assert client.get("/api/v1/collection?completeness=unknown").json()["total"] == 0
    assert client.get("/api/v1/collection?condition=missing").status_code == 422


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
