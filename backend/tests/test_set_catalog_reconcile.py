"""Full set -> local index -> allocation -> collection and catalog flows."""

import csv
import time
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.catalog_index import build_index
from app.config import Settings
from app.database import make_engine
from app.main import create_app
from app.models import (
    CollectionItem,
    Figure,
    FigureSource,
    OwnedSet,
    SetFigure,
    SetFigureAllocation,
)

HEADERS = {"X-FigDex-Request": "1"}


def index(data_dir, include_later=False):
    source = data_dir / "csv"
    source.mkdir(exist_ok=True)
    files = {
        "themes": (["id", "name", "parent_id"], [[1, "Ninjago", ""], [2, "Dreamzzz", ""]]),
        "sets": (["set_num", "name", "year", "theme_id"], [
            ["100-1", "Pilots", 2011, 1], ["101-1", "Snakes", 2012, 1],
            ["103-1", "No figures", 2023, 2],
            *([["104-1", "Later", 2024, 2]] if include_later else []),
        ]),
        "minifigs": (["fig_num", "name", "num_parts", "img_url"], [
            ["fig-1", "Jay", 4, ""], ["fig-2", "Lloyd", 4, ""],
            ["fig-3", "Mate", 4, ""],
        ]),
        "inventories": (["id", "version", "set_num"], [
            [1, 1, "100-1"], [2, 1, "101-1"], [3, 1, "103-1"],
            *([[4, 1, "104-1"]] if include_later else []),
        ]),
        "inventory_minifigs": (["inventory_id", "fig_num", "quantity"], [
            [1, "fig-1", 2], [1, "fig-2", 1], [2, "fig-1", 1],
            *([[4, "fig-3", 1]] if include_later else []),
        ]),
    }
    for name, (header, rows) in files.items():
        with (source / f"{name}.csv").open("w", encoding="utf-8", newline="") as output:
            writer = csv.writer(output)
            writer.writerow(header)
            writer.writerows(rows)
    build_index(source, data_dir)


def add_sets(client):
    return client.post("/api/v1/sets/import/commit", headers={
        **HEADERS, "Idempotency-Key": str(uuid4()),
    }, json={"kind": "list", "entries": [
        {"number": number, "name": number, "quantity": quantity, "action": "add"}
        for number, quantity in [("100-1", 2), ("101-1", 1), ("103-1", 1), ("104-1", 1)]
    ]})


def reconcile(client):
    response = client.post("/api/v1/sets/figures/reconcile/run", headers=HEADERS)
    assert response.status_code == 200, response.text
    return response.json()


def test_prior_import_reconciles_after_index_and_later_catalog_update(client, data_dir):
    assert add_sets(client).status_code == 200
    assert client.get("/api/v1/sets/figures/import/preview").json()["rows"] == []
    assert client.get("/api/v1/statistics").json()["copies"] == 0
    index(data_dir)
    client.put("/api/v1/catalog/bookmarks/fig-2", headers=HEADERS)
    first = reconcile(client)
    assert first["hydrated_sets"] == 3
    assert first["added_copies"] == 7
    assert client.get("/api/v1/statistics").json()["copies"] == 7
    assert client.get("/api/v1/catalog/tree?folder_id=1").json()["folder"]["owned_original"] == 2
    assert client.get("/api/v1/catalog/tree").json()["children"][0]["name"] == "Ninjago"
    cards = client.get("/api/v1/collection/variants").json()["items"]
    assert len(cards) == 2
    assert {item["name"]: item["quantity"] for item in cards} == {"Jay": 5, "Lloyd": 2}
    assert client.get("/api/v1/catalog/status?ids=fig-2").json()["fig-2"]["wishlist"] is False
    assert reconcile(client)["added_copies"] == 0
    imported_again = client.post("/api/v1/sets/import/commit", headers={
        **HEADERS, "Idempotency-Key": str(uuid4()),
    }, json={"kind": "list", "entries": [
        {"number": "100-1", "name": "Pilots", "quantity": 2, "action": "keep"},
    ]})
    assert imported_again.status_code == 200 and imported_again.json()["kept"] == 1
    assert reconcile(client)["added_copies"] == 0
    assert client.get("/api/v1/sets/figures/import/preview").json()["rows"][0]["remaining"] == 0
    index(data_dir, include_later=True)
    later = reconcile(client)
    assert later["added_copies"] == 1
    assert client.get("/api/v1/statistics").json()["copies"] == 8
    assert client.get("/api/v1/catalog/tree?folder_id=2").json()["folder"]["owned_original"] == 1
    assert reconcile(client)["added_copies"] == 0


