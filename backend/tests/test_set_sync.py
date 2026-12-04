import time

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.config import Settings
from app.database import make_engine
from app.main import create_app
from app.models import OwnedSet, SetFigure
from app.providers.contracts import CatalogFigure, CatalogPage


class FakeProvider:
    async def find_set_variants(self, number, page=1):
        return [f"{number}-1"], False

    async def get_set_figures(self, number, page=1):
        return CatalogPage(items=[CatalogFigure(
            provider="rebrickable", external_id="fig-900001", name="Synthetic figure",
            image_url=None, quantity=2,
        )], total=1)


def test_catalog_base_set_number_returns_variant_choices(data_dir):
    class ChoiceProvider(FakeProvider):
        async def find_set_variant_details(self, number, page=1):
            assert number == "12345" and page == 1
            return [{
                "number": "12345-1", "name": "First edition", "year": 2020,
                "num_parts": 100, "image_url": None,
            }, {
                "number": "12345-2", "name": "Second edition", "year": 2021,
                "num_parts": 120, "image_url": None,
            }], False

    app = create_app(Settings(data_dir=data_dir, rebrickable_api_key=""), provider=ChoiceProvider())
    with TestClient(app, base_url="http://localhost") as client:
        variants = client.get("/api/v1/catalog/sets/12345/variants")
        assert variants.status_code == 200
        assert [row["number"] for row in variants.json()["items"]] == [
            "12345-1", "12345-2"
        ]
        assert client.get("/api/v1/catalog/sets/abc/variants").status_code == 422


def test_owned_set_sync_extracts_figures_without_creating_physical_copies(data_dir):
    settings = Settings(data_dir=data_dir, rebrickable_api_key="")
    engine = make_engine(settings.database_url)
    with Session(engine) as session, session.begin():
        session.add(OwnedSet(
            number="12345", name="Synthetic set", quantity=2,
            catalog_status="unresolved",
        ))
    app = create_app(settings, provider=FakeProvider())
    with TestClient(app, base_url="http://localhost") as client:
        started = client.post("/api/v1/sets/sync/start", headers={"X-FigDex-Request": "1"})
        assert started.status_code == 200 and started.json()["queued"] == 1
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            listing = client.get("/api/v1/sets").json()["items"]
            if listing[0]["catalog_status"] == "ready":
                break
            time.sleep(0.1)
        else:
            raise AssertionError("set sync did not finish")
        item = listing[0]
        assert item["canonical_number"] == "12345-1"
        figures = client.get(f"/api/v1/sets/{item['id']}/figures").json()
        assert figures["total"] == 1
        assert figures["items"][0]["per_set"] == 2
        assert figures["items"][0]["expected"] == 4
        assert figures["items"][0]["owned_lego"] == 0
        assert figures["items"][0]["verification"] == "unknown"
        assert client.get("/api/v1/statistics").json()["copies"] == 0


def test_ambiguous_set_variant_requires_user_choice(data_dir):
    class AmbiguousProvider(FakeProvider):
        async def find_set_variants(self, number, page=1):
            return [f"{number}-1", f"{number}-2"], False

        async def find_set_variant_details(self, number, page=1):
            return [
                {"number": f"{number}-1", "name": "First", "year": 2020,
                 "num_parts": 100, "image_url": None},
                {"number": f"{number}-2", "name": "Second", "year": 2021,
                 "num_parts": 120, "image_url": None},
            ], False

    settings = Settings(data_dir=data_dir, rebrickable_api_key="")
    engine = make_engine(settings.database_url)
    with Session(engine) as session, session.begin():
        session.add(OwnedSet(number="12345", quantity=1, catalog_status="unresolved"))
    app = create_app(settings, provider=AmbiguousProvider())
    with TestClient(app, base_url="http://localhost") as client:
        started = client.post("/api/v1/sets/sync/start", headers={"X-FigDex-Request": "1"})
        assert started.status_code == 200 and started.json()["queued"] == 1
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            item = client.get("/api/v1/sets").json()["items"][0]
            if item["variant_candidates"]:
                break
            time.sleep(0.1)
        else:
            raise AssertionError("variant matching did not finish")
        assert item["catalog_status"] == "unresolved"
        assert item["canonical_number"] is None
        assert item["variant_candidates"] == ["12345-1", "12345-2"]
        choices = client.get("/api/v1/sets/sync/needs-choice").json()
        assert choices["total"] == 1
        details = client.get(f"/api/v1/sets/{item['id']}/variants").json()
        assert [row["name"] for row in details["items"]] == ["First", "Second"]
        assert client.get(f"/api/v1/sets/{item['id']}/figures").json()["total"] == 0
        selected = client.post(f"/api/v1/sets/{item['id']}/variant", json={
            "version": item["version"], "canonical_number": "12345-2",
        }, headers={"X-FigDex-Request": "1"})
        assert selected.status_code == 200
        assert selected.json()["canonical_number"] == "12345-2"


