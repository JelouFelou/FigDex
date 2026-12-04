"""Importing cached set inventories creates physical copies only once."""

from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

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


def seed_set(data_dir, number="12345-1", quantity=2, figure="fig-900001"):
    engine = make_engine(Settings(data_dir=data_dir).database_url)
    with Session(engine) as session, session.begin():
        owned = OwnedSet(number=number, name="Example", quantity=quantity, catalog_status="ready")
        session.add(owned)
        session.flush()
        session.add(SetFigure(
            owned_set_id=owned.id, external_id=figure, name="Example minifigure",
            image_url="https://example.test/figure.png", quantity=2,
        ))
    engine.dispose()


def decisions(preview, action="add", item_id=None):
    return [{
        "set_number": row["set_number"], "external_id": row["external_id"],
        "action": action, "collection_item_id": item_id,
    } for row in preview["rows"] if row["remaining"]]


def commit(client, preview, selected, key=None):
    return client.post("/api/v1/sets/figures/import/commit", json={
        "fingerprint": preview["fingerprint"], "decisions": selected,
    }, headers={"X-FigDex-Request": "1", "Idempotency-Key": key or str(uuid4())})


def test_set_import_is_reviewed_idempotent_and_preserves_manual_changes(client, data_dir):
    seed_set(data_dir)
    preview = client.get("/api/v1/sets/figures/import/preview").json()
    assert preview["ready_sets"] == 1
    assert preview["rows"][0]["expected"] == 4
    assert preview["rows"][0]["remaining"] == 4
    assert client.get("/api/v1/statistics").json()["copies"] == 0

    key = str(uuid4())
    selected = decisions(preview)
    first = commit(client, preview, selected, key)
    assert first.status_code == 200 and first.json()["added_copies"] == 4
    assert commit(client, preview, selected, key).json() == first.json()
    assert client.get("/api/v1/statistics").json()["copies"] == 4
    again = client.get("/api/v1/sets/figures/import/preview").json()
    assert again["rows"][0]["remaining"] == 0
    assert commit(client, preview, selected).status_code == 409

    engine = make_engine(Settings(data_dir=data_dir).database_url)
    with Session(engine) as session, session.begin():
        item = session.scalar(select(CollectionItem))
        item.condition = "damaged"
        item.notes = "My own note"
        owned = session.scalar(select(OwnedSet))
        owned.quantity = 3
    bigger = client.get("/api/v1/sets/figures/import/preview").json()
    assert bigger["rows"][0]["remaining"] == 2
    assert commit(client, bigger, decisions(bigger)).json()["added_copies"] == 2
    with Session(engine) as session:
        manual_item = session.scalar(select(CollectionItem).where(
            CollectionItem.notes == "My own note"
        ))
        assert manual_item.condition == "damaged"
        assert len(session.scalars(select(SetFigureAllocation)).all()) == 2
    engine.dispose()


def test_existing_lego_copy_can_be_linked_without_duplication(client, data_dir):
    seed_set(data_dir)
    engine = make_engine(Settings(data_dir=data_dir).database_url)
    with Session(engine) as session, session.begin():
        figure = Figure(name="Existing")
        session.add(figure)
        session.flush()
        session.add(FigureSource(
            figure_id=figure.id, provider="rebrickable", external_id="fig-900001"
        ))
        item = CollectionItem(figure_id=figure.id, origin="lego", condition="used", quantity=4)
        session.add(item)
        session.flush()
        item_id = item.id
    preview = client.get("/api/v1/sets/figures/import/preview").json()
    assert preview["rows"][0]["existing"] == [{"item_id": item_id, "available": 4}]
    result = commit(client, preview, decisions(preview, "link", item_id))
    assert result.status_code == 200 and result.json()["linked_copies"] == 4
    assert client.get("/api/v1/statistics").json()["copies"] == 4
    assert client.get("/api/v1/sets/figures/import/preview").json()["rows"][0]["remaining"] == 0
    engine.dispose()


