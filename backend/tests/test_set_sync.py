import time

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.config import Settings
from app.database import make_engine
from app.main import create_app
from app.models import OwnedSet
from app.providers.contracts import CatalogFigure, CatalogPage


class FakeProvider:
    async def find_set_variants(self, number, page=1):
        return [f"{number}-1"], False

    async def get_set_figures(self, number, page=1):
        return CatalogPage(items=[CatalogFigure(
            provider="rebrickable", external_id="fig-900001", name="Synthetic figure",
            image_url=None, quantity=2,
        )], total=1)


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
