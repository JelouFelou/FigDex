"""Reviewed, directly displayed artwork for source catalog folders.

No image files are shipped or fetched by this module. The registry is keyed by
Rebrickable theme IDs so local folder renames do not change artwork.
"""

import json
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlparse

REGISTRY_PATH = Path(__file__).with_name("artwork_registry.json")
KINDS = {"banner", "key_art", "poster", "logo"}


@lru_cache(maxsize=1)
def load_artwork_registry() -> dict[int, dict]:
    raw = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError("Invalid artwork registry")
    result: dict[int, dict] = {}
    for item in raw:
        if not isinstance(item, dict):
            raise ValueError("Invalid artwork entry")
        folder_id = item.get("folder_id")
        image = urlparse(item.get("image_url", ""))
        source = urlparse(item.get("source_url", ""))
        lego_source = source.netloc == "www.lego.com" and image.netloc == "assets.lego.com"
        commons_source = (source.netloc == "commons.wikimedia.org"
                          and source.path.startswith("/wiki/File:")
                          and image.netloc == "upload.wikimedia.org"
                          and image.path.startswith("/wikipedia/commons/"))
        if (not isinstance(folder_id, int) or folder_id <= 0 or folder_id in result
                or item.get("kind") not in KINDS
                or image.scheme != "https" or source.scheme != "https"
                or not (lego_source or commons_source)
                or item.get("cache_allowed") is not True
                or item.get("cache_scope") != "memory_only"
                or (lego_source and item.get("use_basis") != "local personal display")
                or (commons_source and item.get("use_basis") not in {
                    "CC BY-SA 4.0", "PD textlogo",
                })
                or item.get("status") != "available"):
            raise ValueError(f"Invalid artwork entry for folder {folder_id}")
        result[folder_id] = item
    return result


def artwork_for(folder_id: int) -> dict | None:
    return load_artwork_registry().get(folder_id)