def test_skipped_and_manually_deleted_copies_stay_reconciled(client, data_dir):
    seed_set(data_dir)
    preview = client.get("/api/v1/sets/figures/import/preview").json()
    result = commit(client, preview, decisions(preview, "skip"))
    assert result.status_code == 200 and result.json()["skipped_copies"] == 4
    assert client.get("/api/v1/statistics").json()["copies"] == 0
    assert client.get("/api/v1/sets/figures/import/preview").json()["rows"][0]["remaining"] == 0

    engine = make_engine(Settings(data_dir=data_dir).database_url)
    with Session(engine) as session, session.begin():
        session.scalar(select(OwnedSet)).quantity = 3
    bigger = client.get("/api/v1/sets/figures/import/preview").json()
    assert bigger["rows"][0]["remaining"] == 2
    assert commit(client, bigger, decisions(bigger)).json()["added_copies"] == 2
    with Session(engine) as session, session.begin():
        session.delete(session.scalar(select(CollectionItem)))
    after_delete = client.get("/api/v1/sets/figures/import/preview").json()
    assert after_delete["rows"][0]["remaining"] == 0
    assert client.get("/api/v1/statistics").json()["copies"] == 0
    engine.dispose()


def test_import_quantity_can_be_corrected_without_reimporting_excluded_copies(client, data_dir):
    seed_set(data_dir)
    preview = client.get("/api/v1/sets/figures/import/preview").json()
    selected = decisions(preview)
    selected[0].update(quantity=2, condition="new", completeness="incomplete")
    result = commit(client, preview, selected)
    assert result.status_code == 200
    assert {key: result.json()[key] for key in (
        "added_copies", "linked_copies", "skipped_copies"
    )} == {"added_copies": 2, "linked_copies": 0, "skipped_copies": 2}
    assert client.get("/api/v1/sets/figures/import/preview").json()["rows"][0]["remaining"] == 0
    engine = make_engine(Settings(data_dir=data_dir).database_url)
    with Session(engine) as session:
        item = session.scalar(select(CollectionItem))
        assert (item.quantity, item.condition, item.completeness) == (2, "new", "incomplete")
        assert sorted(row.action for row in session.scalars(select(SetFigureAllocation))) == [
            "add", "skip"
        ]
    engine.dispose()


def test_whole_set_import_can_be_undone_without_losing_existing_copies(client, data_dir):
    seed_set(data_dir)
    preview = client.get("/api/v1/sets/figures/import/preview").json()
    key = str(uuid4())
    result = commit(client, preview, decisions(preview), key)
    assert result.status_code == 200 and result.json()["undo_id"] == key
    assert client.get("/api/v1/statistics").json()["copies"] == 4
    path = f"/api/v1/sets/figures/import/{key}/undo"
    undone = client.post(path, headers={"X-FigDex-Request": "1"})
    assert undone.status_code == 200 and undone.json() == {"undone": True}
    assert client.post(path, headers={"X-FigDex-Request": "1"}).json() == {"undone": True}
    assert client.get("/api/v1/statistics").json()["copies"] == 0
    assert client.get("/api/v1/sets/figures/import/preview").json()["rows"][0]["remaining"] == 4
    assert commit(client, preview, decisions(preview), key).status_code == 409


def test_import_undo_rejects_parties_modified_after_approval(client, data_dir):
    seed_set(data_dir)
    preview = client.get("/api/v1/sets/figures/import/preview").json()
    result = commit(client, preview, decisions(preview)).json()
    engine = make_engine(Settings(data_dir=data_dir).database_url)
    with Session(engine) as session, session.begin():
        session.scalar(select(CollectionItem)).version += 1
    path = f"/api/v1/sets/figures/import/{result['undo_id']}/undo"
    undone = client.post(path, headers={"X-FigDex-Request": "1"})
    assert undone.status_code == 409 and undone.json()["code"] == "set_import_changed"
    assert client.get("/api/v1/statistics").json()["copies"] == 4
    engine.dispose()


def test_import_undo_survives_app_restart(client, data_dir):
    seed_set(data_dir)
    preview = client.get("/api/v1/sets/figures/import/preview").json()
    result = commit(client, preview, decisions(preview)).json()
    with TestClient(
        create_app(Settings(data_dir=data_dir)), base_url="http://localhost"
    ) as restarted:
        assert restarted.get("/api/v1/statistics").json()["copies"] == 4
        response = restarted.post(
            f"/api/v1/sets/figures/import/{result['undo_id']}/undo",
            headers={"X-FigDex-Request": "1"},
        )
        assert response.status_code == 200
        assert restarted.get("/api/v1/statistics").json()["copies"] == 0
