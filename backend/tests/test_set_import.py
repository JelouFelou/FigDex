import json
from uuid import uuid4


def post(client, path, body, key=None):
    headers = {"X-FigDex-Request": "1"}
    if key:
        headers["Idempotency-Key"] = key
    return client.post(path, json=body, headers=headers)


def test_preview_is_local_and_does_not_save_or_infer_quantity(client):
    source = [
        {"setNumber": "12345", "name": "Example", "imageUrl": "https://example.test/x"},
        {"setNumber": "67890", "name": "Another", "dateAdded": "2025-01-01"},
        {"setNumber": "", "name": "Unknown"},
    ]
    response = post(client, "/api/v1/sets/import/preview", {
        "kind": "lego_builder_json", "content": json.dumps(source)
    })
    assert response.status_code == 200
    assert [row["status"] for row in response.json()["rows"]] == ["new", "new", "number_invalid"]
    assert response.json()["rows"][0]["quantity"] == 1
    assert "imageUrl" not in response.text
    assert client.get("/api/v1/sets").json()["total"] == 0


def test_import_is_idempotent_and_reimport_keeps_existing_quantity(client):
    payload = {"kind": "list", "entries": [
        {"number": "12345", "name": "Example", "quantity": 2, "action": "add"}
    ]}
    key = str(uuid4())
    first = post(client, "/api/v1/sets/import/commit", payload, key)
    assert first.status_code == 200 and first.json()["added"] == 1
    again = post(client, "/api/v1/sets/import/commit", payload, key)
    assert again.status_code == 200 and again.json() == first.json()
    assert client.get("/api/v1/sets").json()["items"][0]["quantity"] == 2
    preview = post(client, "/api/v1/sets/import/preview", {
        "kind": "list", "content": "12345\n"
    })
    assert preview.json()["rows"][0]["status"] == "existing"
    keep = post(client, "/api/v1/sets/import/commit", {"kind": "list", "entries": [
        {"number": "12345", "name": "Other", "quantity": 1, "action": "keep"}
    ]}, str(uuid4()))
    assert keep.status_code == 200 and keep.json()["kept"] == 1
    assert client.get("/api/v1/sets").json()["items"][0]["quantity"] == 2
    assert client.get("/api/v1/statistics").json()["copies"] == 0


def test_duplicate_and_invalid_rows_require_review(client):
    preview = post(client, "/api/v1/sets/import/preview", {
        "kind": "list", "content": "12345\n12345\nnot-a-number\n"
    })
    assert [row["status"] for row in preview.json()["rows"]] == [
        "duplicate", "duplicate", "number_invalid"
    ]
    response = post(client, "/api/v1/sets/import/commit", {"kind": "list", "entries": [
        {"number": "12345", "quantity": 1, "action": "add"},
        {"number": "12345", "quantity": 1, "action": "add"},
    ]}, str(uuid4()))
    assert response.status_code == 422


def test_csv_quantity_and_explicit_replace(client):
    preview = post(client, "/api/v1/sets/import/preview", {
        "kind": "csv", "content": "setNumber,name,quantity\n12345,Example,3\n"
    })
    assert preview.json()["rows"][0]["quantity"] == 3
    add = post(client, "/api/v1/sets/import/commit", {"kind": "csv", "entries": [
        {"number": "12345", "name": "Example", "quantity": 3, "action": "add"}
    ]}, str(uuid4()))
    assert add.status_code == 200
    replace = post(client, "/api/v1/sets/import/commit", {"kind": "csv", "entries": [
        {"number": "12345", "name": "Example", "quantity": 1, "action": "replace"}
    ]}, str(uuid4()))
    assert replace.status_code == 200
    assert client.get("/api/v1/sets").json()["items"][0]["quantity"] == 1


def test_reimport_reports_absent_without_removing_it(client):
    response = post(client, "/api/v1/sets/import/commit", {"kind": "list", "entries": [
        {"number": "12345", "name": "A", "quantity": 2, "action": "add"},
        {"number": "67890", "name": "B", "quantity": 1, "action": "add"},
    ]}, str(uuid4()))
    assert response.status_code == 200
    preview = post(client, "/api/v1/sets/import/preview", {
        "kind": "list", "content": "12345\n99999"
    }).json()
    assert preview["absent_count"] == 1
    assert preview["absent"][0]["number"] == "67890"
    assert [row["status"] for row in preview["rows"]] == ["existing", "new"]
    assert client.get("/api/v1/sets").json()["total"] == 2


def test_version_conflict_and_delete_does_not_change_figures(client):
    assert post(client, "/api/v1/sets/import/commit", {"kind": "manual", "entries": [
        {"number": "12345", "quantity": 1, "action": "add"}
    ]}, str(uuid4())).status_code == 200
    item = client.get("/api/v1/sets").json()["items"][0]
    update = client.patch(f"/api/v1/sets/{item['id']}", json={
        "version": item["version"], "name": "New name", "quantity": 2
    }, headers={"X-FigDex-Request": "1"})
    assert update.status_code == 200
    stale = client.delete(
        f"/api/v1/sets/{item['id']}?version={item['version']}",
        headers={"X-FigDex-Request": "1"},
    )
    assert stale.status_code == 409
    deleted = client.delete(
        f"/api/v1/sets/{item['id']}?version={update.json()['version']}",
        headers={"X-FigDex-Request": "1"},
    )
    assert deleted.status_code == 200
    assert client.get("/api/v1/statistics").json()["copies"] == 0
