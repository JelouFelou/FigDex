"""Local user media only. Catalogue images have a separate rights gate."""

import hashlib
import os
import warnings
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from uuid import uuid4

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_IMAGE_PIXELS = 25_000_000
FORMATS = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp"}
Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS


@dataclass(frozen=True)
class PreparedImage:
    content_hash: str
    original_ext: str
    width: int
    height: int
    preview_256: bytes
    preview_512: bytes


def prepare_image(data: bytes) -> PreparedImage:
    if not data or len(data) > MAX_UPLOAD_BYTES:
        raise ValueError("image_size_invalid")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(data)) as check:
                image_format = check.format
                if image_format not in FORMATS or getattr(check, "n_frames", 1) != 1:
                    raise ValueError("image_format_invalid")
                if check.width * check.height > MAX_IMAGE_PIXELS:
                    raise ValueError("image_pixels_exceeded")
                check.verify()
            with Image.open(BytesIO(data)) as source:
                source.load()
                upright = ImageOps.exif_transpose(source)
                if upright.width * upright.height > MAX_IMAGE_PIXELS:
                    raise ValueError("image_pixels_exceeded")
                has_alpha = "A" in upright.getbands() or "transparency" in upright.info
                mode = "RGBA" if has_alpha else "RGB"
                image = upright.convert(mode)
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError,
            Image.DecompressionBombWarning) as exc:
        raise ValueError("image_format_invalid") from exc

    def preview(max_size: int) -> bytes:
        resized = image.copy()
        resized.thumbnail((max_size, max_size), Image.Resampling.LANCZOS)
        output = BytesIO()
        resized.save(output, format="WEBP", quality=82, method=5)
        return output.getvalue()

    return PreparedImage(
        content_hash=hashlib.sha256(data).hexdigest(),
        original_ext=FORMATS[image_format],
        width=image.width,
        height=image.height,
        preview_256=preview(256),
        preview_512=preview(512),
    )


def media_path(root: Path, content_hash: str, suffix: str) -> Path:
    if len(content_hash) != 64 or any(c not in "0123456789abcdef" for c in content_hash):
        raise ValueError("invalid_media_hash")
    if suffix not in {"jpg", "png", "webp", "256.webp", "512.webp"}:
        raise ValueError("invalid_media_variant")
    return root / "user-media" / content_hash[:2] / f"{content_hash}.{suffix}"


def _write_once(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + f".{uuid4().hex}.tmp")
    try:
        with temporary.open("xb") as output:
            output.write(data)
            output.flush()
            os.fsync(output.fileno())
        if not path.exists():
            os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def persist_image(root: Path, prepared: PreparedImage, original: bytes) -> None:
    _write_once(media_path(root, prepared.content_hash, prepared.original_ext), original)
    _write_once(media_path(root, prepared.content_hash, "256.webp"), prepared.preview_256)
    _write_once(media_path(root, prepared.content_hash, "512.webp"), prepared.preview_512)
