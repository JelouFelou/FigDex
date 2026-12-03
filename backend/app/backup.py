"""Offline CLI for the current database-only foundation.

Uses SQLite Online Backup API (including WAL). Future media support needs a
versioned archive; do not describe this database snapshot as a full media backup.
"""

import argparse
import sqlite3
from contextlib import closing
from pathlib import Path

from app.config import Settings


def snapshot(source: Path, destination: Path) -> None:
    if not source.is_file():
        raise ValueError("Source database does not exist")
    if source.resolve() == destination.resolve():
        raise ValueError("Source and destination must differ")
    destination.parent.mkdir(parents=True, exist_ok=True)
    # Exclusive creation prevents accidental replacement of an existing backup.
    with destination.open("xb"):
        pass
    try:
        with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as src:
            with closing(sqlite3.connect(destination)) as dst:
                src.backup(dst)
                if dst.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise ValueError("Database integrity check failed")
                if dst.execute("PRAGMA foreign_key_check").fetchall():
                    raise ValueError("Database foreign key check failed")
                version = dst.execute("SELECT version_num FROM alembic_version").fetchone()
                if version != ("0005",):
                    raise ValueError("Unsupported schema version")
    except Exception:
        destination.unlink(missing_ok=True)
        raise


def main():
    parser = argparse.ArgumentParser(description="Snapshot or restore FigDex's initial database")
    parser.add_argument("action", choices=["create", "restore"])
    parser.add_argument("path", type=Path, help="Backup file")
    parser.add_argument("--confirm-stopped", action="store_true")
    args = parser.parse_args()
    database = Settings().data_dir / "collection.sqlite"
    if args.action == "create":
        snapshot(database, args.path)
    else:
        if not args.confirm_stopped:
            parser.error("Stop the backend and pass --confirm-stopped before restoring")
        if database.exists():
            parser.error("Restore only into an empty data directory; preserve the old one first")
        snapshot(args.path, database)
    print("Snapshot verified.")


if __name__ == "__main__":
    main()
