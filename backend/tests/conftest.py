from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("FIGDEX_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("FIGDEX_CATALOG_AUTO_SYNC", "false")
    command.upgrade(Config(str(Path(__file__).resolve().parents[1] / "alembic.ini")), "head")
    return tmp_path


@pytest.fixture
def client(data_dir):
    with TestClient(create_app(Settings(data_dir=data_dir)), base_url="http://localhost") as client:
        yield client
