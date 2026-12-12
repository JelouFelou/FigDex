import asyncio
import hashlib
import io
import json
import re
import time
from collections import OrderedDict
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Annotated, Literal
from urllib.parse import urlparse
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5
from xml.etree import ElementTree

import httpx
from alembic import command
from alembic.config import Config
from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import BaseModel, Field
from sqlalchemy import case, exists, func, select, text
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.artwork_registry import artwork_for
from app.catalog_hierarchy import ADDITIONAL_ROOT, CatalogHierarchyError, load_tree
from app.catalog_index import CatalogImportError, open_index
from app.catalog_index import figures as indexed_figures
from app.catalog_index import search as indexed_search
from app.catalog_index import themes as indexed_themes
from app.catalog_overrides import read_overrides, update_overrides
from app.catalog_sync import due as catalog_sync_due
from app.catalog_sync import status as catalog_sync_status
from app.catalog_sync import sync as sync_catalog_exports
from app.config import Settings
from app.database import make_engine
from app.media import MAX_UPLOAD_BYTES, media_path, persist_image, prepare_image
from app.models import (
    CollectionItem,
    Favorite,
    Figure,
    FigurePhoto,
    FigureSource,
    Mutation,
    OwnedSet,
    OwnedSetVariant,
    Preference,
    SetFigure,
    SetFigureAllocation,
    SetImportSession,
    SetVariantFigure,
    UndoAction,
    UserMedia,
    WishlistItem,
)
from app.providers.contracts import CatalogPage, ProviderError
from app.providers.rebrickable import RebrickableProvider, is_complete_series_bundle
from app.schemas import (
    AddItem,
    Batch,
    CatalogCollectionAdd,
    CatalogWishlistAdd,
    CollectionCard,
    CollectionPage,
    DeleteBatch,
    DeletedBatch,
    ItemCreated,
    Origin,
    Preferences,
    SetFigureImportCommit,
    SetFigureImportDecision,
    SetImportCommit,
    SetImportPreview,
    SetUpdate,
    SetVariantSelection,
    SetVariantSelectionList,
    Statistics,
    TransferResult,
    TransferUndone,
    UpdateBatch,
    UserPhotoResult,
    WishlistCreate,
    WishlistEntry,
    WishlistTransfer,
    WishlistUpdate,
)
from app.set_import import duplicate_numbers, parse_sets


class CatalogFolderPatch(BaseModel):
    name: str | None = Field(default=None, max_length=120)
    parent_id: int | None = None
    hidden: bool | None = None


class CatalogFolderCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    parent_id: int | None = None


class CatalogCoverMode(BaseModel):
    mode: Literal["default", "auto", "custom"]


class CatalogFigureClassification(BaseModel):
    theme_id: int | None = None
    character: str | None = Field(default=None, max_length=120)


