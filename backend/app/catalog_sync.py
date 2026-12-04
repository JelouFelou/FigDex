"""Download official CSV exports and atomically replace the catalog index."""

import json
import os
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx

from app.catalog_index import REQUIRED, build_index, index_path

BASE_URL = "https://cdn.rebrickable.com/media/downloads/"
INTERVAL = timedelta(hours=24)
RETRY = timedelta(minutes=15)
MAX_FILE_BYTES = 20_000_000


def _now() -> datetime:
    return datetime.now(UTC)


def _read_state(data_dir: Path) -> dict:
    try:
        value = json.loads((data_dir / "catalog_sync.json").read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_state(data_dir: Path, value: dict) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    path = data_dir / "catalog_sync.json"
    descriptor, name = tempfile.mkstemp(prefix="catalog-state-", dir=data_dir)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as output:
            json.dump(value, output, ensure_ascii=False)
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def status(data_dir: Path) -> dict:
    state = _read_state(data_dir)
    return {
        "ready": index_path(data_dir).is_file(),
        "last_checked": state.get("last_checked"),
        "last_synced": state.get("last_synced"),
        "error": state.get("error"),
        "next_check": state.get("next_check"),
    }


def due(data_dir: Path) -> bool:
    if not index_path(data_dir).is_file():
        return True
    next_check = _read_state(data_dir).get("next_check")
    if not next_check:
        return True
    try:
        return datetime.fromisoformat(next_check) <= _now()
    except ValueError:
        return True


def sync(data_dir: Path, *, force: bool = False, client: httpx.Client | None = None) -> dict:
    """Check validators; download all five files only if an export changed."""
    data_dir.mkdir(parents=True, exist_ok=True)
    previous = _read_state(data_dir)
    if not force and not due(data_dir):
        return {**status(data_dir), "changed": False, "counts": previous.get("counts")}
    own_client = client is None
    client = client or httpx.Client(timeout=httpx.Timeout(30, read=60), follow_redirects=False)
    try:
        validators = {}
        changed = force or not index_path(data_dir).is_file()
        for name in REQUIRED:
            url = f"{BASE_URL}{name}.csv.gz"
            response = client.head(url)
            response.raise_for_status()
            validators[name] = {
                "etag": response.headers.get("etag"),
                "last_modified": response.headers.get("last-modified"),
            }
            if (not any(validators[name].values())
                    or validators[name] != previous.get("validators", {}).get(name)):
                changed = True
        if changed:
            with tempfile.TemporaryDirectory(prefix="catalog-download-", dir=data_dir) as temporary:
                source = Path(temporary)
                for name in REQUIRED:
                    with client.stream("GET", f"{BASE_URL}{name}.csv.gz") as response:
                        response.raise_for_status()
                        path = source / f"{name}.csv.gz"
                        size = 0
                        with path.open("wb") as output:
                            for chunk in response.iter_bytes():
                                size += len(chunk)
                                if size > MAX_FILE_BYTES:
                                    raise ValueError(f"{name}: export exceeds size limit")
                                output.write(chunk)
                        if size == 0:
                            raise ValueError(f"{name}: empty export")
                counts = build_index(source, data_dir)
        else:
            counts = previous.get("counts")
        now = _now()
        next_state = {
            "last_checked": now.isoformat(),
            "last_synced": now.isoformat() if changed else previous.get("last_synced"),
            "next_check": (now + INTERVAL).isoformat(),
            "validators": validators,
            "counts": counts,
            "error": None,
        }
        _write_state(data_dir, next_state)
        return {**status(data_dir), "changed": changed, "counts": counts}
    except (httpx.HTTPError, OSError, ValueError) as exc:
        now = _now()
        _write_state(data_dir, {
            **previous,
            "last_checked": now.isoformat(),
            "next_check": (now + RETRY).isoformat(),
            "error": f"{type(exc).__name__}: {str(exc)[:160]}",
        })
        return {**status(data_dir), "changed": False}
    finally:
        if own_client:
            client.close()
