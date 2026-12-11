"""SQLite snapshots and complete local-data archives."""

import argparse
import hashlib
import json
import os
import re
import shutil
import sqlite3
import tempfile
import zipfile
from contextlib import closing
from pathlib import Path

from app.catalog_overrides import FILENAME, path_for, read_overrides
from app.config import Settings
from app.media import media_path

SCHEMA_VERSION = "0012"
RESTORABLE_SCHEMA_VERSIONS = {"0010", "0011", SCHEMA_VERSION}
SHA256_PATTERN = re.compile(r"[0-9a-f]{64}\Z")


def _validate_database(path: Path) -> None:
    with closing(sqlite3.connect(path)) as database:
        if database.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("Database integrity check failed")
        if database.execute("PRAGMA foreign_key_check").fetchall():
            raise ValueError("Database foreign key check failed")
        version = database.execute("SELECT version_num FROM alembic_version").fetchone()[0]
        if version not in RESTORABLE_SCHEMA_VERSIONS:
            raise ValueError("Unsupported schema version")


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
        _validate_database(destination)
    except Exception:
        destination.unlink(missing_ok=True)
        raise


def _referenced_media(database_path: Path, data_dir: Path) -> list[tuple[str, Path]]:
    with closing(sqlite3.connect(database_path)) as database:
        rows = database.execute(
            "SELECT DISTINCT m.content_hash, m.original_ext "
            "FROM user_media m JOIN figure_photos p ON p.media_id = m.id"
        ).fetchall()
    files: dict[str, Path] = {}
    for content_hash, extension in rows:
        for suffix in (extension, "256.webp", "512.webp"):
            path = media_path(data_dir, content_hash, suffix)
            if not path.is_file() or path.is_symlink():
                raise ValueError("Referenced user photo is missing or unsafe")
            files[path.relative_to(data_dir).as_posix()] = path
    for folder in read_overrides(data_dir)["folders"].values():
        if not isinstance(folder, dict) or not folder.get("cover_hash"):
            continue
        content_hash, extension = folder["cover_hash"], folder.get("cover_ext")
        for suffix in (extension, "256.webp", "512.webp"):
            path = media_path(data_dir, content_hash, suffix)
            if not path.is_file() or path.is_symlink():
                raise ValueError("Referenced folder cover is missing or unsafe")
            files[path.relative_to(data_dir).as_posix()] = path
    return list(files.items())


def bundle(data_dir: Path, destination: Path) -> None:
    """Export the current database and all referenced user photos, without secrets/cache."""
    if not (data_dir / "collection.sqlite").is_file():
        raise ValueError("Source database does not exist")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as temporary:
        database_copy = Path(temporary) / "collection.sqlite"
        snapshot(data_dir / "collection.sqlite", database_copy)
        media_files = _referenced_media(database_copy, data_dir)
        files = [("collection.sqlite", database_copy), *media_files]
        if path_for(data_dir).is_file():
            files.append((FILENAME, path_for(data_dir)))
        manifest = {"format": 1, "schema": SCHEMA_VERSION, "files": {}}
        with destination.open("xb"):
            pass
        try:
            with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_STORED) as archive:
                for name, path in files:
                    digest = hashlib.sha256()
                    with path.open("rb") as source, archive.open(name, "w") as output:
                        for chunk in iter(lambda: source.read(1024 * 1024), b""):
                            digest.update(chunk)
                            output.write(chunk)
                    manifest["files"][name] = digest.hexdigest()
                archive.writestr("manifest.json", json.dumps(manifest, sort_keys=True))
        except Exception:
            destination.unlink(missing_ok=True)
            raise


def restore_bundle(source: Path, data_dir: Path) -> None:
    """Validate an archive completely before moving it into an empty data directory."""
    if data_dir.exists() and any(data_dir.iterdir()):
        raise ValueError("Restore requires an empty data directory")
    data_dir.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix="figdex-restore-", dir=data_dir.parent))
    try:
        with zipfile.ZipFile(source) as archive:
            names = archive.namelist()
            if names.count("manifest.json") != 1 or len(names) != len(set(names)):
                raise ValueError("Invalid backup manifest")
            manifest_info = archive.getinfo("manifest.json")
            if manifest_info.file_size > 4 * 1024 * 1024:
                raise ValueError("Backup manifest exceeds limit")
            manifest = json.loads(archive.read(manifest_info))
            if not isinstance(manifest, dict):
                raise ValueError("Invalid backup manifest")
            if (manifest.get("format") != 1
                    or manifest.get("schema") not in RESTORABLE_SCHEMA_VERSIONS):
                raise ValueError("Unsupported backup format")
            files = manifest.get("files")
            if not isinstance(files, dict) or "collection.sqlite" not in files:
                raise ValueError("Invalid backup manifest")
            if len(files) > 30001 or set(names) != set(files) | {"manifest.json"}:
                raise ValueError("Invalid backup contents")
            for name, expected_hash in files.items():
                if (
                    not isinstance(name, str)
                    or not isinstance(expected_hash, str)
                    or SHA256_PATTERN.fullmatch(expected_hash) is None
                ):
                    raise ValueError("Invalid backup manifest")
                if name not in {"collection.sqlite", FILENAME} and not (
                    name.startswith("user-media/")
                    and len(Path(name).parts) == 3
                    and "\\" not in name
                ):
                    raise ValueError("Unsafe backup path")
                if Path(name).is_absolute() or ".." in Path(name).parts:
                    raise ValueError("Unsafe backup path")
                info = archive.getinfo(name)
                limit = (4 * 1024**3 if name == "collection.sqlite"
                         else 4 * 1024**2 if name == FILENAME else 10 * 1024**2)
                if info.file_size > limit or info.file_size < 0:
                    raise ValueError("Backup file exceeds limit")
                target = staging / name
                target.parent.mkdir(parents=True, exist_ok=True)
                digest = hashlib.sha256()
                with archive.open(info) as input_file, target.open("xb") as output:
                    for chunk in iter(lambda: input_file.read(1024 * 1024), b""):
                        digest.update(chunk)
                        output.write(chunk)
                if digest.hexdigest() != expected_hash:
                    raise ValueError("Backup checksum mismatch")
        _validate_database(staging / "collection.sqlite")
        _referenced_media(staging / "collection.sqlite", staging)
        if data_dir.exists():
            data_dir.rmdir()
        os.replace(staging, data_dir)
    finally:
        if staging.exists():
            shutil.rmtree(staging)


def main():
    parser = argparse.ArgumentParser(description="Backup or restore FigDex data")
    parser.add_argument("action", choices=["create", "restore", "bundle", "restore-bundle"])
    parser.add_argument("path", type=Path, help="Backup file")
    parser.add_argument("--confirm-stopped", action="store_true")
    args = parser.parse_args()
    database = Settings().data_dir / "collection.sqlite"
    if args.action == "create":
        snapshot(database, args.path)
    elif args.action == "bundle":
        bundle(Settings().data_dir, args.path)
    elif args.action == "restore-bundle":
        if not args.confirm_stopped:
            parser.error("Stop the backend and pass --confirm-stopped before restoring")
        restore_bundle(args.path, Settings().data_dir)
    else:
        if not args.confirm_stopped:
            parser.error("Stop the backend and pass --confirm-stopped before restoring")
        if database.exists():
            parser.error("Restore only into an empty data directory; preserve the old one first")
        snapshot(args.path, database)
    print("Backup verified.")


if __name__ == "__main__":
    main()