def create_app(
    settings: Settings | None = None, provider: RebrickableProvider | None = None
) -> FastAPI:
    settings = settings or Settings()
    engine = make_engine(settings.database_url)
    catalog_lock = asyncio.Lock()
    catalog_sync_event = asyncio.Event()
    catalog_sync_running = False
    auto_reconcile_running = False
    auto_reconcile_error: str | None = None
    catalog_image_limit = asyncio.Semaphore(4)
    catalog_image_cache: OrderedDict[str, bytes] = OrderedDict()
    artwork_image_limit = asyncio.Semaphore(4)
    artwork_image_cache: OrderedDict[tuple[int, str], tuple[bytes, str]] = OrderedDict()
    last_provider_call = 0.0

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        # Migration is explicit: startup must fail if the database is not ready.
        with engine.connect() as connection:
            if connection.scalar(text("SELECT version_num FROM alembic_version")) != "0012":
                raise RuntimeError("Run alembic upgrade head before starting FigDex")
        sync_task = None
        index_task = None
        reconcile_task = asyncio.create_task(auto_reconcile_worker())
        if settings.rebrickable_api_key.get_secret_value() or provider is not None:
            sync_task = asyncio.create_task(sync_sets_worker())
        if settings.catalog_auto_sync:
            index_task = asyncio.create_task(catalog_index_worker())
        try:
            yield
        finally:
            if sync_task:
                sync_task.cancel()
                try:
                    await sync_task
                except asyncio.CancelledError:
                    pass
            if index_task:
                index_task.cancel()
                try:
                    await index_task
                except asyncio.CancelledError:
                    pass
            reconcile_task.cancel()
            try:
                await reconcile_task
            except asyncio.CancelledError:
                pass
        engine.dispose()

    app = FastAPI(title="FigDex", version="0.1.0", lifespan=lifespan)

    async def catalog_index_worker():
        nonlocal catalog_sync_running
        while True:
            if catalog_sync_due(settings.data_dir) or catalog_sync_event.is_set():
                force = catalog_sync_event.is_set()
                catalog_sync_event.clear()
                catalog_sync_running = True
                try:
                    await asyncio.to_thread(sync_catalog_exports, settings.data_dir, force=force)
                finally:
                    catalog_sync_running = False
            try:
                await asyncio.wait_for(catalog_sync_event.wait(), timeout=60)
            except TimeoutError:
                pass

    async def auto_reconcile_worker():
        nonlocal auto_reconcile_running, auto_reconcile_error
        while True:
            auto_reconcile_running = True
            try:
                await asyncio.to_thread(auto_reconcile_once)
                auto_reconcile_error = None
            except Exception as exc:
                auto_reconcile_error = type(exc).__name__
            finally:
                auto_reconcile_running = False
            await asyncio.sleep(10)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_hosts)

    @app.middleware("http")
    async def protect_local_api(request: Request, call_next):
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            origin = request.headers.get("origin")
            if (
                request.headers.get("x-figdex-request") != "1"
                or request.headers.get("sec-fetch-site") == "cross-site"
                or (origin is not None and origin not in settings.allowed_origins)
            ):
                return JSONResponse(
                    status_code=403,
                    content={"code": "request_rejected", "message": "Local request required"},
                )
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = (
            "private, max-age=86400" if request.url.path.startswith(
                "/api/v1/catalog/index/images/"
            ) else "no-store"
        )
        return response

    @app.exception_handler(HTTPException)
    async def http_error(_request, exc):
        return JSONResponse(
            status_code=exc.status_code,
            content={"code": exc.detail, "message": exc.detail},
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(_request, _exc):
        # Do not echo submitted notes, secrets or raw payloads into responses/logs.
        return JSONResponse(
            status_code=422,
            content={"code": "validation_error", "message": "Invalid request fields"},
        )

    @app.get("/api/v1/health")
    def health():
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return {"status": "ok", "app": "FigDex", "version": "0.1.0"}

    @app.get("/api/v1/catalog/index/status")
    def catalog_index_status():
        sync_state = {**catalog_sync_status(settings.data_dir), "syncing": catalog_sync_running}
        try:
            with open_index(settings.data_dir) as db:
                if db is None:
                    return {**sync_state, "figures": 0, "themes": 0}
                return {
                    **sync_state, "ready": True,
                    "figures": db.execute("SELECT COUNT(*) FROM figures").fetchone()[0],
                    "themes": db.execute("SELECT COUNT(*) FROM themes").fetchone()[0],
                }
        except CatalogImportError:
            return {**sync_state, "ready": False, "figures": 0, "themes": 0}

    @app.post("/api/v1/catalog/index/sync")
    def request_catalog_index_sync():
        if not settings.catalog_auto_sync:
            raise HTTPException(503, "catalog_sync_disabled")
        catalog_sync_event.set()
        return {"queued": True}

    def optimize_catalog_image(data: bytes) -> bytes:
        with Image.open(io.BytesIO(data)) as original:
            if original.width * original.height > 12_000_000:
                raise ValueError("image_dimensions_too_large")
            image = ImageOps.exif_transpose(original)
            image.thumbnail((900, 900))
            if image.mode not in {"RGB", "RGBA"}:
                image = image.convert("RGB")
            output = io.BytesIO()
            image.save(output, format="WEBP", quality=82, method=4)
            return output.getvalue()

    @app.get("/api/v1/catalog/index/images/{external_id}")
    async def catalog_index_image(external_id: str):
        if not external_id.startswith("fig-") or not external_id[4:].isdigit():
            raise HTTPException(404, "image_not_found")
        if external_id in catalog_image_cache:
            catalog_image_cache.move_to_end(external_id)
            return Response(catalog_image_cache[external_id], media_type="image/webp")
        with open_index(settings.data_dir) as db:
            row = db.execute(
                "SELECT image_url FROM figures WHERE fig_num=?", (external_id,)
            ).fetchone() if db else None
        if row is None or not row[0]:
            raise HTTPException(404, "image_not_found")
        async with catalog_image_limit:
            try:
                async with httpx.AsyncClient(timeout=20, follow_redirects=False) as client:
                    async with client.stream("GET", row[0]) as source:
                        source.raise_for_status()
                        if source.headers.get("content-type", "").split(";")[0] not in {
                            "image/jpeg", "image/png", "image/webp",
                        }:
                            raise ValueError("unsupported_image_type")
                        data = bytearray()
                        async for chunk in source.aiter_bytes():
                            data.extend(chunk)
                            if len(data) > 4_000_000:
                                raise ValueError("image_too_large")
                optimized = await run_in_threadpool(optimize_catalog_image, bytes(data))
            except (httpx.HTTPError, OSError, ValueError, UnidentifiedImageError) as exc:
                raise HTTPException(502, "catalog_image_unavailable") from exc
            catalog_image_cache[external_id] = optimized
            if len(catalog_image_cache) > 128:
                catalog_image_cache.popitem(last=False)
            return Response(optimized, media_type="image/webp")

    @app.get("/api/v1/catalog/artwork/{folder_id}")
    async def catalog_folder_artwork(
        folder_id: int, variant: Literal["primary", "logo"] = "primary",
    ):
        entry = artwork_for(folder_id)
        if entry and variant == "logo":
            entry = entry.get("fallback_logo")
        if entry is None:
            raise HTTPException(404, "artwork_not_found")
        cache_key = (folder_id, variant)
        cached = artwork_image_cache.get(cache_key)
        if cached is not None:
            artwork_image_cache.move_to_end(cache_key)
            data, mime = cached
        else:
            async with artwork_image_limit:
                try:
                    async with httpx.AsyncClient(
                        timeout=12, follow_redirects=False,
                        headers={"User-Agent": "FigDex-local-catalog/1.0"},
                    ) as client:
                        async with client.stream("GET", entry["image_url"]) as source:
                            source.raise_for_status()
                            mime = source.headers.get("content-type", "").split(";")[0]
                            suffix = urlparse(entry["image_url"]).path.lower()
                            expected = ("image/svg+xml" if suffix.endswith(".svg")
                                        else "image/webp" if suffix.endswith(".webp")
                                        else "image/jpeg" if suffix.endswith((".jpg", ".jpeg"))
                                        else "image/png")
                            expected = entry.get("media_type", expected)
                            if expected not in {"image/svg+xml", "image/png", "image/webp",
                                                "image/jpeg"}:
                                raise ValueError("artwork_type_invalid")
                            if mime != expected:
                                raise ValueError("artwork_type_invalid")
                            content = bytearray()
                            async for chunk in source.aiter_bytes():
                                content.extend(chunk)
                                if len(content) > 8_000_000:
                                    raise ValueError("artwork_too_large")
                    data = bytes(content)
                    if mime == "image/svg+xml":
                        # The official SVGs use currentColor, which resolves to black
                        # inside an <img>. Render that CSS token for our dark cards.
                        data = data.replace(b"currentColor", b"#fff")
                        root = ElementTree.fromstring(data)
                        if not root.tag.endswith("}svg") and root.tag != "svg":
                            raise ValueError("artwork_svg_invalid")
                        if any(node.tag.rsplit("}", 1)[-1].lower() in {
                            "script", "foreignObject", "image",
                        } for node in root.iter()):
                            raise ValueError("artwork_svg_unsafe")
                    else:
                        with Image.open(io.BytesIO(data)) as image:
                            expected_format = {"image/webp": "WEBP", "image/png": "PNG",
                                               "image/jpeg": "JPEG"}[mime]
                            if (image.format != expected_format or image.width < 50
                                    or image.height < 50):
                                raise ValueError("artwork_png_invalid")
                            image.verify()
                except (httpx.HTTPError, OSError, ValueError,
                        ElementTree.ParseError, UnidentifiedImageError) as exc:
                    raise HTTPException(502, "artwork_unavailable") from exc
                artwork_image_cache[cache_key] = (data, mime)
                while len(artwork_image_cache) > 32 or sum(
                        len(value[0]) for value in artwork_image_cache.values()) > 48_000_000:
                    artwork_image_cache.popitem(last=False)
        return Response(data, media_type=mime, headers={
            "Cache-Control": "private, max-age=3600",
            "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'",
            "X-Content-Type-Options": "nosniff",
        })

    @app.get("/api/v1/catalog/folders/{folder_id}/cover/fallback")
    def catalog_folder_cover_fallback(folder_id: int):
        tree = load_tree(settings.data_dir)
        if folder_id not in tree.themes:
            raise HTTPException(404, "folder_not_found")
        return {"cover_ids": tree.cover_ids(
            tree.figures_in(folder_id), tree.themes[folder_id]["auto_cover_ids"]
        )}

    def catalog_user_status() -> tuple[set[str], set[str], set[str]]:
        with Session(engine) as session:
            owned = session.execute(
                select(FigureSource.external_id, CollectionItem.origin)
                .join(CollectionItem, CollectionItem.figure_id == FigureSource.figure_id)
                .where(FigureSource.provider == "rebrickable", CollectionItem.quantity > 0)
            ).all()
            wished = set(session.scalars(
                select(FigureSource.external_id)
                .join(WishlistItem, WishlistItem.figure_id == FigureSource.figure_id)
                .where(FigureSource.provider == "rebrickable")
            ))
        original = {external_id for external_id, origin in owned if origin == "lego"}
        replica = {external_id for external_id, origin in owned if origin == "replica"}
        return original, replica, wished

    @app.get("/api/v1/catalog/tree")
    def catalog_tree(folder_id: int | None = Query(None),
                     all_themes: bool = False, show_hidden: bool = False):
        try:
            tree = load_tree(settings.data_dir)
            if folder_id is not None and folder_id not in tree.themes:
                raise HTTPException(404, "folder_not_found")
            original, replica, _wished = catalog_user_status()
            child_ids = tree.children[folder_id]
            children = [tree.summary(item, original, replica) for item in child_ids
                        if tree.figures_in(item) and
                        (show_hidden or not tree.themes[item]["hidden"])]
            owned_child_count = sum(bool(item["owned_original"] or item["owned_replica"])
                                    for item in children)
            if folder_id is None and not all_themes and not show_hidden:
                owned_children = [item for item in children if
                                  item["owned_original"] or item["owned_replica"] or
                                  not item["completion_goal"]]
                if owned_children:
                    children = owned_children
            if folder_id is None:
                children.sort(key=lambda item: (
                    not item["completion_goal"], item["name"].casefold(), item["id"]
                ))
            else:
                def child_order(item):
                    if folder_id is not None and tree.themes[folder_id]["name"] == "Ninjago":
                        from app.catalog_series import SERIES_BASE
                        if SERIES_BASE < item["id"] <= SERIES_BASE + 99:
                            order = tree.series_order.get(item["id"], item["year_from"] or 9998)
                            if item["id"] == SERIES_BASE + 99:
                                order = 9999
                            return (order, 0, item["id"] - SERIES_BASE, "", item["id"])
                    first_year = item["year_from"] if item["year_from"] is not None else 9999
                    numbered = re.match(r"^Series (\d+) Minifigures$", item["name"])
                    return (first_year, 0 if numbered else 1,
                            int(numbered.group(1)) if numbered else 0,
                            item["name"].casefold(), item["id"])
                children.sort(key=child_order)
            years, characters = tree.groups(folder_id, original, replica)
            current = tree.summary(folder_id, original, replica) if folder_id else None
            new_covers = {str(item["id"]): item["cover_ids"] for item in children
                          if item["cover_ids"] and not
                          tree.themes[item["id"]]["auto_cover_ids"]}
            if new_covers:
                def persist_covers(value):
                    for theme_key, ids in new_covers.items():
                        value["folders"].setdefault(theme_key, {}).setdefault(
                            "auto_cover_ids", ids
                        )
                update_overrides(settings.data_dir, persist_covers)
            return {
                "folder": current, "breadcrumbs": tree.path(folder_id),
                "children": children, "years": years,
                "characters": characters,
                "grouping": tree.grouping(folder_id),
                "total": len(tree.figures_in(folder_id)) if folder_id else len(tree.figures),
                "all_themes": all_themes, "owned_child_count": owned_child_count,
                "show_hidden": show_hidden,
                "hidden_child_count": sum(bool(tree.themes[item]["hidden"])
                                          for item in child_ids if tree.figures_in(item)),
            }
        except CatalogHierarchyError as exc:
            raise HTTPException(503, "catalog_tree_invalid") from exc

    @app.get("/api/v1/catalog/browse")
    def catalog_browse(
        folder_id: int | None = Query(None),
        year: int | None = Query(None, ge=1900, le=2200),
        character: str | None = Query(None, min_length=1, max_length=120),
        filter_by: Literal["all", "owned", "missing", "wishlist", "original", "replica"] = "all",
        sort: Literal["name", "year"] = "name",
        owned_first: bool = True,
        q: str = Query("", max_length=100),
        page: int = Query(1, ge=1), page_size: int = Query(48, ge=1, le=100),
    ):
        try:
            tree = load_tree(settings.data_dir)
            original, replica, wished = catalog_user_status()
            return tree.browse(
                folder_id, original=original, replica=replica, wishlist=wished,
                year=year, character=character, filter_by=filter_by,
                sort=sort, owned_first=owned_first, query=q,
                page=page, page_size=page_size,
            )
        except CatalogHierarchyError as exc:
            raise HTTPException(404, "folder_not_found") from exc

    @app.post("/api/v1/catalog/folders", status_code=201)
    def create_catalog_folder(payload: CatalogFolderCreate):
        tree = load_tree(settings.data_dir)
        if payload.parent_id is not None and payload.parent_id not in tree.themes:
            raise HTTPException(422, "folder_parent_invalid")
        if not payload.name.strip():
            raise HTTPException(422, "folder_name_invalid")
        def mutate(value):
            negative = [int(key) for key in value["folders"] if int(key) < 0]
            folder_id = min([0, *negative]) - 1
            value["folders"][str(folder_id)] = {
                "kind": "user", "name": payload.name.strip(),
                "parent_id": payload.parent_id,
            }
            return folder_id
        folder_id = update_overrides(settings.data_dir, mutate)
        return {"folder": load_tree(settings.data_dir).themes[folder_id]}

    @app.get("/api/v1/catalog/folders/options")
    def catalog_folder_options():
        tree = load_tree(settings.data_dir)
        return {"items": [
            {"id": theme_id, "label": " / ".join(
                item["name"] for item in tree.path(theme_id)
            )}
            for theme_id in sorted(
                (item for item in tree.themes if item != ADDITIONAL_ROOT),
                key=lambda item: (
                " / ".join(part["name"] for part in tree.path(item)).casefold(), item
                ),
            )
        ]}

    @app.delete("/api/v1/catalog/folders/{folder_id}")
    def delete_catalog_folder(folder_id: int):
        tree = load_tree(settings.data_dir)
        if folder_id >= 0 or folder_id == ADDITIONAL_ROOT or folder_id not in tree.themes:
            raise HTTPException(404, "folder_not_found")
        if tree.children[folder_id] or tree.direct[folder_id]:
            raise HTTPException(409, "folder_not_empty")
        update_overrides(settings.data_dir, lambda value: value["folders"].pop(
            str(folder_id), None
        ))
        return {"deleted": True}

    @app.patch("/api/v1/catalog/folders/{folder_id}")
    def update_catalog_folder(folder_id: int, payload: CatalogFolderPatch):
        tree = load_tree(settings.data_dir)
        if folder_id == ADDITIONAL_ROOT or folder_id not in tree.themes:
            raise HTTPException(404, "folder_not_found")
        if "parent_id" in payload.model_fields_set and payload.parent_id is not None:
            if payload.parent_id not in tree.themes:
                raise HTTPException(422, "folder_parent_invalid")
            if folder_id in {item["id"] for item in tree.path(payload.parent_id)}:
                raise HTTPException(422, "folder_cycle")
        if "name" in payload.model_fields_set and payload.name is not None:
            if not payload.name.strip():
                raise HTTPException(422, "folder_name_invalid")
        if folder_id < 0 and "name" in payload.model_fields_set and payload.name is None:
            raise HTTPException(422, "folder_name_invalid")
        def mutate(value):
            folder = value["folders"].setdefault(str(folder_id), {})
            if "name" in payload.model_fields_set:
                if payload.name is None:
                    folder.pop("name", None)
                else:
                    folder["name"] = payload.name.strip()
            if "parent_id" in payload.model_fields_set:
                folder["parent_id"] = payload.parent_id
            if "hidden" in payload.model_fields_set:
                if payload.hidden is None:
                    folder.pop("hidden", None)
                else:
                    folder["hidden"] = payload.hidden
        update_overrides(settings.data_dir, mutate)
        return {"folder": load_tree(settings.data_dir).themes[folder_id]}

    @app.delete("/api/v1/catalog/folders/{folder_id}/overrides")
    def reset_catalog_folder(folder_id: int):
        if folder_id < 0:
            raise HTTPException(422, "user_folder_has_no_source")
        if folder_id not in load_tree(settings.data_dir).themes:
            raise HTTPException(404, "folder_not_found")
        def mutate(value):
            folder = value["folders"].get(str(folder_id), {})
            for key in ("name", "parent_id", "hidden"):
                folder.pop(key, None)
            if not folder:
                value["folders"].pop(str(folder_id), None)
        update_overrides(settings.data_dir, mutate)
        return {"folder": load_tree(settings.data_dir).themes[folder_id]}

    @app.patch("/api/v1/catalog/figures/{external_id}/classification")
    def update_catalog_classification(external_id: str,
                                      payload: CatalogFigureClassification):
        tree = load_tree(settings.data_dir)
        if external_id not in tree.figures:
            raise HTTPException(404, "figure_not_found")
        if (payload.theme_id is not None and payload.theme_id not in tree.themes):
            raise HTTPException(422, "folder_not_found")
        if "character" in payload.model_fields_set and payload.character is not None:
            if not payload.character.strip():
                raise HTTPException(422, "character_invalid")
        def mutate(value):
            figure = value["figures"].setdefault(external_id, {})
            if "theme_id" in payload.model_fields_set:
                if payload.theme_id is None:
                    figure.pop("theme_id", None)
                else:
                    figure["theme_id"] = payload.theme_id
            if "character" in payload.model_fields_set:
                if payload.character is None:
                    figure.pop("character", None)
                else:
                    figure["character"] = payload.character.strip()
            if not figure:
                value["figures"].pop(external_id, None)
        update_overrides(settings.data_dir, mutate)
        return {"classification": read_overrides(settings.data_dir)["figures"].get(
            external_id, {}
        )}

    @app.get("/api/v1/catalog/figures/{external_id}/classification")
    def catalog_figure_classification(external_id: str):
        tree = load_tree(settings.data_dir)
        if external_id not in tree.figures:
            raise HTTPException(404, "figure_not_found")
        direct = [theme_id for theme_id, items in tree.direct.items()
                  if external_id in items]
        return {
            "override": tree.overrides["figures"].get(external_id, {}),
            "folders": [tree.path(theme_id) for theme_id in direct],
            "character": tree.characters.get(external_id),
        }

    @app.get("/api/v1/catalog/figures/{external_id}/details")
    def catalog_figure_details(external_id: str):
        with open_index(settings.data_dir) as db:
            if db is None:
                raise HTTPException(503, "catalog_index_missing")
            figure = db.execute(
                "SELECT fig_num, name, num_parts FROM figures WHERE fig_num = ?",
                (external_id,),
            ).fetchone()
            if figure is None:
                raise HTTPException(404, "figure_not_found")
            sets = db.execute(
                "SELECT s.set_num, s.name, s.year, fs.quantity "
                "FROM figure_sets fs JOIN sets s ON s.set_num = fs.set_num "
                "WHERE fs.fig_num = ? ORDER BY s.year, s.set_num",
                (external_id,),
            ).fetchall()
            return {
                "external_id": external_id, "name": figure["name"],
                "num_parts": figure["num_parts"],
                "first_year": min((row["year"] for row in sets), default=None),
                "sets": [dict(row) for row in sets],
            }

    @app.put("/api/v1/catalog/folders/{folder_id}/cover")
    async def upload_catalog_cover(folder_id: int, request: Request):
        if folder_id not in load_tree(settings.data_dir).themes:
            raise HTTPException(404, "folder_not_found")
        if request.headers.get("content-type", "").split(";")[0] not in {
            "image/jpeg", "image/png", "image/webp", "application/octet-stream",
        }:
            raise HTTPException(415, "image_format_invalid")
        chunks = []
        length = 0
        async for chunk in request.stream():
            length += len(chunk)
            if length > MAX_UPLOAD_BYTES:
                raise HTTPException(413, "image_size_invalid")
            chunks.append(chunk)
        data = b"".join(chunks)
        try:
            prepared = await run_in_threadpool(prepare_image, data)
        except ValueError as exc:
            raise HTTPException(415, str(exc)) from exc
        await run_in_threadpool(persist_image, settings.data_dir, prepared, data)
        def mutate(value):
            folder = value["folders"].setdefault(str(folder_id), {})
            folder["cover_hash"] = prepared.content_hash
            folder["cover_ext"] = prepared.original_ext
            folder["cover_mode"] = "custom"
        update_overrides(settings.data_dir, mutate)
        return {"cover_url": f"/api/v1/catalog/folders/{folder_id}/cover"}

    @app.get("/api/v1/catalog/folders/{folder_id}/cover")
    def get_catalog_cover(folder_id: int):
        folder = read_overrides(settings.data_dir)["folders"].get(str(folder_id), {})
        content_hash = folder.get("cover_hash")
        if not content_hash:
            raise HTTPException(404, "cover_not_found")
        path = media_path(settings.data_dir, content_hash, "512.webp")
        if not path.is_file():
            raise HTTPException(404, "cover_not_found")
        return FileResponse(path, media_type="image/webp")

    @app.delete("/api/v1/catalog/folders/{folder_id}/cover")
    def remove_catalog_cover(folder_id: int):
        if folder_id not in load_tree(settings.data_dir).themes:
            raise HTTPException(404, "folder_not_found")
        def mutate(value):
            folder = value["folders"].setdefault(str(folder_id), {})
            folder.pop("cover_hash", None)
            folder.pop("cover_ext", None)
            folder["cover_mode"] = "default"
        update_overrides(settings.data_dir, mutate)
        return {"cover_url": None}

    @app.put("/api/v1/catalog/folders/{folder_id}/cover/mode")
    def set_catalog_cover_mode(folder_id: int, payload: CatalogCoverMode):
        if folder_id not in load_tree(settings.data_dir).themes:
            raise HTTPException(404, "folder_not_found")
        if payload.mode == "custom" and not read_overrides(settings.data_dir)[
            "folders"
        ].get(str(folder_id), {}).get("cover_hash"):
            raise HTTPException(422, "cover_not_found")
        def mutate(value):
            folder = value["folders"].setdefault(str(folder_id), {})
            folder["cover_mode"] = payload.mode
        update_overrides(settings.data_dir, mutate)
        return {"cover_mode": payload.mode}

    @app.post("/api/v1/catalog/folders/{folder_id}/cover/regenerate")
    def regenerate_catalog_cover(folder_id: int):
        tree = load_tree(settings.data_dir)
        if folder_id not in tree.themes:
            raise HTTPException(404, "folder_not_found")
        ids = tree.cover_ids(tree.figures_in(folder_id))
        def mutate(value):
            value["folders"].setdefault(str(folder_id), {})["auto_cover_ids"] = ids
        update_overrides(settings.data_dir, mutate)
        return {"cover_ids": ids}

    @app.get("/api/v1/catalog/index/themes")
    def catalog_index_themes():
        with open_index(settings.data_dir) as db:
            if db is None:
                raise HTTPException(503, "catalog_index_missing")
            items = indexed_themes(db)
            with Session(engine) as session:
                owned = session.execute(
                    select(FigureSource.external_id, CollectionItem.origin)
                    .join(CollectionItem, CollectionItem.figure_id == FigureSource.figure_id)
                    .where(FigureSource.provider == "rebrickable", CollectionItem.quantity > 0)
                ).all()
            by_figure: dict[str, set[str]] = {}
            for external_id, origin in owned:
                by_figure.setdefault(external_id, set()).add(origin)
            by_theme: dict[int, dict[str, int]] = {}
            external_ids = list(by_figure)
            for offset in range(0, len(external_ids), 500):
                chunk = external_ids[offset:offset+500]
                placeholders = ",".join("?" for _ in chunk)
                theme_query = (
                    "SELECT theme_id, fig_num FROM figure_themes "
                    f"WHERE fig_num IN ({placeholders})"
                )
                for theme_id, external_id in db.execute(
                    theme_query, chunk,
                ):
                    counts = by_theme.setdefault(theme_id, {"original": 0, "replica": 0})
                    origins = by_figure[external_id]
                    if "lego" in origins:
                        counts["original"] += 1
                    elif "replica" in origins:
                        counts["replica"] += 1
            return {"items": [
                {**item, "owned_original": by_theme.get(item["id"], {}).get("original", 0),
                 "owned_replica": by_theme.get(item["id"], {}).get("replica", 0)}
                for item in items
            ]}

    @app.get("/api/v1/catalog/index/figures")
    def catalog_index_figures(
        page: int = Query(1, ge=1), page_size: int = Query(48, ge=1, le=100),
        theme_id: int | None = Query(None, ge=1),
    ):
        with open_index(settings.data_dir) as db:
            if db is None:
                raise HTTPException(503, "catalog_index_missing")
            result = indexed_figures(db, page, page_size, theme_id)
            return {**result, "items": [
                {"provider": "rebrickable", "external_id": item["fig_num"],
                 "name": item["name"], "image_url": (
                     f"/api/v1/catalog/index/images/{item['fig_num']}"
                     if item["image_url"] else None
                 ),
                 "num_parts": item["num_parts"]}
                for item in result["items"]
            ]}

    @app.get("/api/v1/catalog/index/search")
    def catalog_index_search(
        q: str = Query(min_length=1, max_length=100),
        page: int = Query(1, ge=1), page_size: int = Query(48, ge=1, le=100),
        theme_id: int | None = Query(None, ge=1),
    ):
        with open_index(settings.data_dir) as db:
            if db is None:
                raise HTTPException(503, "catalog_index_missing")
            result = indexed_search(db, q, page, page_size, theme_id)
            return {**result, "items": [
                {"provider": "rebrickable", "external_id": item["fig_num"],
                 "name": item["name"], "image_url": (
                     f"/api/v1/catalog/index/images/{item['fig_num']}"
                     if item["image_url"] else None
                 ),
                 "num_parts": item["num_parts"]}
                for item in result["items"]
            ]}

    @app.get("/api/v1/catalog/index/bookmarks")
    def catalog_index_bookmarks(
        q: str = Query("", max_length=100), page: int = Query(1, ge=1),
        page_size: int = Query(48, ge=1, le=100),
    ):
        with open_index(settings.data_dir) as db:
            if db is None:
                raise HTTPException(503, "catalog_index_missing")
            with Session(engine) as session:
                external_ids = list(dict.fromkeys(session.scalars(
                    select(FigureSource.external_id)
                    .join(WishlistItem, WishlistItem.figure_id == FigureSource.figure_id)
                    .where(FigureSource.provider == "rebrickable")
                ).all()))
            items = []
            tokens = re.findall(r"[^\W_]+", q.casefold(), flags=re.UNICODE)
            match = " AND ".join(f'"{token}"*' for token in tokens[:12])
            if q.strip() and not match:
                return {"items": [], "total": 0, "next_page": None}
            for offset in range(0, len(external_ids), 500):
                chunk = external_ids[offset:offset+500]
                placeholders = ",".join("?" for _ in chunk)
                query = "SELECT f.fig_num, f.name, f.image_url, f.num_parts FROM figures AS f "
                if match:
                    query += "JOIN figure_search ON figure_search.fig_num=f.fig_num "
                    query += "WHERE figure_search MATCH ? AND "
                    params = (match, *chunk)
                else:
                    query += "WHERE "
                    params = tuple(chunk)
                query += f"f.fig_num IN ({placeholders})"
                for row in db.execute(
                    query, params,
                ):
                    items.append({
                        "provider": "rebrickable", "external_id": row["fig_num"],
                        "name": row["name"], "num_parts": row["num_parts"],
                        "image_url": (
                            f"/api/v1/catalog/index/images/{row['fig_num']}"
                            if row["image_url"] else None
                        ),
                    })
            items.sort(key=lambda item: (item["name"].casefold(), item["external_id"]))
            total = len(items)
            return {"items": items[(page-1)*page_size:page*page_size], "total": total,
                    "next_page": page+1 if page*page_size < total else None}

    @app.put("/api/v1/catalog/bookmarks/{external_id}")
    def add_catalog_bookmark(external_id: str):
        with open_index(settings.data_dir) as db:
            row = db.execute(
                "SELECT name, image_url FROM figures WHERE fig_num=?", (external_id,)
            ).fetchone() if db else None
        if row is None:
            raise HTTPException(404, "figure_not_found")
        figure_id = str(uuid5(NAMESPACE_URL, f"figdex:rebrickable:{external_id}"))
        with Session(engine) as session, session.begin():
            if session.get(Figure, figure_id) is None:
                session.add(Figure(id=figure_id, name=row["name"]))
            if session.get(FigureSource, figure_id) is None:
                session.add(FigureSource(
                    figure_id=figure_id, provider="rebrickable",
                    external_id=external_id, image_url=row["image_url"],
                ))
            existing = session.scalar(select(WishlistItem.id).where(
                WishlistItem.figure_id == figure_id
            ))
            if existing is None:
                session.add(WishlistItem(
                    figure_id=figure_id, desired_origin=None,
                    quantity_remaining=1, priority=2,
                ))
        return {"wishlisted": True}

    @app.delete("/api/v1/catalog/bookmarks/{external_id}")
    def remove_catalog_bookmark(external_id: str):
        if not external_id.startswith("fig-") or not external_id[4:].isdigit():
            raise HTTPException(404, "figure_not_found")
        figure_id = str(uuid5(NAMESPACE_URL, f"figdex:rebrickable:{external_id}"))
        with Session(engine) as session, session.begin():
            for entry in session.scalars(select(WishlistItem).where(
                WishlistItem.figure_id == figure_id
            )):
                session.delete(entry)
        return {"wishlisted": False}

    def set_view(item: OwnedSet) -> dict:
        return {
            "id": item.id, "number": item.number, "canonical_number": item.canonical_number,
            "name": item.name, "quantity": item.quantity,
            "catalog_status": item.catalog_status, "version": item.version,
            "variant_candidates": (
                json.loads(item.variant_candidates) if item.variant_candidates else []
            ),
            "sync_error": item.sync_error, "sync_page": item.sync_page,
            "sync_queued": item.sync_after is not None,
        }

    def refresh_variant_group_status(session: Session, set_id: str):
        owned = session.get(OwnedSet, set_id)
        if not owned:
            return
        variants = session.scalars(select(OwnedSetVariant).where(
            OwnedSetVariant.owned_set_id == set_id
        )).all()
        if not variants:
            return
        if any(variant.catalog_status == "pending" for variant in variants):
            owned.catalog_status = "pending"
        elif any(variant.catalog_status == "failed" for variant in variants):
            owned.catalog_status = "failed"
        elif all(variant.catalog_status == "no_minifigs" for variant in variants):
            owned.catalog_status = "no_minifigs"
        else:
            owned.catalog_status = "ready"
        owned.sync_error = next(
            (variant.sync_error for variant in variants if variant.sync_error), None
        )

    @app.post("/api/v1/sets/import/preview")
    def preview_set_import(payload: SetImportPreview):
        try:
            rows = parse_sets(payload.kind, payload.content)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        duplicates = duplicate_numbers(rows)
        numbers = {row.number for row in rows if row.issue is None}
        with Session(engine) as session:
            existing = {
                item.number: item for item in session.scalars(
                    select(OwnedSet).where(OwnedSet.number.in_(numbers))
                )
            }
            absent_statement = select(OwnedSet).where(OwnedSet.number.not_in(numbers))
            absent_count = session.scalar(
                select(func.count()).select_from(absent_statement.subquery())
            ) or 0
            absent = session.scalars(absent_statement.order_by(OwnedSet.number).limit(100)).all()
        result = []
        for index, row in enumerate(rows):
            status = row.issue or (
                "duplicate" if row.number in duplicates else
                "existing" if row.number in existing else "new"
            )
            result.append({
                "index": index, "number": row.number, "name": row.name,
                "quantity": row.quantity, "status": status,
                "existing": set_view(existing[row.number]) if row.number in existing else None,
            })
        return {
            "rows": result, "total": len(rows),
            "counts": {status: sum(row["status"] == status for row in result)
                       for status in {row["status"] for row in result}},
            "absent_count": absent_count,
            "absent": [set_view(item) for item in absent],
        }

    @app.post("/api/v1/sets/import/commit")
    def commit_set_import(
        payload: SetImportCommit,
        idempotency_key: Annotated[str, Header(alias="Idempotency-Key")],
    ):
        try:
            UUID(idempotency_key)
        except ValueError as exc:
            raise HTTPException(422, "idempotency_key_invalid") from exc
        numbers = [item.number for item in payload.entries]
        if len(set(numbers)) != len(numbers):
            raise HTTPException(422, "duplicate_set_number")
        digest = hashlib.sha256(payload.model_dump_json().encode()).hexdigest()
        with Session(engine) as session, session.begin():
            previous = session.get(SetImportSession, idempotency_key)
            if previous:
                if previous.payload_hash != digest:
                    raise HTTPException(409, "idempotency_conflict")
                return {"added": previous.added, "updated": previous.updated, "kept": previous.kept}
            existing = {
                item.number: item for item in session.scalars(
                    select(OwnedSet).where(OwnedSet.number.in_(numbers))
                )
            }
            counts = {"added": 0, "updated": 0, "kept": 0}
            for entry in payload.entries:
                current = existing.get(entry.number)
                if entry.action == "add":
                    if current:
                        raise HTTPException(409, "set_already_owned")
                    session.add(OwnedSet(
                        number=entry.number, name=entry.name, quantity=entry.quantity,
                        catalog_status="pending" if "-" in entry.number else "unresolved",
                        sync_after=datetime.now(UTC).isoformat(),
                    ))
                    counts["added"] += 1
                elif entry.action == "keep":
                    if not current:
                        raise HTTPException(409, "set_not_owned")
                    counts["kept"] += 1
                else:
                    if not current:
                        raise HTTPException(409, "set_not_owned")
                    selections = session.scalars(select(OwnedSetVariant).where(
                        OwnedSetVariant.owned_set_id == current.id
                    )).all()
                    if len(selections) > 1 and entry.quantity != current.quantity:
                        raise HTTPException(409, "variant_quantities_required")
                    if len(selections) == 1:
                        selections[0].quantity = entry.quantity
                    current.quantity = entry.quantity
                    current.name = entry.name
                    current.version += 1
                    current.updated_at = datetime.now(UTC).isoformat()
                    counts["updated"] += 1
            session.add(SetImportSession(
                id=idempotency_key, source_kind=payload.kind, payload_hash=digest, **counts
            ))
        return counts

    @app.get("/api/v1/sets")
    def owned_sets(
        q: str = "", page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=100)
    ):
        with Session(engine) as session:
            statement = select(OwnedSet)
            if q.strip():
                pattern = f"%{q.strip()[:100]}%"
                statement = statement.where(
                    (OwnedSet.number.ilike(pattern)) | (OwnedSet.name.ilike(pattern))
                )
            total = session.scalar(select(func.count()).select_from(statement.subquery())) or 0
            items = session.scalars(statement.order_by(OwnedSet.number).offset(
                (page - 1) * page_size
            ).limit(page_size)).all()
            return {"items": [set_view(item) for item in items], "total": total,
                    "page": page, "page_size": page_size}

    @app.get("/api/v1/sets/sync/status")
    def sets_sync_status():
        with Session(engine) as session:
            rows = session.execute(
                select(OwnedSet.catalog_status, func.count()).group_by(OwnedSet.catalog_status)
            ).all()
            counts = {status: count for status, count in rows}
            queued = session.scalar(select(func.count()).select_from(OwnedSet).where(
                OwnedSet.sync_after.is_not(None)
            )) or 0
            queued += session.scalar(select(func.count()).select_from(OwnedSetVariant).where(
                OwnedSetVariant.sync_after.is_not(None)
            )) or 0
            return {"total": sum(counts.values()), "counts": counts, "queued": queued}

    @app.get("/api/v1/sets/sync/needs-choice")
    def sets_needing_choice():
        with Session(engine) as session:
            statement = select(OwnedSet).where(
                OwnedSet.variant_candidates.is_not(None),
                OwnedSet.catalog_status == "unresolved",
            )
            total = session.scalar(select(func.count()).select_from(statement.subquery())) or 0
            items = session.scalars(statement.order_by(OwnedSet.number).limit(100)).all()
            return {"total": total, "items": [set_view(item) for item in items]}

    @app.get("/api/v1/sets/{set_id}/variants")
    async def set_variant_details(set_id: str):
        with Session(engine) as session:
            owned = session.get(OwnedSet, set_id)
            if not owned:
                raise HTTPException(404, "set_not_found")
            candidates = json.loads(owned.variant_candidates) if owned.variant_candidates else []
            base_number = owned.number
        if not candidates:
            raise HTTPException(409, "set_variant_not_required")
        details: dict[str, dict] = {}
        for page_number in range(1, 11):
            rows, has_next = await catalog_request(
                lambda live, p=page_number: live.find_set_variant_details(base_number, p)
            )
            details.update({row["number"]: row for row in rows if row["number"] in candidates})
            if not has_next:
                break
        return {"items": [details[number] for number in candidates if number in details]}

    async def current_variant_numbers(base_number: str) -> set[str]:
        matches: set[str] = set()
        for page_number in range(1, 11):
            numbers, has_next = await catalog_request(
                lambda live, p=page_number: live.find_set_variants(base_number, p)
            )
            matches.update(numbers)
            if not has_next:
                return matches
        raise HTTPException(502, "set_match_incomplete")

    @app.post("/api/v1/sets/{set_id}/variant-options")
    async def restore_set_variant_options(set_id: str):
        with Session(engine) as session:
            owned = session.get(OwnedSet, set_id)
            if not owned:
                raise HTTPException(404, "set_not_found")
            if "-" in owned.number:
                raise HTTPException(409, "base_set_number_required")
            base_number = owned.number
        matches = await current_variant_numbers(base_number)
        if not matches:
            raise HTTPException(404, "set_not_found_in_catalog")
        with Session(engine) as session, session.begin():
            owned = session.get(OwnedSet, set_id)
            if not owned:
                raise HTTPException(404, "set_not_found")
            updated_candidates = json.dumps(sorted(matches))
            if owned.variant_candidates != updated_candidates:
                owned.variant_candidates = updated_candidates
                owned.version += 1
                owned.updated_at = datetime.now(UTC).isoformat()
            session.flush()
            return set_view(owned)

    @app.post("/api/v1/sets/sync/start")
    def start_set_sync():
        if provider is None and not settings.rebrickable_api_key.get_secret_value():
            raise HTTPException(503, "catalog_key_missing")
        queued = 0
        needs_choice = 0
        with Session(engine) as session, session.begin():
            items = session.scalars(select(OwnedSet).where(
                OwnedSet.catalog_status.not_in(("ready", "no_minifigs"))
            )).all()
            now = datetime.now(UTC).isoformat()
            for item in items:
                selections = session.scalars(select(OwnedSetVariant).where(
                    OwnedSetVariant.owned_set_id == item.id
                )).all()
                if selections:
                    for selection in selections:
                        if selection.catalog_status == "failed" and selection.sync_after is None:
                            selection.catalog_status = "pending"
                            selection.sync_error = None
                            selection.sync_attempts = 0
                            selection.sync_after = now
                            queued += 1
                    refresh_variant_group_status(session, item.id)
                    continue
                if item.variant_candidates:
                    needs_choice += 1
                    continue
                if item.sync_after is None:
                    item.sync_after = now
                    item.sync_attempts = 0
                    if item.catalog_status == "failed":
                        item.catalog_status = (
                            "pending" if item.canonical_number or "-" in item.number
                            else "unresolved"
                        )
                    queued += 1
        return {"queued": queued, "needs_choice": needs_choice}

    @app.get("/api/v1/sets/{set_id}/figures")
    def owned_set_figures(set_id: str, page: int = Query(1, ge=1)):
        with Session(engine) as session:
            owned = session.get(OwnedSet, set_id)
            if not owned:
                raise HTTPException(404, "set_not_found")
            variants = session.scalars(select(OwnedSetVariant).where(
                OwnedSetVariant.owned_set_id == set_id
            ).order_by(OwnedSetVariant.number)).all()
            entries: dict[str, dict] = {}
            if variants:
                quantities = {variant.number: variant.quantity for variant in variants}
                rows = session.scalars(select(SetVariantFigure).where(
                    SetVariantFigure.owned_set_id == set_id
                )).all()
                for row in rows:
                    entry = entries.setdefault(row.external_id, {
                        "external_id": row.external_id, "name": row.name,
                        "image_url": row.image_url, "per_set": 0,
                        "expected": 0, "variant_numbers": [],
                    })
                    entry["per_set"] += row.quantity
                    entry["expected"] += row.quantity * quantities[row.variant_number]
                    entry["variant_numbers"].append(row.variant_number)
            else:
                rows = session.scalars(select(SetFigure).where(
                    SetFigure.owned_set_id == set_id
                )).all()
                for row in rows:
                    entries[row.external_id] = {
                        "external_id": row.external_id, "name": row.name,
                        "image_url": row.image_url, "per_set": row.quantity,
                        "expected": row.quantity * owned.quantity,
                        "variant_numbers": (
                            [owned.canonical_number] if owned.canonical_number else []
                        ),
                    }
            total = len(entries)
            figures = [entries[key] for key in sorted(entries)][(page - 1) * 48:page * 48]
            ids = [row["external_id"] for row in figures]
            sources = dict(session.execute(select(
                FigureSource.external_id, FigureSource.figure_id
            ).where(FigureSource.provider == "rebrickable",
                    FigureSource.external_id.in_(ids))).all())
            figure_ids = list(sources.values())
            owned_counts: dict[str, dict[str, int]] = {}
            if figure_ids:
                for figure_id, origin, quantity in session.execute(select(
                    CollectionItem.figure_id, CollectionItem.origin,
                    func.sum(CollectionItem.quantity)
                ).where(CollectionItem.figure_id.in_(figure_ids)).group_by(
                    CollectionItem.figure_id, CollectionItem.origin
                )):
                    owned_counts.setdefault(figure_id, {})[origin] = quantity
            wishlist_ids = set(session.scalars(select(WishlistItem.figure_id).where(
                WishlistItem.figure_id.in_(figure_ids)
            )).all()) if figure_ids else set()
            return {
                "set": set_view(owned), "total": total, "page": page,
                "selected_variants": [{
                    "number": variant.number, "quantity": variant.quantity,
                    "catalog_status": variant.catalog_status,
                    "sync_error": variant.sync_error,
                } for variant in variants],
                "items": [{
                    **row,
                    "owned_lego": owned_counts.get(
                        sources.get(row["external_id"], ""), {}
                    ).get("lego", 0),
                    "owned_replica": owned_counts.get(
                        sources.get(row["external_id"], ""), {}
                    ).get("replica", 0),
                    "wishlist": sources.get(row["external_id"]) in wishlist_ids,
                    "verification": "unknown",
                } for row in figures],
            }

    def figure_import_snapshot(session: Session) -> dict:
        """Use only completed, locally cached set inventories. No provider calls."""
        sets = session.scalars(select(OwnedSet).where(
            OwnedSet.catalog_status == "ready"
        ).order_by(OwnedSet.number)).all()
        set_ids = [owned.id for owned in sets]
        variants = session.scalars(select(OwnedSetVariant).where(
            OwnedSetVariant.owned_set_id.in_(set_ids)
        )).all() if set_ids else []
        variants_by_set: dict[str, dict[str, int]] = {}
        for variant in variants:
            variants_by_set.setdefault(variant.owned_set_id, {})[variant.number] = variant.quantity
        variant_rows = session.scalars(select(SetVariantFigure).where(
            SetVariantFigure.owned_set_id.in_(set_ids)
        )).all() if set_ids else []
        base_rows = session.scalars(select(SetFigure).where(
            SetFigure.owned_set_id.in_(set_ids)
        )).all() if set_ids else []
        expected: dict[tuple[str, str], dict] = {}
        for owned in sets:
            selected = variants_by_set.get(owned.id)
            matching = (
                ((row.external_id, row.name, row.image_url,
                  row.quantity * selected[row.variant_number])
                 for row in variant_rows if row.owned_set_id == owned.id and selected
                 and row.variant_number in selected)
                if selected else
                ((row.external_id, row.name, row.image_url, row.quantity * owned.quantity)
                 for row in base_rows if row.owned_set_id == owned.id)
            )
            for external_id, name, image_url, quantity in matching:
                key = (owned.number, external_id)
                row = expected.setdefault(key, {
                    "set_number": owned.number, "set_name": owned.name,
                    "external_id": external_id, "name": name,
                    "image_url": image_url, "expected": 0,
                })
                row["expected"] += quantity

        allocations = session.scalars(select(SetFigureAllocation)).all()
        items = {item.id: item for item in session.scalars(select(CollectionItem).where(
            CollectionItem.origin == "lego"
        )).all()}
        linked_totals: dict[str, int] = {}
        imported: dict[tuple[str, str], int] = {}
        for allocation in allocations:
            key = (allocation.set_number, allocation.external_id)
            imported[key] = imported.get(key, 0) + allocation.quantity
            if allocation.collection_item_id not in items:
                continue
            item = items[allocation.collection_item_id]
            stable_id = str(uuid5(
                NAMESPACE_URL, f"figdex:rebrickable:{allocation.external_id}"
            ))
            if item.figure_id != stable_id:
                # Legacy/manual source mappings can use a different local UUID.
                source_id = session.scalar(select(FigureSource.figure_id).where(
                    FigureSource.provider == "rebrickable",
                    FigureSource.external_id == allocation.external_id
                ))
                if item.figure_id != source_id:
                    continue
            linked_totals[item.id] = linked_totals.get(item.id, 0) + allocation.quantity
        external_ids = {external_id for _, external_id in expected}
        sources = {source.external_id: source.figure_id for source in session.scalars(
            select(FigureSource).where(FigureSource.provider == "rebrickable",
                                       FigureSource.external_id.in_(external_ids))
        )} if external_ids else {}
        rows = []
        for key in sorted(expected):
            row = expected[key]
            already = imported.get(key, 0)
            remaining = max(0, row["expected"] - already)
            figure_id = sources.get(row["external_id"], str(uuid5(
                NAMESPACE_URL, f"figdex:rebrickable:{row['external_id']}"
            )))
            existing = [{
                "item_id": item.id,
                "available": item.quantity - linked_totals.get(item.id, 0),
            } for item in items.values() if item.figure_id == figure_id
                and item.quantity > linked_totals.get(item.id, 0)]
            rows.append({**row, "imported": already, "remaining": remaining,
                         "existing": sorted(existing, key=lambda value: value["item_id"])})
        unresolved = session.scalar(select(func.count()).select_from(OwnedSet).where(
            OwnedSet.catalog_status.in_(("unresolved", "pending", "failed"))
        )) or 0
        return {"rows": rows, "unresolved_sets": unresolved,
                "ready_sets": len(sets)}

    def figure_import_fingerprint(snapshot: dict) -> str:
        return hashlib.sha256(json.dumps(
            snapshot, sort_keys=True, ensure_ascii=False
        ).encode()).hexdigest()

    def hydrate_set_inventories(session: Session, db) -> int:
        """Complete unfinished owned sets from the local catalog without altering allocations."""
        hydrated = 0
        for owned in session.scalars(select(OwnedSet)).all():
            variants = session.scalars(select(OwnedSetVariant).where(
                OwnedSetVariant.owned_set_id == owned.id
            )).all()
            targets = variants if variants else [owned]
            for target in targets:
                existing_model = SetVariantFigure if variants else SetFigure
                conditions = [existing_model.owned_set_id == owned.id]
                if variants:
                    conditions.append(SetVariantFigure.variant_number == target.number)
                has_rows = session.scalar(select(func.count()).select_from(
                    existing_model
                ).where(*conditions)) or 0
                if target.catalog_status == "ready" and has_rows:
                    continue
                number = target.number if variants else (owned.canonical_number or owned.number)
                if not variants and "-" not in number:
                    choices = [row["set_num"] for row in db.execute(
                        "SELECT set_num, name FROM sets WHERE set_num LIKE ?",
                        (f"{number}-%",),
                    ) if not is_complete_series_bundle(row["name"])]
                    if len(choices) != 1:
                        continue
                    number = choices[0]
                    owned.canonical_number = number
                catalog_set = db.execute(
                    "SELECT name FROM sets WHERE set_num=?", (number,)
                ).fetchone()
                if catalog_set is None or is_complete_series_bundle(catalog_set["name"]):
                    continue
                catalog_rows = db.execute("""
                    SELECT fs.fig_num, f.name, f.image_url, fs.quantity
                    FROM figure_sets AS fs JOIN figures AS f ON f.fig_num=fs.fig_num
                    WHERE fs.set_num=?
                """, (number,)).fetchall()
                for old in session.scalars(select(existing_model).where(*conditions)).all():
                    session.delete(old)
                session.flush()
                for row in catalog_rows:
                    values = {
                        "owned_set_id": owned.id, "external_id": row["fig_num"],
                        "name": row["name"][:200], "image_url": row["image_url"],
                        "quantity": row["quantity"],
                    }
                    if variants:
                        values["variant_number"] = target.number
                    session.add(existing_model(**values))
                target.catalog_status = "ready" if catalog_rows else "no_minifigs"
                target.sync_error = None
                target.sync_after = None
                if not variants:
                    owned.catalog_synced_at = datetime.now(UTC).isoformat()
                hydrated += 1
            if variants:
                session.flush()
                refresh_variant_group_status(session, owned.id)
        session.flush()
        return hydrated

    def auto_reconcile_once() -> dict:
        """Use the same allocation ledger as reviewed imports, in one SQLite transaction."""
        with open_index(settings.data_dir) as db:
            if db is None:
                return {"hydrated_sets": 0, "added_copies": 0, "linked_copies": 0}
            with Session(engine) as session:
                session.execute(text("BEGIN IMMEDIATE"))
                hydrated = hydrate_set_inventories(session, db)
                snapshot = figure_import_snapshot(session)
                undone_auto: set[tuple[str, str]] = set()
                for record in session.scalars(select(Mutation)).all():
                    result = json.loads(record.response_json)
                    if result.get("kind") == "set_figure_auto_import" and result.get("undone"):
                        undone_auto.update(tuple(row) for row in result.get("auto_rows", []))
                unmapped_originals = {name.casefold() for name in session.scalars(
                    select(Figure.name).join(CollectionItem).where(
                        CollectionItem.origin == "lego",
                        ~exists(select(FigureSource.figure_id).where(
                            FigureSource.figure_id == Figure.id,
                            FigureSource.provider == "rebrickable",
                        )),
                    )
                )}
                availability = {candidate["item_id"]: candidate["available"]
                                for row in snapshot["rows"] for candidate in row["existing"]}
                rows: dict[tuple[str, str], dict] = {}
                decisions = {}
                for row in snapshot["rows"]:
                    key = (row["set_number"], row["external_id"])
                    if (not row["remaining"] or row["remaining"] > 10000
                            or key in undone_auto):
                        continue
                    candidates = [candidate for candidate in row["existing"]
                                  if availability[candidate["item_id"]] > 0]
                    if len(candidates) > 1:
                        continue
                    if candidates and availability[candidates[0]["item_id"]] < row["remaining"]:
                        continue
                    if not candidates and row["name"].casefold() in unmapped_originals:
                        continue
                    action = "link" if candidates else "add"
                    item_id = candidates[0]["item_id"] if candidates else None
                    if item_id:
                        availability[item_id] -= row["remaining"]
                    rows[key] = row
                    decisions[key] = SetFigureImportDecision(
                        set_number=key[0], external_id=key[1], action=action,
                        collection_item_id=item_id, quantity=row["remaining"],
                    )
                result = {"hydrated_sets": hydrated, "added_copies": 0,
                          "linked_copies": 0, "ambiguous_rows": sum(
                              row["remaining"] > 0 for row in snapshot["rows"]
                          ) - len(rows)}
                if rows:
                    key = uuid4()
                    removed_wishlist: list[dict] = []
                    counts = apply_figure_decisions(
                        session, rows, decisions, key, removed_wishlist
                    )
                    result.update(counts)
                    record = {
                        **counts, "kind": "set_figure_auto_import",
                        "auto_rows": [list(item) for item in rows],
                        "removed_wishlist": removed_wishlist,
                        "settled_sets": len({item[0] for item in rows}),
                        "undo_id": str(key),
                        "undo_expires_at": (datetime.now(UTC) + timedelta(minutes=5)).isoformat(),
                    }
                    session.add(Mutation(
                        key=str(key), request_hash=hashlib.sha256(
                            json.dumps(record, sort_keys=True).encode()
                        ).hexdigest(), response_json=json.dumps(record),
                    ))
                session.commit()
                return result

    @app.get("/api/v1/sets/figures/reconcile/status")
    def set_reconcile_status():
        with Session(engine) as session:
            results = [json.loads(row.response_json) for row in session.scalars(
                select(Mutation)
            )]
            latest = max((value for value in results if value.get("kind") ==
                          "set_figure_auto_import"),
                         key=lambda value: value["undo_expires_at"], default=None)
        return {"running": auto_reconcile_running, "error": auto_reconcile_error,
                "last": ({key: value for key, value in latest.items()
                          if key not in {"auto_rows", "removed_wishlist"}}
                         if latest else None)}

    @app.post("/api/v1/sets/figures/reconcile/run")
    def run_set_reconcile():
        return auto_reconcile_once()

    @app.get("/api/v1/sets/figures/import/preview")
    def preview_set_figure_import():
        with Session(engine) as session:
            snapshot = figure_import_snapshot(session)
            return {**snapshot, "fingerprint": figure_import_fingerprint(snapshot)}

    def preserve_and_clear_wishlist(session: Session, figure_id: str,
                                    removed: list[dict]) -> None:
        for entry in session.scalars(select(WishlistItem).where(
            WishlistItem.figure_id == figure_id
        )).all():
            if not any(value["id"] == entry.id for value in removed):
                removed.append({
                    "id": entry.id, "figure_id": entry.figure_id,
                    "desired_origin": entry.desired_origin,
                    "quantity_remaining": entry.quantity_remaining,
                    "priority": entry.priority,
                    "target_price_minor": entry.target_price_minor,
                    "notes": entry.notes, "created_at": entry.created_at,
                    "version": entry.version,
                })
            session.delete(entry)
        session.flush()

    def apply_figure_decisions(session: Session, rows: dict, decisions: dict,
                               idempotency_key: UUID,
                               removed_wishlist: list[dict]) -> dict:
        availability = {candidate["item_id"]: candidate["available"]
                        for row in rows.values() for candidate in row["existing"]}
        counts = {"added_copies": 0, "linked_copies": 0, "skipped_copies": 0}
        for key, row in rows.items():
            decision = decisions[key]
            quantity = decision.quantity if decision.quantity is not None else row["remaining"]
            if quantity > row["remaining"]:
                raise HTTPException(422, "set_import_quantity_invalid")
            if decision.action == "skip":
                if decision.collection_item_id is not None or decision.quantity is not None:
                    raise HTTPException(422, "set_import_decisions_invalid")
                counts["skipped_copies"] += row["remaining"]
                item_id = None
            elif decision.action == "link":
                item_id = decision.collection_item_id
                if item_id is None or item_id not in {
                    candidate["item_id"] for candidate in row["existing"]
                } or availability.get(item_id, 0) < quantity:
                    raise HTTPException(409, "set_import_link_unavailable")
                availability[item_id] -= quantity
                linked = session.get(CollectionItem, item_id)
                preserve_and_clear_wishlist(session, linked.figure_id, removed_wishlist)
                counts["linked_copies"] += quantity
            else:
                if decision.collection_item_id is not None or quantity > 10000:
                    raise HTTPException(422, "set_import_decisions_invalid")
                external_id = row["external_id"]
                source = session.scalar(select(FigureSource).where(
                    FigureSource.provider == "rebrickable",
                    FigureSource.external_id == external_id
                ))
                figure_id = source.figure_id if source else str(uuid5(
                    NAMESPACE_URL, f"figdex:rebrickable:{external_id}"
                ))
                if session.get(Figure, figure_id) is None:
                    session.add(Figure(id=figure_id, name=row["name"]))
                    session.flush()
                if source is None:
                    session.add(FigureSource(
                        figure_id=figure_id, provider="rebrickable",
                        external_id=external_id, image_url=row["image_url"],
                    ))
                elif row["image_url"] and not source.image_url:
                    source.image_url = row["image_url"]
                item = CollectionItem(
                    figure_id=figure_id, origin="lego", condition=decision.condition,
                    completeness=decision.completeness, quantity=quantity,
                    notes=f"LEGO set {row['set_number']}",
                )
                session.add(item)
                preserve_and_clear_wishlist(session, figure_id, removed_wishlist)
                session.flush()
                item_id = item.id
                counts["added_copies"] += quantity
            session.add(SetFigureAllocation(
                set_number=row["set_number"], external_id=row["external_id"],
                collection_item_id=item_id,
                quantity=row["remaining"] if decision.action == "skip" else quantity,
                action=decision.action, mutation_key=str(idempotency_key),
            ))
            if decision.action != "skip" and quantity < row["remaining"]:
                excluded = row["remaining"] - quantity
                session.add(SetFigureAllocation(
                    set_number=row["set_number"], external_id=row["external_id"],
                    collection_item_id=None, quantity=excluded, action="skip",
                    mutation_key=str(idempotency_key),
                ))
                counts["skipped_copies"] += excluded
        return counts

    @app.post("/api/v1/sets/figures/import/commit")
    def commit_set_figure_import(
        payload: SetFigureImportCommit,
        idempotency_key: Annotated[UUID, Header()],
    ):
        digest = hashlib.sha256(payload.model_dump_json().encode()).hexdigest()
        with Session(engine) as session:
            session.execute(text("BEGIN IMMEDIATE"))
            previous = session.get(Mutation, str(idempotency_key))
            if previous:
                if previous.request_hash != digest:
                    raise HTTPException(409, "idempotency_conflict")
                result = json.loads(previous.response_json)
                if result.get("undone"):
                    raise HTTPException(409, "set_import_undone")
                return {key: value for key, value in result.items()
                        if key != "removed_wishlist"}
            snapshot = figure_import_snapshot(session)
            if figure_import_fingerprint(snapshot) != payload.fingerprint:
                raise HTTPException(409, "set_import_preview_stale")
            rows = {(row["set_number"], row["external_id"]): row
                    for row in snapshot["rows"] if row["remaining"] > 0}
            decisions = {(row.set_number, row.external_id): row
                         for row in payload.decisions}
            if len(decisions) != len(payload.decisions) or decisions.keys() != rows.keys():
                raise HTTPException(422, "set_import_decisions_invalid")
            removed_wishlist: list[dict] = []
            counts = apply_figure_decisions(
                session, rows, decisions, idempotency_key, removed_wishlist
            )
            expiry = (datetime.now(UTC) + timedelta(minutes=5)).isoformat()
            result = {
                **counts, "kind": "set_figure_import",
                "undo_id": str(idempotency_key), "undo_expires_at": expiry,
            }
            session.add(Mutation(
                key=str(idempotency_key), request_hash=digest,
                response_json=json.dumps({**result, "removed_wishlist": removed_wishlist}),
            ))
            session.commit()
            return result

    @app.post("/api/v1/sets/figures/import/{import_id}/undo")
    def undo_set_figure_import(import_id: UUID):
        with Session(engine) as session:
            session.execute(text("BEGIN IMMEDIATE"))
            mutation = session.get(Mutation, str(import_id))
            if mutation is None:
                raise HTTPException(404, "set_import_not_found")
            result = json.loads(mutation.response_json)
            if result.get("kind") not in {"set_figure_import", "set_figure_auto_import"}:
                raise HTTPException(404, "set_import_not_found")
            if result.get("undone"):
                return {"undone": True}
            if result["undo_expires_at"] < datetime.now(UTC).isoformat():
                raise HTTPException(409, "undo_unavailable")
            allocations = session.scalars(select(SetFigureAllocation).where(
                SetFigureAllocation.mutation_key == str(import_id)
            )).all()
            added_items = []
            for allocation in allocations:
                if allocation.action != "add" or allocation.collection_item_id is None:
                    continue
                item = session.get(CollectionItem, allocation.collection_item_id)
                if item is None:
                    continue
                if (
                    item.version != 1 or item.quantity != allocation.quantity
                    or item.origin != "lego"
                    or item.notes != f"LEGO set {allocation.set_number}"
                    or item.purchase_price_minor is not None
                ):
                    raise HTTPException(409, "set_import_changed")
                other_allocations = session.scalars(select(SetFigureAllocation).where(
                    SetFigureAllocation.collection_item_id == item.id,
                    SetFigureAllocation.mutation_key != str(import_id),
                )).all()
                if other_allocations:
                    raise HTTPException(409, "set_import_changed")
                added_items.append(item)
            for allocation in allocations:
                session.delete(allocation)
            session.flush()
            for item in added_items:
                session.delete(item)
            session.flush()
            for item in added_items:
                remaining = session.scalar(select(func.count()).select_from(CollectionItem).where(
                    CollectionItem.figure_id == item.figure_id,
                    CollectionItem.origin == item.origin,
                )) or 0
                if remaining == 0:
                    favorite = session.get(Favorite, (item.figure_id, item.origin))
                    if favorite:
                        session.delete(favorite)
            for value in result.get("removed_wishlist", []):
                has_original = session.scalar(select(func.count()).select_from(
                    CollectionItem
                ).where(CollectionItem.figure_id == value["figure_id"],
                        CollectionItem.origin == "lego")) or 0
                has_wishlist = session.scalar(select(func.count()).select_from(
                    WishlistItem
                ).where(WishlistItem.figure_id == value["figure_id"])) or 0
                if not has_original and not has_wishlist:
                    session.add(WishlistItem(**value))
            mutation.response_json = json.dumps({**result, "undone": True})
            session.commit()
            return {"undone": True}

    @app.post("/api/v1/sets/{set_id}/variant")
    async def select_set_variant(set_id: str, payload: SetVariantSelection):
        with Session(engine) as session:
            owned = session.get(OwnedSet, set_id)
            if not owned:
                raise HTTPException(404, "set_not_found")
            if owned.version != payload.version:
                raise HTTPException(409, "version_conflict")
            base_number = owned.number
            candidates = json.loads(owned.variant_candidates) if owned.variant_candidates else []
            if payload.canonical_number not in candidates:
                raise HTTPException(422, "variant_not_in_candidates")
        valid_numbers = await current_variant_numbers(base_number)
        if payload.canonical_number not in valid_numbers:
            raise HTTPException(422, "variant_not_in_candidates")
        with Session(engine) as session, session.begin():
            owned = session.get(OwnedSet, set_id)
            if not owned:
                raise HTTPException(404, "set_not_found")
            if owned.version != payload.version:
                raise HTTPException(409, "version_conflict")
            candidates = json.loads(owned.variant_candidates) if owned.variant_candidates else []
            if payload.canonical_number not in candidates:
                raise HTTPException(422, "variant_not_in_candidates")
            owned.canonical_number = payload.canonical_number
            owned.catalog_status = "pending"
            owned.sync_error = None
            owned.sync_after = datetime.now(UTC).isoformat()
            owned.sync_page = 1
            owned.sync_attempts = 0
            owned.version += 1
            session.flush()
            return set_view(owned)

    @app.get("/api/v1/sets/{set_id}/selected-variants")
    def selected_set_variants(set_id: str):
        with Session(engine) as session:
            owned = session.get(OwnedSet, set_id)
            if not owned:
                raise HTTPException(404, "set_not_found")
            variants = session.scalars(select(OwnedSetVariant).where(
                OwnedSetVariant.owned_set_id == set_id
            ).order_by(OwnedSetVariant.number)).all()
            return {"items": [{
                "number": variant.number, "quantity": variant.quantity,
                "catalog_status": variant.catalog_status,
                "sync_error": variant.sync_error,
            } for variant in variants]}

    @app.put("/api/v1/sets/{set_id}/selected-variants")
    async def save_selected_set_variants(set_id: str, payload: SetVariantSelectionList):
        numbers = [variant.number for variant in payload.variants]
        if len(set(numbers)) != len(numbers):
            raise HTTPException(422, "duplicate_set_variant")
        total_quantity = sum(variant.quantity for variant in payload.variants)
        if total_quantity > 10000:
            raise HTTPException(422, "set_quantity_too_large")
        with Session(engine) as session:
            owned = session.get(OwnedSet, set_id)
            if not owned:
                raise HTTPException(404, "set_not_found")
            if owned.version != payload.version:
                raise HTTPException(409, "version_conflict")
            base_number = owned.number
            candidates = json.loads(owned.variant_candidates) if owned.variant_candidates else []
            if not candidates or any(number not in candidates for number in numbers):
                raise HTTPException(422, "variant_not_in_candidates")
        valid_numbers = await current_variant_numbers(base_number)
        if any(number not in valid_numbers for number in numbers):
            raise HTTPException(422, "variant_not_in_candidates")
        with Session(engine) as session, session.begin():
            owned = session.get(OwnedSet, set_id)
            if not owned:
                raise HTTPException(404, "set_not_found")
            if owned.version != payload.version:
                raise HTTPException(409, "version_conflict")
            candidates = json.loads(owned.variant_candidates) if owned.variant_candidates else []
            if not candidates or any(number not in candidates for number in numbers):
                raise HTTPException(422, "variant_not_in_candidates")
            for old_figure in session.scalars(select(SetFigure).where(
                SetFigure.owned_set_id == set_id
            )).all():
                session.delete(old_figure)
            existing = {
                variant.number: variant for variant in session.scalars(
                    select(OwnedSetVariant).where(OwnedSetVariant.owned_set_id == set_id)
                )
            }
            for number, variant in existing.items():
                if number not in numbers:
                    session.delete(variant)
            now = datetime.now(UTC).isoformat()
            for selected in payload.variants:
                if selected.number in existing:
                    existing[selected.number].quantity = selected.quantity
                else:
                    session.add(OwnedSetVariant(
                        owned_set_id=set_id, number=selected.number,
                        quantity=selected.quantity, catalog_status="pending",
                        sync_page=1, sync_attempts=0, sync_after=now,
                    ))
            owned.quantity = total_quantity
            owned.canonical_number = None
            owned.sync_after = None
            owned.sync_error = None
            owned.catalog_status = "pending"
            owned.version += 1
            owned.updated_at = now
            session.flush()
            refresh_variant_group_status(session, set_id)
            return set_view(owned)

    @app.post("/api/v1/sets/{set_id}/retry")
    def retry_set_sync(set_id: str):
        with Session(engine) as session, session.begin():
            owned = session.get(OwnedSet, set_id)
            if not owned:
                raise HTTPException(404, "set_not_found")
            if owned.catalog_status not in {"failed", "unresolved"}:
                raise HTTPException(409, "set_not_retryable")
            selections = session.scalars(select(OwnedSetVariant).where(
                OwnedSetVariant.owned_set_id == set_id
            )).all()
            if selections:
                for selection in selections:
                    if selection.catalog_status == "failed":
                        selection.catalog_status = "pending"
                        selection.sync_error = None
                        selection.sync_after = datetime.now(UTC).isoformat()
                        selection.sync_attempts = 0
                refresh_variant_group_status(session, set_id)
                return set_view(owned)
            owned.catalog_status = (
                "pending" if owned.canonical_number or "-" in owned.number else "unresolved"
            )
            owned.variant_candidates = None
            owned.sync_error = None
            owned.sync_after = datetime.now(UTC).isoformat()
            owned.sync_attempts = 0
            return set_view(owned)

    @app.patch("/api/v1/sets/{set_id}")
    def update_owned_set(set_id: str, payload: SetUpdate):
        with Session(engine) as session, session.begin():
            item = session.get(OwnedSet, set_id)
            if not item:
                raise HTTPException(404, "set_not_found")
            if item.version != payload.version:
                raise HTTPException(409, "version_conflict")
            selections = session.scalars(select(OwnedSetVariant).where(
                OwnedSetVariant.owned_set_id == set_id
            )).all()
            if len(selections) > 1 and payload.quantity != item.quantity:
                raise HTTPException(409, "variant_quantities_required")
            if len(selections) == 1:
                selections[0].quantity = payload.quantity
            item.name = payload.name
            item.quantity = payload.quantity
            item.version += 1
            item.updated_at = datetime.now(UTC).isoformat()
            session.flush()
            return set_view(item)

    @app.delete("/api/v1/sets/{set_id}")
    def delete_owned_set(set_id: str, version: int = Query(ge=1)):
        with Session(engine) as session, session.begin():
            item = session.get(OwnedSet, set_id)
            if not item:
                raise HTTPException(404, "set_not_found")
            if item.version != version:
                raise HTTPException(409, "version_conflict")
            session.delete(item)
            return {"deleted": True}

    @app.get("/api/v1/integrations")
    def integrations():
        return {
            "rebrickable": {
                "status": "blocked",
                "reason": "live_verification_pending",
                "configured": bool(settings.rebrickable_api_key.get_secret_value()),
            },
            "bricklink": {"status": "blocked", "reason": "credentials_and_licence_pending"},
        }

    async def catalog_request(operation):
        nonlocal last_provider_call
        if provider is None and not settings.rebrickable_api_key.get_secret_value():
            raise HTTPException(503, "catalog_key_missing")
        try:
            # One request per second across this single backend process; no background polling.
            async with catalog_lock:
                delay = 1.0 - (time.monotonic() - last_provider_call)
                if delay > 0:
                    await asyncio.sleep(delay)
                last_provider_call = time.monotonic()
                if provider is not None:
                    return await operation(provider)
                async with httpx.AsyncClient() as client:
                    live = RebrickableProvider(
                        client, settings.rebrickable_api_key.get_secret_value()
                    )
                    return await operation(live)
        except ProviderError as exc:
            status = {
                "rate_limited": 429,
                "authentication_failed": 503,
                "not_found": 404,
                "invalid_response": 502,
            }.get(exc.code, 503)
            raise HTTPException(
                status,
                exc.code,
                headers={
                    "Retry-After": exc.retry_after,
                }
                if exc.retry_after
                else None,
            ) from exc

    async def resolve_catalog_figure(external_id: str):
        with open_index(settings.data_dir) as db:
            if db is not None:
                row = db.execute(
                    "SELECT name, image_url FROM figures WHERE fig_num=?", (external_id,)
                ).fetchone()
                if row is not None:
                    return SimpleNamespace(
                        stable_source_id=str(uuid5(
                            NAMESPACE_URL, f"figdex:rebrickable:{external_id}"
                        )), name=row["name"], image_url=row["image_url"],
                    )
        return await catalog_request(lambda live: live.get_figure(external_id))

    def clear_bookmarks_for_original(session: Session, figure_id: str) -> None:
        for entry in session.scalars(select(WishlistItem).where(
            WishlistItem.figure_id == figure_id
        )):
            session.delete(entry)

    async def sync_one_set(set_id: str):
        with Session(engine) as session:
            owned = session.get(OwnedSet, set_id)
            if not owned:
                return
            number = owned.number
            canonical = owned.canonical_number
            page_number = owned.sync_page
        if not canonical and "-" not in number:
            matches: set[str] = set()
            for page_number_search in range(1, 11):
                candidates, has_next = await catalog_request(
                    lambda live, p=page_number_search: live.find_set_variants(number, p)
                )
                matches.update(candidates)
                if not has_next:
                    break
            else:
                raise HTTPException(502, "set_match_incomplete")
            with Session(engine) as session, session.begin():
                owned = session.get(OwnedSet, set_id)
                if not owned or owned.canonical_number:
                    return
                if len(matches) == 1:
                    owned.canonical_number = next(iter(matches))
                    owned.variant_candidates = None
                    owned.catalog_status = "pending"
                elif len(matches) > 1:
                    owned.variant_candidates = json.dumps(sorted(matches))
                    owned.catalog_status = "unresolved"
                    owned.sync_error = "multiple_set_variants"
                    owned.sync_after = None
                    return
                else:
                    owned.catalog_status = "failed"
                    owned.sync_error = "set_not_found"
                    owned.sync_after = None
                    return
                canonical = owned.canonical_number
        else:
            canonical = canonical or number
            if canonical != owned.canonical_number:
                with Session(engine) as session, session.begin():
                    current = session.get(OwnedSet, set_id)
                    if current:
                        current.canonical_number = canonical
        result = await catalog_request(
            lambda live: live.get_set_figures(canonical, page_number)
        )
        if result.total > 0 and not result.items:
            raise HTTPException(502, "incomplete_set_figures")
        with Session(engine) as session, session.begin():
            owned = session.get(OwnedSet, set_id)
            if not owned or owned.canonical_number != canonical:
                return
            for figure in result.items:
                session.merge(SetFigure(
                    owned_set_id=set_id, external_id=figure.external_id,
                    name=figure.name[:200], image_url=figure.image_url,
                    quantity=figure.quantity,
                ))
            owned.sync_page = result.next_page or page_number
            owned.sync_attempts = 0
            owned.sync_error = None
            owned.sync_after = (
                datetime.now(UTC).isoformat() if result.next_page else None
            )
            if result.next_page:
                owned.catalog_status = "pending"
            else:
                owned.catalog_status = "ready" if result.total else "no_minifigs"
                owned.catalog_synced_at = datetime.now(UTC).isoformat()

    async def sync_one_variant(set_id: str, variant_number: str):
        with Session(engine) as session:
            variant = session.get(OwnedSetVariant, (set_id, variant_number))
            if not variant:
                return
            page_number = variant.sync_page
        result = await catalog_request(
            lambda live: live.get_set_figures(variant_number, page_number)
        )
        if result.total > 0 and not result.items:
            raise HTTPException(502, "incomplete_set_figures")
        with Session(engine) as session, session.begin():
            variant = session.get(OwnedSetVariant, (set_id, variant_number))
            if not variant:
                return
            for figure in result.items:
                session.merge(SetVariantFigure(
                    owned_set_id=set_id, variant_number=variant_number,
                    external_id=figure.external_id, name=figure.name[:200],
                    image_url=figure.image_url, quantity=figure.quantity,
                ))
            variant.sync_page = result.next_page or page_number
            variant.sync_attempts = 0
            variant.sync_error = None
            variant.sync_after = (
                datetime.now(UTC).isoformat() if result.next_page else None
            )
            variant.catalog_status = (
                "pending" if result.next_page else
                "ready" if result.total else "no_minifigs"
            )
            session.flush()
            refresh_variant_group_status(session, set_id)

    async def sync_sets_worker():
        while True:
            now = datetime.now(UTC).isoformat()
            with Session(engine) as session:
                variant = session.scalar(select(OwnedSetVariant).where(
                    OwnedSetVariant.catalog_status.in_(("pending", "failed")),
                    OwnedSetVariant.sync_after.is_not(None),
                    OwnedSetVariant.sync_after <= now,
                ).order_by(OwnedSetVariant.owned_set_id, OwnedSetVariant.number).limit(1))
                variant_key = (
                    (variant.owned_set_id, variant.number) if variant else None
                )
                target_id = None
                if variant_key is None:
                    target = session.scalar(
                        select(OwnedSet).where(
                            ((OwnedSet.catalog_status == "pending")
                             & (OwnedSet.sync_after.is_not(None))
                             & (OwnedSet.sync_after <= now))
                            | ((OwnedSet.catalog_status == "unresolved")
                               & (OwnedSet.variant_candidates.is_(None))
                               & (OwnedSet.sync_after.is_not(None))
                               & (OwnedSet.sync_after <= now))
                            | ((OwnedSet.catalog_status == "failed")
                               & (OwnedSet.sync_after.is_not(None))
                               & (OwnedSet.sync_after <= now))
                        ).order_by(OwnedSet.updated_at, OwnedSet.id).limit(1)
                    )
                    target_id = target.id if target else None
            if not target_id and not variant_key:
                await asyncio.sleep(3)
                continue
            try:
                if variant_key:
                    await sync_one_variant(*variant_key)
                else:
                    await sync_one_set(target_id)
            except HTTPException as exc:
                retry_header = exc.headers.get("Retry-After") if exc.headers else None
                retry_seconds = 30
                if retry_header and retry_header.isdigit():
                    retry_seconds = min(3600, max(2, int(retry_header)))
                with Session(engine) as session, session.begin():
                    target = (
                        session.get(OwnedSetVariant, variant_key) if variant_key
                        else session.get(OwnedSet, target_id)
                    )
                    if target:
                        target.sync_attempts += 1
                        target.catalog_status = "failed"
                        target.sync_error = str(exc.detail)[:60]
                        if target.sync_attempts < 5 and exc.status_code != 404:
                            delay = max(retry_seconds, 2 ** target.sync_attempts)
                            target.sync_after = (
                                datetime.now(UTC) + timedelta(seconds=delay)
                            ).isoformat()
                        else:
                            target.sync_after = None
                        if variant_key:
                            session.flush()
                            refresh_variant_group_status(session, variant_key[0])
            except Exception:
                # Keep the worker alive, without logging private set numbers or secrets.
                with Session(engine) as session, session.begin():
                    target = (
                        session.get(OwnedSetVariant, variant_key) if variant_key
                        else session.get(OwnedSet, target_id)
                    )
                    if target:
                        target.catalog_status = "failed"
                        target.sync_error = "sync_unexpected_error"
                        target.sync_attempts += 1
                        target.sync_after = (
                            datetime.now(UTC) + timedelta(seconds=60)
                        ).isoformat() if target.sync_attempts < 5 else None
                        if variant_key:
                            session.flush()
                            refresh_variant_group_status(session, variant_key[0])
            await asyncio.sleep(0.1)

    @app.get("/api/v1/catalog/search", response_model=CatalogPage)
    async def catalog_search(
        q: str = Query(min_length=2, max_length=100), page: int = Query(default=1, ge=1, le=100)
    ):
        return await catalog_request(lambda live: live.search(q.strip(), page))

    @app.get("/api/v1/catalog/figures/{external_id}", response_model=CatalogPage)
    async def catalog_figure(external_id: str):
        figure = await catalog_request(lambda live: live.get_figure(external_id))
        return CatalogPage(items=[figure], total=1)

    @app.get("/api/v1/catalog/sets/{set_number}/figures", response_model=CatalogPage)
    async def catalog_set_figures(set_number: str, page: int = Query(default=1, ge=1, le=100)):
        return await catalog_request(lambda live: live.get_set_figures(set_number, page))

    @app.get("/api/v1/catalog/sets/{base_number}/variants")
    async def catalog_set_variants(base_number: str):
        if (
            not base_number.isascii()
            or not base_number.isdecimal()
            or not 2 <= len(base_number) <= 10
        ):
            raise HTTPException(422, "invalid_set_number")
        variants = []
        for page_number in range(1, 11):
            found, has_next = await catalog_request(
                lambda live, number=page_number: live.find_set_variant_details(base_number, number)
            )
            variants.extend(found)
            if not has_next:
                break
        return {"items": variants}

    @app.get("/api/v1/catalog/status")
    def catalog_status(ids: str = Query(max_length=1000)):
        external_ids = list(dict.fromkeys(ids.split(",")))
        if not 1 <= len(external_ids) <= 48 or any(
            not value.startswith("fig-") or not value[4:].isdigit() or len(value) > 40
            for value in external_ids
        ):
            raise HTTPException(422, "invalid_figure_ids")
        figure_ids = {
            external_id: str(uuid5(NAMESPACE_URL, f"figdex:rebrickable:{external_id}"))
            for external_id in external_ids
        }
        with Session(engine) as session:
            owned_rows = session.execute(
                select(CollectionItem.figure_id, CollectionItem.origin,
                       CollectionItem.condition, func.sum(CollectionItem.quantity))
                .where(CollectionItem.figure_id.in_(figure_ids.values()))
                .group_by(CollectionItem.figure_id, CollectionItem.origin,
                          CollectionItem.condition)
            ).all()
            wished = set(session.scalars(
                select(WishlistItem.figure_id)
                .where(WishlistItem.figure_id.in_(figure_ids.values()))
            ))
        counts = {figure_id: {"quantity": 0, "lego": 0, "replica": 0,
                               "third_party": 0, "damaged": 0,
                               "wishlist": figure_id in wished}
                  for figure_id in figure_ids.values()}
        for figure_id, origin, condition, quantity in owned_rows:
            counts[figure_id]["quantity"] += quantity
            counts[figure_id][origin] += quantity
            if condition == "damaged":
                counts[figure_id]["damaged"] += quantity
        return {external_id: counts[figure_id]
                for external_id, figure_id in figure_ids.items()}

    @app.post(
        "/api/v1/catalog/figures/{external_id}/collection",
        response_model=ItemCreated,
        status_code=201,
    )
    async def add_catalog_figure(
        external_id: str,
        payload: CatalogCollectionAdd,
        idempotency_key: Annotated[UUID, Header()],
    ):
        if not external_id.startswith("fig-") or not external_id[4:].isdigit():
            raise HTTPException(422, "invalid_figure_id")
        digest = hashlib.sha256(
            f"catalog:collection:{external_id}:{payload.model_dump_json()}".encode()
        ).hexdigest()
        with Session(engine) as session:
            previous = session.get(Mutation, str(idempotency_key))
            if previous:
                if previous.request_hash != digest:
                    raise HTTPException(409, "idempotency_conflict")
                return ItemCreated.model_validate_json(previous.response_json)
        catalog_figure = await resolve_catalog_figure(external_id)
        with Session(engine) as session:
            session.execute(text("BEGIN IMMEDIATE"))
            previous = session.get(Mutation, str(idempotency_key))
            if previous:
                if previous.request_hash != digest:
                    raise HTTPException(409, "idempotency_conflict")
                return ItemCreated.model_validate_json(previous.response_json)
            figure = session.get(Figure, catalog_figure.stable_source_id)
            if figure is None:
                figure = Figure(id=catalog_figure.stable_source_id, name=catalog_figure.name)
                session.add(figure)
            source = session.get(FigureSource, figure.id)
            if source is None:
                session.add(FigureSource(
                    figure_id=figure.id, provider="rebrickable",
                    external_id=external_id, image_url=catalog_figure.image_url,
                ))
            elif catalog_figure.image_url:
                source.image_url = catalog_figure.image_url
            item = CollectionItem(
                figure_id=figure.id,
                origin=payload.origin,
                condition=payload.condition,
                completeness=payload.completeness,
                quantity=payload.quantity,
                notes=payload.notes,
            )
            session.add(item)
            if payload.origin == "lego":
                clear_bookmarks_for_original(session, figure.id)
            session.flush()
            result = ItemCreated(item_id=item.id, figure_id=figure.id)
            session.add(Mutation(
                key=str(idempotency_key), request_hash=digest,
                response_json=result.model_dump_json(),
            ))
            session.commit()
            return result

    @app.post(
        "/api/v1/catalog/figures/{external_id}/wishlist",
        response_model=WishlistEntry,
        status_code=201,
    )
    async def wish_catalog_figure(
        external_id: str,
        payload: CatalogWishlistAdd,
        idempotency_key: Annotated[UUID, Header()],
    ):
        if not external_id.startswith("fig-") or not external_id[4:].isdigit():
            raise HTTPException(422, "invalid_figure_id")
        digest = hashlib.sha256(
            f"catalog:wishlist:{external_id}:{payload.model_dump_json()}".encode()
        ).hexdigest()
        with Session(engine) as session:
            previous = session.get(Mutation, str(idempotency_key))
            if previous:
                if previous.request_hash != digest:
                    raise HTTPException(409, "idempotency_conflict")
                return WishlistEntry.model_validate_json(previous.response_json)
        catalog_figure = await resolve_catalog_figure(external_id)
        with Session(engine) as session:
            session.execute(text("BEGIN IMMEDIATE"))
            previous = session.get(Mutation, str(idempotency_key))
            if previous:
                if previous.request_hash != digest:
                    raise HTTPException(409, "idempotency_conflict")
                return WishlistEntry.model_validate_json(previous.response_json)
            figure = session.get(Figure, catalog_figure.stable_source_id)
            if figure is None:
                figure = Figure(id=catalog_figure.stable_source_id, name=catalog_figure.name)
                session.add(figure)
            source = session.get(FigureSource, figure.id)
            if source is None:
                session.add(FigureSource(
                    figure_id=figure.id, provider="rebrickable",
                    external_id=external_id, image_url=catalog_figure.image_url,
                ))
            elif catalog_figure.image_url:
                source.image_url = catalog_figure.image_url
            entry = WishlistItem(
                figure_id=figure.id,
                desired_origin=payload.desired_origin,
                quantity_remaining=payload.quantity_remaining,
                priority=payload.priority,
                notes=payload.notes,
            )
            session.add(entry)
            session.flush()
            result = WishlistEntry(
                id=entry.id, figure_id=figure.id, name=figure.name,
                desired_origin=entry.desired_origin,
                quantity_remaining=entry.quantity_remaining,
                priority=entry.priority, target_price_minor=None, notes=entry.notes,
                version=entry.version,
            )
            session.add(Mutation(
                key=str(idempotency_key), request_hash=digest,
                response_json=result.model_dump_json(),
            ))
            session.commit()
            return result

    @app.get("/api/v1/settings", response_model=Preferences)
    def preferences():
        with Session(engine) as session:
            return Preferences(language=session.get(Preference, 1).language)

    @app.put("/api/v1/settings", response_model=Preferences)
    def save_preferences(payload: Preferences):
        with Session(engine) as session, session.begin():
            session.get(Preference, 1).language = payload.language
        return payload

    @app.get("/api/v1/statistics", response_model=Statistics)
    def statistics():
        with Session(engine) as session:
            copies, variants = session.execute(
                select(
                    func.coalesce(func.sum(CollectionItem.quantity), 0),
                    func.count(func.distinct(CollectionItem.figure_id)),
                )
            ).one()
            groups_query = select(CollectionItem.figure_id, CollectionItem.origin).group_by(
                CollectionItem.figure_id, CollectionItem.origin
            )
            groups = session.scalar(select(func.count()).select_from(groups_query.subquery()))
            return Statistics(
                copies=copies, variants=variants, groups=groups, duplicates=copies - groups
            )

    @app.get("/api/v1/collection", response_model=CollectionPage)
    def collection(
        q: str = Query(default="", max_length=200),
        favorites_only: bool = False,
        origin: Literal["lego", "replica", "third_party"] | None = None,
        theme: str = Query(default="", max_length=120),
        condition: Literal["new", "used", "damaged"] | None = None,
        completeness: Literal["complete", "incomplete", "unknown"] | None = None,
        sort: Literal["name", "quantity", "newest"] = "name",
        page: int = Query(default=1, ge=1),
        page_size: int = Query(default=48, ge=1, le=100),
    ):
        grouped = (
            select(
                Figure.id.label("figure_id"),
                Figure.name,
                Figure.theme,
                CollectionItem.origin,
                FigurePhoto.media_id.label("media_id"),
                FigureSource.image_url.label("catalog_image_url"),
                func.sum(CollectionItem.quantity).label("quantity"),
                func.max(CollectionItem.created_at).label("latest"),
                (func.count(Favorite.figure_id) > 0).label("favorite"),
            )
            .join(CollectionItem, CollectionItem.figure_id == Figure.id)
            .outerjoin(FigureSource, FigureSource.figure_id == Figure.id)
            .outerjoin(
                FigurePhoto,
                (FigurePhoto.figure_id == Figure.id)
                & (FigurePhoto.origin == CollectionItem.origin),
            )
            .outerjoin(
                Favorite,
                (Favorite.figure_id == Figure.id) & (Favorite.origin == CollectionItem.origin),
            )
            .group_by(
                Figure.id, CollectionItem.origin, FigurePhoto.media_id, FigureSource.image_url
            )
        )
        if favorites_only:
            grouped = grouped.where(Favorite.figure_id.is_not(None))
        if origin:
            grouped = grouped.where(CollectionItem.origin == origin)
        if theme:
            grouped = grouped.where(Figure.theme == theme)
        if condition:
            grouped = grouped.where(CollectionItem.condition == condition)
        if completeness:
            grouped = grouped.where(
                CollectionItem.completeness.is_(None) if completeness == "unknown"
                else CollectionItem.completeness == completeness
            )
        if q.strip():
            # Escape LIKE wildcards; this small initial search is not a full FTS implementation.
            grouped = grouped.where(Figure.name.icontains(q.strip(), autoescape=True))
        with Session(engine) as session:
            total = session.scalar(select(func.count()).select_from(grouped.subquery()))
            sorted_by = {
                "name": [func.lower(Figure.name)],
                "quantity": [func.sum(CollectionItem.quantity).desc(), func.lower(Figure.name)],
                "newest": [func.max(CollectionItem.created_at).desc(), func.lower(Figure.name)],
            }[sort]
            rows = session.execute(
                grouped.order_by(
                    func.count(Favorite.figure_id).desc(),
                    *sorted_by, Figure.id, CollectionItem.origin,
                )
                .offset((page - 1) * page_size)
                .limit(page_size)
            ).mappings()
            return CollectionPage(
                items=[
                    CollectionCard(
                        **{
                            key: value for key, value in row.items()
                            if key not in {"media_id", "catalog_image_url", "latest"}
                        },
                        image_url=(
                            f"/api/v1/media/{row['media_id']}/256"
                            if row["media_id"] else row["catalog_image_url"]
                        ),
                        image_is_reference=(
                            row["media_id"] is None
                            and row["catalog_image_url"] is not None
                            and row["origin"] != "lego"
                        ),
                    )
                    for row in rows
                ],
                total=total,
                page=page,
                page_size=page_size,
            )

    @app.get("/api/v1/collection/filters")
    def collection_filters():
        with Session(engine) as session:
            themes = session.scalars(
                select(Figure.theme).join(CollectionItem, CollectionItem.figure_id == Figure.id)
                .where(Figure.theme.is_not(None), Figure.theme != "")
                .distinct().order_by(Figure.theme)
            ).all()
            return {"themes": themes}

    @app.get("/api/v1/collection/variants")
    def collection_variants(
        q: str = Query(default="", max_length=200),
        favorites_only: bool = False,
        origin: Literal["lego", "replica", "third_party"] | None = None,
        theme: str = Query(default="", max_length=120),
        sort: Literal["name", "quantity"] = "name",
        page: int = Query(default=1, ge=1),
        page_size: int = Query(default=48, ge=1, le=100),
    ):
        """One card per variant, keeping all physical origins in its counts."""
        favorite = exists(select(Favorite.figure_id).where(
            Favorite.figure_id == Figure.id
        ))
        grouped = select(
            Figure.id.label("figure_id"), Figure.name, Figure.theme,
            func.sum(CollectionItem.quantity).label("quantity"),
            func.sum(case((CollectionItem.origin == "lego", CollectionItem.quantity), else_=0))
            .label("lego"),
            func.sum(case((CollectionItem.origin == "replica", CollectionItem.quantity), else_=0))
            .label("replica"),
            func.sum(case(
                (CollectionItem.origin == "third_party", CollectionItem.quantity), else_=0,
            ))
            .label("third_party"),
            func.sum(case(
                (CollectionItem.condition == "damaged", CollectionItem.quantity), else_=0,
            ))
            .label("damaged"),
            favorite.label("favorite"),
        ).join(CollectionItem, CollectionItem.figure_id == Figure.id).group_by(Figure.id)
        if q.strip():
            grouped = grouped.where(Figure.name.icontains(q.strip(), autoescape=True))
        if theme:
            grouped = grouped.where(Figure.theme == theme)
        if favorites_only:
            grouped = grouped.where(favorite)
        if origin:
            grouped = grouped.having(func.sum(case(
                (CollectionItem.origin == origin, CollectionItem.quantity), else_=0,
            )) > 0)
        grouped = grouped.subquery()
        order = [grouped.c.favorite.desc()]
        if sort == "quantity":
            order.append(grouped.c.quantity.desc())
        order.extend((func.lower(grouped.c.name), grouped.c.figure_id))
        with Session(engine) as session:
            total = session.scalar(select(func.count()).select_from(grouped)) or 0
            rows = session.execute(select(grouped).order_by(*order).offset(
                (page - 1) * page_size
            ).limit(page_size)).mappings().all()
            ids = [row["figure_id"] for row in rows]
            sources = {source.figure_id: source for source in session.scalars(
                select(FigureSource).where(FigureSource.figure_id.in_(ids))
            )} if ids else {}
            photos = {(photo.figure_id, photo.origin): photo.media_id for photo in session.scalars(
                select(FigurePhoto).where(FigurePhoto.figure_id.in_(ids))
            )} if ids else {}
            items = []
            for row in rows:
                figure_id = row["figure_id"]
                preferred = next((
                    photos[(figure_id, source)] for source in ("lego", "third_party", "replica")
                    if (figure_id, source) in photos
                ), None)
                items.append({
                    **dict(row),
                    "origin": (
                        "lego" if row["lego"] else "third_party"
                        if row["third_party"] else "replica"
                    ),
                    "image_url": (
                        f"/api/v1/media/{preferred}/256" if preferred else
                        f"/api/v1/catalog/index/images/{sources[figure_id].external_id}"
                        if figure_id in sources and sources[figure_id].provider == "rebrickable"
                        and sources[figure_id].image_url else
                        sources[figure_id].image_url if figure_id in sources else None
                    ),
                    "catalogued": figure_id in sources,
                    "image_is_reference": preferred is None and bool(
                        sources[figure_id].image_url if figure_id in sources else None
                    )
                    and not row["lego"],
                })
            return {"items": items, "total": total, "page": page, "page_size": page_size}

    @app.post("/api/v1/collection", response_model=ItemCreated, status_code=201)
    def add_item(payload: AddItem, idempotency_key: Annotated[UUID, Header()]):
        request_hash = hashlib.sha256(payload.model_dump_json().encode()).hexdigest()
        with Session(engine) as session:
            # Serialize local writers before inspecting the idempotency record.
            # The record and business mutation commit in the same transaction.
            session.execute(text("BEGIN IMMEDIATE"))
            mutation = session.get(Mutation, str(idempotency_key))
            if mutation:
                if mutation.request_hash != request_hash:
                    raise HTTPException(409, "idempotency_conflict")
                return ItemCreated.model_validate_json(mutation.response_json)
            if payload.figure_id:
                figure = session.get(Figure, payload.figure_id)
                if figure is None:
                    raise HTTPException(404, "figure_not_found")
            else:
                figure = Figure(name=payload.name, theme=payload.theme or None)
                session.add(figure)
                session.flush()
            item = CollectionItem(
                figure_id=figure.id,
                origin=payload.origin,
                condition=payload.condition,
                completeness=payload.completeness,
                quantity=payload.quantity,
                notes=payload.notes or None,
            )
            session.add(item)
            if payload.origin == "lego":
                clear_bookmarks_for_original(session, figure.id)
            session.flush()
            result = ItemCreated(item_id=item.id, figure_id=figure.id)
            session.add(
                Mutation(
                    key=str(idempotency_key),
                    request_hash=request_hash,
                    response_json=result.model_dump_json(),
                )
            )
            session.commit()
            return result

    @app.put(
        "/api/v1/collection/{figure_id}/{origin}/photo",
        response_model=UserPhotoResult,
    )
    async def upload_user_photo(figure_id: UUID, origin: Origin, request: Request):
        if request.headers.get("content-type", "").split(";")[0] not in {
            "image/jpeg", "image/png", "image/webp", "application/octet-stream"
        }:
            raise HTTPException(415, "image_format_invalid")
        with Session(engine) as session:
            owned = session.scalar(
                select(func.count()).select_from(CollectionItem).where(
                    CollectionItem.figure_id == str(figure_id), CollectionItem.origin == origin
                )
            )
            if not owned:
                raise HTTPException(404, "collection_group_not_found")
        chunks = []
        length = 0
        async for chunk in request.stream():
            length += len(chunk)
            if length > MAX_UPLOAD_BYTES:
                raise HTTPException(413, "image_size_invalid")
            chunks.append(chunk)
        data = b"".join(chunks)
        try:
            prepared = await run_in_threadpool(prepare_image, data)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        await run_in_threadpool(persist_image, settings.data_dir, prepared, data)
        with Session(engine) as session:
            session.execute(text("BEGIN IMMEDIATE"))
            owned = session.scalar(
                select(func.count()).select_from(CollectionItem).where(
                    CollectionItem.figure_id == str(figure_id), CollectionItem.origin == origin
                )
            )
            if not owned:
                raise HTTPException(409, "collection_group_changed")
            media = session.scalar(
                select(UserMedia).where(UserMedia.content_hash == prepared.content_hash)
            )
            if media is None:
                media = UserMedia(
                    content_hash=prepared.content_hash,
                    original_ext=prepared.original_ext,
                    width=prepared.width,
                    height=prepared.height,
                )
                session.add(media)
                session.flush()
            photo = session.get(FigurePhoto, (str(figure_id), origin))
            if photo is None:
                session.add(FigurePhoto(figure_id=str(figure_id), origin=origin, media_id=media.id))
            else:
                photo.media_id = media.id
            result = UserPhotoResult(
                media_id=media.id,
                image_url=f"/api/v1/media/{media.id}/256",
                width=media.width,
                height=media.height,
            )
            session.commit()
            return result

    @app.get("/api/v1/media/{media_id}/{size}")
    def get_user_photo(media_id: UUID, size: int):
        if size not in {256, 512}:
            raise HTTPException(404, "image_not_found")
        with Session(engine) as session:
            media = session.get(UserMedia, str(media_id))
            if media is None or session.scalar(
                select(func.count())
                .select_from(FigurePhoto)
                .where(FigurePhoto.media_id == media.id)
            ) == 0:
                raise HTTPException(404, "image_not_found")
            path = media_path(settings.data_dir, media.content_hash, f"{size}.webp")
        if not path.is_file():
            raise HTTPException(404, "image_not_found")
        return FileResponse(
            path,
            media_type="image/webp",
            headers={"Cache-Control": "private, max-age=31536000, immutable"},
        )

    @app.get("/api/v1/collection/{figure_id}/batches", response_model=list[Batch])
    def batches(figure_id: UUID):
        with Session(engine) as session:
            if session.get(Figure, str(figure_id)) is None:
                raise HTTPException(404, "figure_not_found")
            return [
                Batch.model_validate(item, from_attributes=True)
                for item in session.scalars(
                    select(CollectionItem)
                    .where(CollectionItem.figure_id == str(figure_id))
                    .order_by(CollectionItem.created_at, CollectionItem.id)
                )
            ]

    @app.patch("/api/v1/batches/{item_id}", response_model=Batch)
    def edit_batch(item_id: UUID, payload: UpdateBatch):
        with Session(engine) as session:
            session.execute(text("BEGIN IMMEDIATE"))
            item = session.get(CollectionItem, str(item_id))
            if item is None:
                raise HTTPException(404, "batch_not_found")
            if item.version != payload.version:
                raise HTTPException(409, "batch_changed")
            previous_origin = item.origin
            if payload.scope == "one" and item.quantity > 1:
                item.quantity -= 1
                item.version += 1
                item = CollectionItem(
                    figure_id=item.figure_id,
                    origin=item.origin,
                    condition=item.condition,
                    completeness=item.completeness,
                    quantity=1,
                    notes=item.notes,
                    purchase_price_minor=item.purchase_price_minor,
                    version=0,
                )
                session.add(item)
            item.origin = payload.origin
            item.condition = payload.condition
            item.completeness = payload.completeness
            item.quantity = payload.quantity if payload.scope == "batch" else 1
            item.notes = payload.notes
            if "purchase_price_minor" in payload.model_fields_set:
                item.purchase_price_minor = payload.purchase_price_minor
            item.version += 1
            if previous_origin != item.origin:
                session.flush()
                remaining = session.scalar(
                    select(func.count())
                    .select_from(CollectionItem)
                    .where(
                        CollectionItem.figure_id == item.figure_id,
                        CollectionItem.origin == previous_origin,
                    )
                )
                if remaining == 0:
                    old_favorite = session.get(Favorite, (item.figure_id, previous_origin))
                    if old_favorite is not None:
                        session.delete(old_favorite)
            session.commit()
            return Batch.model_validate(item, from_attributes=True)

    @app.post("/api/v1/batches/{item_id}/delete", response_model=DeletedBatch)
    def delete_batch(item_id: UUID, payload: DeleteBatch):
        with Session(engine) as session:
            session.execute(text("BEGIN IMMEDIATE"))
            item = session.get(CollectionItem, str(item_id))
            if item is None:
                raise HTTPException(404, "batch_not_found")
            if item.version != payload.version:
                raise HTTPException(409, "batch_changed")
            snapshot = {
                name: getattr(item, name)
                for name in (
                    "id",
                    "figure_id",
                    "origin",
                    "condition",
                    "completeness",
                    "quantity",
                    "notes",
                    "purchase_price_minor",
                    "created_at",
                    "version",
                )
            }
            if payload.scope == "one" and item.quantity > 1:
                item.quantity -= 1
                item.version += 1
                snapshot["quantity"] = 1
                snapshot["id"] = str(uuid4())
            else:
                session.delete(item)
                remaining = session.scalar(
                    select(func.count())
                    .select_from(CollectionItem)
                    .where(
                        CollectionItem.figure_id == item.figure_id,
                        CollectionItem.origin == item.origin,
                        CollectionItem.id != item.id,
                    )
                )
                favorite = session.get(Favorite, (item.figure_id, item.origin))
                snapshot["was_favorite"] = bool(favorite and remaining == 0)
                if favorite and remaining == 0:
                    session.delete(favorite)
            expiry = (datetime.now(UTC) + timedelta(minutes=5)).isoformat()
            action = UndoAction(
                item_id=snapshot["id"],
                payload_json=json.dumps(snapshot),
                expires_at=expiry,
            )
            session.add(action)
            session.commit()
            return DeletedBatch(undo_id=action.id, expires_at=expiry)

    @app.post("/api/v1/undo/{undo_id}", response_model=Batch)
    def undo_delete(undo_id: UUID):
        with Session(engine) as session:
            session.execute(text("BEGIN IMMEDIATE"))
            action = session.get(UndoAction, str(undo_id))
            if action is None:
                raise HTTPException(404, "undo_not_found")
            if action.used_at is not None or action.expires_at < datetime.now(UTC).isoformat():
                raise HTTPException(409, "undo_unavailable")
            data = json.loads(action.payload_json)
            if data.get("kind") == "wishlist_transfer":
                raise HTTPException(404, "undo_not_found")
            was_favorite = data.pop("was_favorite", False)
            if session.get(CollectionItem, data["id"]) is not None:
                raise HTTPException(409, "batch_changed")
            item = CollectionItem(**data)
            session.add(item)
            if was_favorite and session.get(Favorite, (item.figure_id, item.origin)) is None:
                session.add(Favorite(figure_id=item.figure_id, origin=item.origin))
            action.used_at = datetime.now(UTC).isoformat()
            session.commit()
            return Batch.model_validate(item, from_attributes=True)

    @app.put("/api/v1/favorites/{figure_id}")
    def set_variant_favorite(figure_id: UUID):
        with Session(engine) as session:
            session.execute(text("BEGIN IMMEDIATE"))
            origins = session.scalars(select(CollectionItem.origin).where(
                CollectionItem.figure_id == str(figure_id)
            ).distinct()).all()
            if not origins:
                raise HTTPException(404, "collection_variant_not_found")
            for origin in origins:
                if session.get(Favorite, (str(figure_id), origin)) is None:
                    session.add(Favorite(figure_id=str(figure_id), origin=origin))
            session.commit()
        return {"favorite": True}

    @app.delete("/api/v1/favorites/{figure_id}")
    def unset_variant_favorite(figure_id: UUID):
        with Session(engine) as session, session.begin():
            for favorite in session.scalars(select(Favorite).where(
                Favorite.figure_id == str(figure_id)
            )).all():
                session.delete(favorite)
        return {"favorite": False}

    @app.put("/api/v1/favorites/{figure_id}/{origin}")
    def set_favorite(figure_id: UUID, origin: Origin):
        with Session(engine) as session:
            session.execute(text("BEGIN IMMEDIATE"))
            owned = session.scalar(
                select(func.count())
                .select_from(CollectionItem)
                .where(
                    CollectionItem.figure_id == str(figure_id),
                    CollectionItem.origin == origin,
                )
            )
            if not owned:
                raise HTTPException(404, "collection_group_not_found")
            if session.get(Favorite, (str(figure_id), origin)) is None:
                session.add(Favorite(figure_id=str(figure_id), origin=origin))
            session.commit()
        return {"favorite": True}

    @app.delete("/api/v1/favorites/{figure_id}/{origin}")
    def unset_favorite(figure_id: UUID, origin: Origin):
        with Session(engine) as session, session.begin():
            favorite = session.get(Favorite, (str(figure_id), origin))
            if favorite is not None:
                session.delete(favorite)
        return {"favorite": False}

    @app.get("/api/v1/wishlist", response_model=list[WishlistEntry])
    def wishlist():
        with Session(engine) as session:
            rows = session.execute(
                select(WishlistItem, Figure.name, FigureSource.image_url)
                .join(Figure, WishlistItem.figure_id == Figure.id)
                .outerjoin(FigureSource, FigureSource.figure_id == Figure.id)
                .order_by(WishlistItem.created_at, WishlistItem.id)
            )
            return [
                WishlistEntry(
                    id=item.id,
                    figure_id=item.figure_id,
                    name=name,
                    desired_origin=item.desired_origin,
                    quantity_remaining=item.quantity_remaining,
                    priority=item.priority,
                    target_price_minor=item.target_price_minor,
                    notes=item.notes,
                    version=item.version,
                    image_url=image_url,
                )
                for item, name, image_url in rows
            ]

    @app.post("/api/v1/wishlist", response_model=WishlistEntry, status_code=201)
    def add_wishlist(payload: WishlistCreate, idempotency_key: Annotated[UUID, Header()]):
        digest = hashlib.sha256(
            ("wishlist:create:" + payload.model_dump_json()).encode()
        ).hexdigest()
        with Session(engine) as session:
            session.execute(text("BEGIN IMMEDIATE"))
            mutation = session.get(Mutation, str(idempotency_key))
            if mutation:
                if mutation.request_hash != digest:
                    raise HTTPException(409, "idempotency_conflict")
                return WishlistEntry.model_validate_json(mutation.response_json)
            if payload.figure_id:
                figure = session.get(Figure, payload.figure_id)
                if figure is None:
                    raise HTTPException(404, "figure_not_found")
            else:
                figure = Figure(name=payload.name)
                session.add(figure)
                session.flush()
            entry = WishlistItem(
                figure_id=figure.id,
                desired_origin=payload.desired_origin,
                quantity_remaining=payload.quantity_remaining,
                priority=payload.priority,
                target_price_minor=payload.target_price_minor,
                notes=payload.notes,
            )
            session.add(entry)
            session.flush()
            result = WishlistEntry(
                id=entry.id,
                figure_id=figure.id,
                name=figure.name,
                desired_origin=entry.desired_origin,
                quantity_remaining=entry.quantity_remaining,
                priority=entry.priority,
                target_price_minor=entry.target_price_minor,
                notes=entry.notes,
                version=entry.version,
            )
            session.add(
                Mutation(
                    key=str(idempotency_key),
                    request_hash=digest,
                    response_json=result.model_dump_json(),
                )
            )
            session.commit()
            return result

    @app.patch("/api/v1/wishlist/{entry_id}", response_model=WishlistEntry)
    def edit_wishlist(entry_id: UUID, payload: WishlistUpdate):
        with Session(engine) as session:
            session.execute(text("BEGIN IMMEDIATE"))
            entry = session.get(WishlistItem, str(entry_id))
            if entry is None:
                raise HTTPException(404, "wishlist_not_found")
            if entry.version != payload.version:
                raise HTTPException(409, "wishlist_changed")
            entry.desired_origin = payload.desired_origin
            entry.quantity_remaining = payload.quantity_remaining
            entry.priority = payload.priority
            entry.target_price_minor = payload.target_price_minor
            entry.notes = payload.notes or None
            entry.version += 1
            name = session.get(Figure, entry.figure_id).name
            result = WishlistEntry(
                id=entry.id,
                figure_id=entry.figure_id,
                name=name,
                desired_origin=entry.desired_origin,
                quantity_remaining=entry.quantity_remaining,
                priority=entry.priority,
                target_price_minor=entry.target_price_minor,
                notes=entry.notes,
                version=entry.version,
            )
            session.commit()
            return result

    @app.post("/api/v1/wishlist/{entry_id}/transfer", response_model=TransferResult)
    def transfer_wishlist(
        entry_id: UUID,
        payload: WishlistTransfer,
        idempotency_key: Annotated[UUID, Header()],
    ):
        digest = hashlib.sha256(
            (f"wishlist:transfer:{entry_id}:" + payload.model_dump_json()).encode()
        ).hexdigest()
        with Session(engine) as session:
            session.execute(text("BEGIN IMMEDIATE"))
            mutation = session.get(Mutation, str(idempotency_key))
            if mutation:
                if mutation.request_hash != digest:
                    raise HTTPException(409, "idempotency_conflict")
                return TransferResult.model_validate_json(mutation.response_json)
            entry = session.get(WishlistItem, str(entry_id))
            if entry is None:
                raise HTTPException(404, "wishlist_not_found")
            if entry.version != payload.version:
                raise HTTPException(409, "wishlist_changed")
            if payload.quantity > entry.quantity_remaining:
                raise HTTPException(422, "quantity_exceeds_wishlist")
            if (
                entry.desired_origin is not None
                and entry.desired_origin != payload.origin
                and not payload.confirm_origin_change
            ):
                raise HTTPException(409, "origin_confirmation_required")
            item = CollectionItem(
                figure_id=entry.figure_id,
                origin=payload.origin,
                condition=payload.condition,
                completeness=payload.completeness,
                quantity=payload.quantity,
                purchase_price_minor=payload.purchase_price_minor,
            )
            session.add(item)
            session.flush()
            previous = {
                name: getattr(entry, name)
                for name in (
                    "id",
                    "figure_id",
                    "desired_origin",
                    "quantity_remaining",
                    "priority",
                    "target_price_minor",
                    "notes",
                    "created_at",
                    "version",
                )
            }
            remaining = entry.quantity_remaining - payload.quantity
            if remaining:
                entry.quantity_remaining = remaining
                entry.version += 1
            else:
                session.delete(entry)
            expiry = (datetime.now(UTC) + timedelta(minutes=5)).isoformat()
            action = UndoAction(
                item_id=item.id,
                payload_json=json.dumps(
                    {
                        "kind": "wishlist_transfer",
                        "entry": previous,
                        "item_id": item.id,
                        "item_version": item.version,
                        "expected_entry_version": previous["version"] + 1 if remaining else None,
                    }
                ),
                expires_at=expiry,
            )
            session.add(action)
            session.flush()
            result = TransferResult(
                item_id=item.id,
                figure_id=item.figure_id,
                quantity_remaining=remaining,
                undo_id=action.id,
                expires_at=expiry,
            )
            session.add(
                Mutation(
                    key=str(idempotency_key),
                    request_hash=digest,
                    response_json=result.model_dump_json(),
                )
            )
            session.commit()
            return result

    @app.post("/api/v1/wishlist/transfers/{undo_id}/undo", response_model=TransferUndone)
    def undo_wishlist_transfer(undo_id: UUID):
        with Session(engine) as session:
            session.execute(text("BEGIN IMMEDIATE"))
            action = session.get(UndoAction, str(undo_id))
            if action is None:
                raise HTTPException(404, "undo_not_found")
            if action.used_at is not None or action.expires_at < datetime.now(UTC).isoformat():
                raise HTTPException(409, "undo_unavailable")
            data = json.loads(action.payload_json)
            if data.get("kind") != "wishlist_transfer":
                raise HTTPException(404, "undo_not_found")
            item = session.get(CollectionItem, data["item_id"])
            if item is None or item.version != data["item_version"]:
                raise HTTPException(409, "batch_changed")
            previous = data["entry"]
            entry = session.get(WishlistItem, previous["id"])
            expected_version = data["expected_entry_version"]
            if expected_version is None:
                if entry is not None:
                    raise HTTPException(409, "wishlist_changed")
                entry = WishlistItem(**{**previous, "version": previous["version"] + 1})
                session.add(entry)
            else:
                if entry is None or entry.version != expected_version:
                    raise HTTPException(409, "wishlist_changed")
                entry.quantity_remaining = previous["quantity_remaining"]
                entry.version += 1
            session.delete(item)
            remaining_owned = session.scalar(
                select(func.count())
                .select_from(CollectionItem)
                .where(
                    CollectionItem.figure_id == item.figure_id,
                    CollectionItem.origin == item.origin,
                    CollectionItem.id != item.id,
                )
            )
            if remaining_owned == 0:
                favorite = session.get(Favorite, (item.figure_id, item.origin))
                if favorite is not None:
                    session.delete(favorite)
            action.used_at = datetime.now(UTC).isoformat()
            result = TransferUndone(
                wishlist_id=entry.id,
                figure_id=entry.figure_id,
                quantity_remaining=entry.quantity_remaining,
            )
            session.commit()
            return result

    @app.delete("/api/v1/wishlist/{entry_id}")
    def remove_wishlist(entry_id: UUID, version: int = Query(ge=1)):
        with Session(engine) as session:
            session.execute(text("BEGIN IMMEDIATE"))
            entry = session.get(WishlistItem, str(entry_id))
            if entry is None:
                raise HTTPException(404, "wishlist_not_found")
            if entry.version != version:
                raise HTTPException(409, "wishlist_changed")
            session.delete(entry)
            session.commit()
        return {"deleted": True}

    return app


app = create_app()


def migrate():
    """Use from the project backend directory: uv run python -m app.main."""
    command.upgrade(Config(str(Path(__file__).resolve().parents[1] / "alembic.ini")), "head")


if __name__ == "__main__":
    migrate()