def test_existing_sets_do_not_leave_device_on_startup(data_dir):
    calls = []

    class ObservedProvider(FakeProvider):
        async def find_set_variants(self, number, page=1):
            calls.append(number)
            return await super().find_set_variants(number, page)

    settings = Settings(data_dir=data_dir, rebrickable_api_key="")
    engine = make_engine(settings.database_url)
    with Session(engine) as session, session.begin():
        session.add(OwnedSet(number="12345", quantity=1, catalog_status="unresolved"))
    app = create_app(settings, provider=ObservedProvider())
    with TestClient(app, base_url="http://localhost") as client:
        status = client.get("/api/v1/sets/sync/status").json()
        assert status["queued"] == 0
        time.sleep(0.2)
        assert calls == []


def test_multiple_selected_variants_aggregate_expected_figures_without_copies(data_dir):
    calls = []

    class MultiProvider(FakeProvider):
        async def find_set_variants(self, number, page=1):
            return [f"{number}-1", f"{number}-2", f"{number}-3"], False

        async def get_set_figures(self, number, page=1):
            calls.append(number)
            suffix = number.rsplit("-", 1)[1]
            items = [CatalogFigure(
                provider="rebrickable", external_id="fig-900001",
                name="Shared figure", quantity=1,
            ), CatalogFigure(
                provider="rebrickable", external_id=f"fig-90000{int(suffix) + 1}",
                name=f"Only in variant {suffix}", quantity=2 if suffix == "1" else 1,
            )]
            return CatalogPage(items=items, total=len(items))

    settings = Settings(data_dir=data_dir, rebrickable_api_key="")
    engine = make_engine(settings.database_url)
    with Session(engine) as session, session.begin():
        session.add(OwnedSet(
            number="12345", quantity=1, catalog_status="unresolved",
            variant_candidates='["12345-1","12345-2","12345-3"]',
        ))
    app = create_app(settings, provider=MultiProvider())
    with TestClient(app, base_url="http://localhost") as client:
        item = client.get("/api/v1/sets").json()["items"][0]
        invalid = client.put(f"/api/v1/sets/{item['id']}/selected-variants", json={
            "version": item["version"], "variants": [
                {"number": "12345-4", "quantity": 1},
            ],
        }, headers={"X-FigDex-Request": "1"})
        assert invalid.status_code == 422
        duplicate = client.put(f"/api/v1/sets/{item['id']}/selected-variants", json={
            "version": item["version"], "variants": [
                {"number": "12345-1", "quantity": 1},
                {"number": "12345-1", "quantity": 1},
            ],
        }, headers={"X-FigDex-Request": "1"})
        assert duplicate.status_code == 422
        response = client.put(f"/api/v1/sets/{item['id']}/selected-variants", json={
            "version": item["version"], "variants": [
                {"number": "12345-1", "quantity": 1},
                {"number": "12345-2", "quantity": 2},
            ],
        }, headers={"X-FigDex-Request": "1"})
        assert response.status_code == 200
        assert response.json()["quantity"] == 3
        assert client.get("/api/v1/sets/sync/needs-choice").json()["total"] == 0
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            item = client.get("/api/v1/sets").json()["items"][0]
            if item["catalog_status"] == "ready":
                break
            time.sleep(0.1)
        else:
            raise AssertionError("selected variants did not sync")
        assert sorted(calls) == ["12345-1", "12345-2"]
        figures = client.get(f"/api/v1/sets/{item['id']}/figures").json()
        by_id = {row["external_id"]: row for row in figures["items"]}
        assert by_id["fig-900001"]["expected"] == 3
        assert by_id["fig-900002"]["expected"] == 2
        assert by_id["fig-900003"]["expected"] == 2
        assert client.get("/api/v1/statistics").json()["copies"] == 0
        blocked = client.patch(f"/api/v1/sets/{item['id']}", json={
            "version": item["version"], "name": None, "quantity": 4,
        }, headers={"X-FigDex-Request": "1"})
        assert blocked.status_code == 409
        revised = client.put(f"/api/v1/sets/{item['id']}/selected-variants", json={
            "version": item["version"], "variants": [
                {"number": "12345-1", "quantity": 2},
            ],
        }, headers={"X-FigDex-Request": "1"})
        assert revised.status_code == 200
        figures = client.get(f"/api/v1/sets/{item['id']}/figures").json()
        by_id = {row["external_id"]: row for row in figures["items"]}
        assert figures["total"] == 2
        assert by_id["fig-900001"]["expected"] == 2
        assert "fig-900003" not in by_id
        assert client.get("/api/v1/statistics").json()["copies"] == 0


