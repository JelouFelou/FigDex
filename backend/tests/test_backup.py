import sqlite3

import pytest
from alembic import command
from alembic.config import Config

from app.backup import snapshot


def test_invalid_backup_does_not_leave_partial_restore(tmp_path):
    invalid = tmp_path / "invalid.sqlite"
    with sqlite3.connect(invalid) as connection:
        connection.execute("CREATE TABLE wrong_schema (id INTEGER)")
    destination = tmp_path / "restore.sqlite"
    with pytest.raises(sqlite3.OperationalError):
        snapshot(invalid, destination)
    assert not destination.exists()


def test_snapshot_refuses_missing_source_and_same_file(data_dir):
    database = data_dir / "collection.sqlite"
    with pytest.raises(ValueError, match="must differ"):
        snapshot(database, database)
    with pytest.raises(ValueError, match="does not exist"):
        snapshot(data_dir / "missing.sqlite", data_dir / "destination.sqlite")
    assert not (data_dir / "destination.sqlite").exists()


def test_migration_matches_models_and_is_repeatable(data_dir):
    from pathlib import Path

    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    command.upgrade(config, "head")
    command.check(config)
