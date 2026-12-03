import asyncio
import hashlib
import json
import time
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated
from uuid import UUID, uuid4

import httpx
from alembic import command
from alembic.config import Config
from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.config import Settings
from app.database import make_engine
from app.models import (
    CollectionItem,
    Favorite,
    Figure,
    Mutation,
    Preference,
    UndoAction,
    WishlistItem,
)
from app.providers.contracts import CatalogPage, ProviderError
from app.providers.rebrickable import RebrickableProvider
from app.schemas import (
    AddItem,
    Batch,
    CollectionCard,
    CollectionPage,
    DeleteBatch,
    DeletedBatch,
    ItemCreated,
    Origin,
    Preferences,
    Statistics,
    TransferResult,
    TransferUndone,
    UpdateBatch,
    WishlistCreate,
    WishlistEntry,
    WishlistTransfer,
    WishlistUpdate,
)


def create_app(
    settings: Settings | None = None, provider: RebrickableProvider | None = None
) -> FastAPI:
    settings = settings or Settings()
    engine = make_engine(settings.database_url)
    catalog_lock = asyncio.Lock()
    last_provider_call = 0.0

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        # Migration is explicit: startup must fail if the database is not ready.
        with engine.connect() as connection:
            if connection.scalar(text("SELECT version_num FROM alembic_version")) != "0005":
                raise RuntimeError("Run alembic upgrade head before starting FigDex")
        yield
        engine.dispose()

    app = FastAPI(title="FigDex", version="0.1.0", lifespan=lifespan)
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
        response.headers["Cache-Control"] = "no-store"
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

    @app.get("/api/v1/catalog/search", response_model=CatalogPage)
    async def catalog_search(
        q: str = Query(min_length=2, max_length=100), page: int = Query(default=1, ge=1, le=100)
    ):
        return await catalog_request(lambda live: live.search(q.strip(), page))

    @app.get("/api/v1/catalog/sets/{set_number}/figures", response_model=CatalogPage)
    async def catalog_set_figures(set_number: str, page: int = Query(default=1, ge=1, le=100)):
        return await catalog_request(lambda live: live.get_set_figures(set_number, page))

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
        page: int = Query(default=1, ge=1),
        page_size: int = Query(default=48, ge=1, le=100),
    ):
        grouped = (
            select(
                Figure.id.label("figure_id"),
                Figure.name,
                Figure.theme,
                CollectionItem.origin,
                func.sum(CollectionItem.quantity).label("quantity"),
                (func.count(Favorite.figure_id) > 0).label("favorite"),
            )
            .join(CollectionItem, CollectionItem.figure_id == Figure.id)
            .outerjoin(
                Favorite,
                (Favorite.figure_id == Figure.id) & (Favorite.origin == CollectionItem.origin),
            )
            .group_by(Figure.id, CollectionItem.origin)
        )
        if favorites_only:
            grouped = grouped.where(Favorite.figure_id.is_not(None))
        if q.strip():
            # Escape LIKE wildcards; this small initial search is not a full FTS implementation.
            grouped = grouped.where(Figure.name.icontains(q.strip(), autoescape=True))
        with Session(engine) as session:
            total = session.scalar(select(func.count()).select_from(grouped.subquery()))
            rows = session.execute(
                grouped.order_by(func.lower(Figure.name), Figure.id, CollectionItem.origin)
                .offset((page - 1) * page_size)
                .limit(page_size)
            ).mappings()
            return CollectionPage(
                items=[CollectionCard(**row) for row in rows],
                total=total,
                page=page,
                page_size=page_size,
            )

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
                select(WishlistItem, Figure.name)
                .join(Figure, WishlistItem.figure_id == Figure.id)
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
                )
                for item, name in rows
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