def test_complete_series_bundle_is_removed_from_saved_choices(data_dir):
    class SeriesProvider(FakeProvider):
        async def find_set_variants(self, number, page=1):
            return [f"{number}-1", f"{number}-2"], False

        async def find_set_variant_details(self, number, page=1):
            return [
                {"number": f"{number}-1", "name": "Figure 1", "year": 2013,
                 "num_parts": 5, "image_url": None},
                {"number": f"{number}-2", "name": "Figure 2", "year": 2013,
                 "num_parts": 5, "image_url": None},
            ], False

    settings = Settings(data_dir=data_dir, rebrickable_api_key="")
    engine = make_engine(settings.database_url)
    with Session(engine) as session, session.begin():
        session.add(OwnedSet(
            number="71000", quantity=1, catalog_status="unresolved",
            variant_candidates='["71000-1","71000-2","71000-17"]',
        ))
    app = create_app(settings, provider=SeriesProvider())
    with TestClient(app, base_url="http://localhost") as client:
        item = client.get("/api/v1/sets").json()["items"][0]
        rejected = client.put(f"/api/v1/sets/{item['id']}/selected-variants", json={
            "version": item["version"],
            "variants": [{"number": "71000-17", "quantity": 1}],
        }, headers={"X-FigDex-Request": "1"})
        assert rejected.status_code == 422
        legacy = client.post(f"/api/v1/sets/{item['id']}/variant", json={
            "version": item["version"], "canonical_number": "71000-17",
        }, headers={"X-FigDex-Request": "1"})
        assert legacy.status_code == 422
        refreshed = client.post(
            f"/api/v1/sets/{item['id']}/variant-options",
            headers={"X-FigDex-Request": "1"},
        )
        assert refreshed.status_code == 200
        assert refreshed.json()["variant_candidates"] == ["71000-1", "71000-2"]
        details = client.get(f"/api/v1/sets/{item['id']}/variants").json()
        assert [row["number"] for row in details["items"]] == ["71000-1", "71000-2"]


def test_legacy_single_variant_can_be_expanded_to_multiple(data_dir):
    class TwoVariants(FakeProvider):
        async def find_set_variants(self, number, page=1):
            return [f"{number}-1", f"{number}-2"], False

    settings = Settings(data_dir=data_dir, rebrickable_api_key="")
    engine = make_engine(settings.database_url)
    with Session(engine) as session, session.begin():
        owned = OwnedSet(
            number="12345", canonical_number="12345-1", quantity=1,
            catalog_status="ready",
        )
        session.add(owned)
        session.flush()
        session.add(SetFigure(
            owned_set_id=owned.id, external_id="fig-900001",
            name="Old cache", quantity=1,
        ))
    app = create_app(settings, provider=TwoVariants())
    with TestClient(app, base_url="http://localhost") as client:
        item = client.get("/api/v1/sets").json()["items"][0]
        assert item["variant_candidates"] == []
        restored = client.post(
            f"/api/v1/sets/{item['id']}/variant-options",
            headers={"X-FigDex-Request": "1"},
        )
        assert restored.status_code == 200
        assert restored.json()["variant_candidates"] == ["12345-1", "12345-2"]
        changed = client.put(f"/api/v1/sets/{item['id']}/selected-variants", json={
            "version": restored.json()["version"], "variants": [
                {"number": "12345-1", "quantity": 1},
                {"number": "12345-2", "quantity": 1},
            ],
        }, headers={"X-FigDex-Request": "1"})
        assert changed.status_code == 200
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            item = client.get("/api/v1/sets").json()["items"][0]
            if item["catalog_status"] == "ready":
                break
            time.sleep(0.1)
        assert item["catalog_status"] == "ready"
        figures = client.get(f"/api/v1/sets/{item['id']}/figures").json()
        assert figures["items"][0]["expected"] == 4
        with Session(engine) as session:
            assert session.query(SetFigure).filter_by(owned_set_id=item["id"]).count() == 0
