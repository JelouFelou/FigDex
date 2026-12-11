"""Durable user corrections kept separate from rebuildable Rebrickable data."""

import json
import os
import tempfile
from pathlib import Path
from threading import RLock

LOCK = RLock()
FILENAME = "catalog-overrides.json"


def path_for(data_dir: Path) -> Path:
    return data_dir / FILENAME


def read_overrides(data_dir: Path) -> dict:
    path = path_for(data_dir)
    if not path.is_file():
        return {"version": 1, "folders": {}, "figures": {}}
    value = json.loads(path.read_text(encoding="utf-8"))
    if (not isinstance(value, dict) or value.get("version") != 1
            or not isinstance(value.get("folders"), dict)
            or not isinstance(value.get("figures"), dict)):
        raise ValueError("Invalid catalog overrides")
    return value


def write_overrides(data_dir: Path, value: dict) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    target = path_for(data_dir)
    descriptor, temporary = tempfile.mkstemp(prefix="catalog-overrides-", dir=data_dir)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as output:
            json.dump(value, output, ensure_ascii=False, sort_keys=True)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, target)
    finally:
        Path(temporary).unlink(missing_ok=True)


def update_overrides(data_dir: Path, operation):
    with LOCK:
        value = read_overrides(data_dir)
        result = operation(value)
        write_overrides(data_dir, value)
        return result