def test_existing_original_is_linked_replica_preserved_and_auto_undo_stays_undone(client, data_dir):
    assert add_sets(client).status_code == 200
    index(data_dir)
    engine = make_engine(Settings(data_dir=data_dir).database_url)
    with Session(engine) as session, session.begin():
        figure = Figure(name="Jay")
        session.add(figure)
        session.flush()
        session.add(FigureSource(figure_id=figure.id, provider="rebrickable", external_id="fig-1"))
        session.add(CollectionItem(figure_id=figure.id, origin="lego", condition="used",
                                   quantity=5, notes="My note"))
        session.add(CollectionItem(figure_id=figure.id, origin="replica", condition="damaged",
                                   quantity=2, notes="Replica note"))
    result = reconcile(client)
    assert result["linked_copies"] == 5
    assert result["added_copies"] == 2
    assert client.get("/api/v1/statistics").json()["copies"] == 9
    with Session(engine) as session:
        original = session.scalar(select(CollectionItem).where(
            CollectionItem.notes == "My note"
        ))
        replica = session.scalar(select(CollectionItem).where(
            CollectionItem.notes == "Replica note"
        ))
        assert original.quantity == 5 and replica.quantity == 2
    last = client.get("/api/v1/sets/figures/reconcile/status").json()["last"]
    undone = client.post(f"/api/v1/sets/figures/import/{last['undo_id']}/undo", headers=HEADERS)
    assert undone.status_code == 200, undone.text
    assert client.get("/api/v1/statistics").json()["copies"] == 7
    assert reconcile(client)["added_copies"] == 0
    engine.dispose()


def test_exclusion_and_deleted_import_do_not_reappear(client, data_dir):
    engine = make_engine(Settings(data_dir=data_dir).database_url)
    with Session(engine) as session, session.begin():
        owned = OwnedSet(number="100-1", name="Pilots", quantity=1, catalog_status="ready")
        session.add(owned)
        session.flush()
        session.add(SetFigure(owned_set_id=owned.id, external_id="fig-2", name="Lloyd",
                              image_url=None, quantity=1))
    preview = client.get("/api/v1/sets/figures/import/preview").json()
    skipped = client.post("/api/v1/sets/figures/import/commit", headers={
        **HEADERS, "Idempotency-Key": str(uuid4()),
    }, json={"fingerprint": preview["fingerprint"], "decisions": [{
        "set_number": "100-1", "external_id": "fig-2", "action": "skip",
    }]})
    assert skipped.status_code == 200
    with Session(engine) as session, session.begin():
        session.scalar(select(OwnedSet)).catalog_status = "pending"
    index(data_dir)
    result = reconcile(client)
    assert result["added_copies"] == 2
    assert client.get("/api/v1/statistics").json()["copies"] == 2
    with Session(engine) as session, session.begin():
        imported = session.scalar(select(CollectionItem))
        session.delete(imported)
    assert reconcile(client)["added_copies"] == 0
    assert client.get("/api/v1/statistics").json()["copies"] == 0
    with Session(engine) as session:
        assert sorted(row.action for row in session.scalars(select(SetFigureAllocation))) == [
            "add", "skip",
        ]
    engine.dispose()


def test_unmapped_manual_original_is_left_for_review(client, data_dir):
    index(data_dir)
    with Session(make_engine(Settings(data_dir=data_dir).database_url)) as session, session.begin():
        session.add(OwnedSet(number="100-1", name="Pilots", quantity=1,
                             catalog_status="pending"))
        manual = Figure(name="Jay")
        session.add(manual)
        session.flush()
        session.add(CollectionItem(figure_id=manual.id, origin="lego", condition="used",
                                   quantity=1, notes="Unmapped original"))
    result = reconcile(client)
    assert result["added_copies"] == 1  # Lloyd; Jay requires a mapping decision.
    remaining = client.get("/api/v1/sets/figures/import/preview").json()["rows"]
    assert [(row["external_id"], row["remaining"]) for row in remaining
            if row["remaining"]] == [("fig-1", 2)]


def test_auto_undo_restores_bookmark_when_original_is_removed(client, data_dir):
    index(data_dir)
    with Session(make_engine(Settings(data_dir=data_dir).database_url)) as session, session.begin():
        session.add(OwnedSet(number="100-1", name="Pilots", quantity=1,
                             catalog_status="pending"))
    added = client.put("/api/v1/catalog/bookmarks/fig-2", headers=HEADERS)
    assert added.status_code == 200
    assert reconcile(client)["added_copies"] == 3
    assert client.get("/api/v1/catalog/status?ids=fig-2").json()["fig-2"]["wishlist"] is False
    last = client.get("/api/v1/sets/figures/reconcile/status").json()["last"]
    undo = client.post(f"/api/v1/sets/figures/import/{last['undo_id']}/undo", headers=HEADERS)
    assert undo.status_code == 200
    assert client.get("/api/v1/catalog/status?ids=fig-2").json()["fig-2"]["wishlist"] is True
    assert client.get("/api/v1/statistics").json()["copies"] == 0


def test_restart_completes_pending_import_from_local_index(data_dir):
    index(data_dir)
    engine = make_engine(Settings(data_dir=data_dir).database_url)
    with Session(engine) as session, session.begin():
        session.add(OwnedSet(number="100-1", name="Pilots", quantity=1,
                             catalog_status="pending"))
    engine.dispose()
    with TestClient(create_app(Settings(data_dir=data_dir)), base_url="http://localhost") as app:
        for _ in range(50):
            if app.get("/api/v1/statistics").json()["copies"] == 3:
                break
            time.sleep(.05)
        assert app.get("/api/v1/statistics").json()["copies"] == 3
        assert app.get("/api/v1/sets/figures/reconcile/status").json()["error"] is None
