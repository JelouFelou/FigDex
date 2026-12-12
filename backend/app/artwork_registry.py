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
    entries = [(item, False) for item in raw]
    for item in raw:
        if isinstance(item, dict) and item.get("fallback_logo"):
            fallback = item["fallback_logo"]
            if (not isinstance(fallback, dict) or fallback.get("kind") != "logo"
                    or fallback.get("folder_id") != item.get("folder_id")):
                raise ValueError("Invalid fallback logo")
            entries.append((fallback, True))
    for item, is_fallback in entries:
        if not isinstance(item, dict):
            raise ValueError("Invalid artwork entry")
        folder_id = item.get("folder_id")
        image = urlparse(item.get("image_url", ""))
        source = urlparse(item.get("source_url", ""))
        lego_source = source.netloc == "www.lego.com" and (
            image.netloc == "assets.lego.com" or image.netloc == "www.lego.com"
            and image.path.startswith("/cdn/"))
        archive_source = (
            source.netloc == "brickset.com" and
            source.path.startswith(("/library/wallpaper", "/article/", "/sets/")) and
            image.netloc == "images.brickset.com" and
            image.path.startswith(("/library/wallpaper", "/news/", "/sets/images/"))
        ) or (source.netloc == "www.llpromobricks.com" and source.path == "/cmf-inserts"
              and image.netloc == "static.wixstatic.com" and image.path.startswith("/media/"))
        archive_source = archive_source or (
            source.netloc == "dashbrick.com.au" and source.path.startswith("/products/")
            and image.netloc == "dashbrick.com.au" and image.path.startswith("/cdn/shop/files/")
        )
        commons_source = (source.netloc == "commons.wikimedia.org"
                          and source.path.startswith("/wiki/File:")
                          and image.netloc == "upload.wikimedia.org"
                          and image.path.startswith("/wikipedia/commons/"))
        if (not isinstance(folder_id, int) or folder_id <= 0
                or folder_id in result and not is_fallback
                or item.get("kind") not in KINDS
                or image.scheme != "https" or source.scheme != "https"
                or not (lego_source or commons_source or archive_source)
                or item.get("cache_allowed") is not True
                or item.get("cache_scope") != "memory_only"
                or (lego_source and item.get("use_basis") != "local personal display")
                or (archive_source and (item.get("use_basis") != "LEGO Fair Play reference"
                    or item.get("rights_url") != "https://www.lego.com/en-us/legal/notices-and-policies/fair-play"
                    or not item.get("rights_note")))
                or (commons_source and item.get("use_basis") not in {
                    "CC BY-SA 4.0", "PD textlogo",
                })
                or item.get("status") != "available"):
            raise ValueError(f"Invalid artwork entry for folder {folder_id}")
        if not is_fallback:
            result[folder_id] = item
    return result


def artwork_for(folder_id: int) -> dict | None:
    return load_artwork_registry().get(folder_id)
