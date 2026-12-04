from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def identifier() -> str:
    return str(uuid4())


def utc_now() -> str:
    return datetime.now(UTC).isoformat()


class Base(DeclarativeBase):
    pass


class Figure(Base):
    __tablename__ = "minifigures"
    __table_args__ = (CheckConstraint("length(trim(name)) > 0", name="figure_name_required"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=identifier)
    name: Mapped[str] = mapped_column(String(200))
    theme: Mapped[str | None] = mapped_column(String(120))
    created_at: Mapped[str] = mapped_column(String, default=utc_now)


class FigureSource(Base):
    __tablename__ = "figure_sources"
    __table_args__ = (UniqueConstraint("provider", "external_id"),)

    figure_id: Mapped[str] = mapped_column(ForeignKey("minifigures.id"), primary_key=True)
    provider: Mapped[str] = mapped_column(String(30))
    external_id: Mapped[str] = mapped_column(String(50))
    image_url: Mapped[str | None] = mapped_column(String(500))


class OwnedSet(Base):
    __tablename__ = "owned_sets"
    __table_args__ = (
        UniqueConstraint("number"),
        CheckConstraint("quantity > 0", name="positive_owned_set_quantity"),
        CheckConstraint(
            "catalog_status IN ('unresolved','pending','ready','no_minifigs','failed')",
            name="valid_owned_set_status",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=identifier)
    number: Mapped[str] = mapped_column(String(15))
    canonical_number: Mapped[str | None] = mapped_column(String(15), index=True)
    variant_candidates: Mapped[str | None] = mapped_column(Text)
    name: Mapped[str | None] = mapped_column(String(200))
    quantity: Mapped[int]
    catalog_status: Mapped[str] = mapped_column(String(20))
    sync_page: Mapped[int] = mapped_column(default=1)
    sync_attempts: Mapped[int] = mapped_column(default=0)
    sync_after: Mapped[str | None] = mapped_column(String)
    sync_error: Mapped[str | None] = mapped_column(String(60))
    catalog_synced_at: Mapped[str | None] = mapped_column(String)
    created_at: Mapped[str] = mapped_column(String, default=utc_now)
    updated_at: Mapped[str] = mapped_column(String, default=utc_now)
    version: Mapped[int] = mapped_column(default=1)


class SetImportSession(Base):
    __tablename__ = "set_import_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=identifier)
    source_kind: Mapped[str] = mapped_column(String(30))
    payload_hash: Mapped[str] = mapped_column(String(64))
    added: Mapped[int]
    updated: Mapped[int]
    kept: Mapped[int]
    created_at: Mapped[str] = mapped_column(String, default=utc_now)


class SetFigure(Base):
    __tablename__ = "set_figures"
    __table_args__ = (CheckConstraint("quantity > 0", name="positive_set_figure_quantity"),)

    owned_set_id: Mapped[str] = mapped_column(
        ForeignKey("owned_sets.id", ondelete="CASCADE"), primary_key=True
    )
    external_id: Mapped[str] = mapped_column(String(50), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    image_url: Mapped[str | None] = mapped_column(String(500))
    quantity: Mapped[int]


class OwnedSetVariant(Base):
    __tablename__ = "owned_set_variants"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="positive_owned_set_variant_quantity"),
        CheckConstraint(
            "catalog_status IN ('pending','ready','no_minifigs','failed')",
            name="valid_owned_set_variant_status",
        ),
    )

    owned_set_id: Mapped[str] = mapped_column(
        ForeignKey("owned_sets.id", ondelete="CASCADE"), primary_key=True
    )
    number: Mapped[str] = mapped_column(String(15), primary_key=True)
    quantity: Mapped[int]
    catalog_status: Mapped[str] = mapped_column(String(20))
    sync_page: Mapped[int] = mapped_column(default=1)
    sync_attempts: Mapped[int] = mapped_column(default=0)
    sync_after: Mapped[str | None] = mapped_column(String)
    sync_error: Mapped[str | None] = mapped_column(String(60))


class SetVariantFigure(Base):
    __tablename__ = "set_variant_figures"
    __table_args__ = (
        ForeignKeyConstraint(
            ["owned_set_id", "variant_number"],
            ["owned_set_variants.owned_set_id", "owned_set_variants.number"],
            ondelete="CASCADE",
        ),
        CheckConstraint("quantity > 0", name="positive_set_variant_figure_quantity"),
    )

    owned_set_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    variant_number: Mapped[str] = mapped_column(String(15), primary_key=True)
    external_id: Mapped[str] = mapped_column(String(50), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    image_url: Mapped[str | None] = mapped_column(String(500))
    quantity: Mapped[int]


class SetFigureAllocation(Base):
    __tablename__ = "set_figure_allocations"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="positive_set_allocation_quantity"),
        CheckConstraint("action IN ('add','link','skip')", name="valid_set_allocation_action"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=identifier)
    set_number: Mapped[str] = mapped_column(String(15), index=True)
    external_id: Mapped[str] = mapped_column(String(50), index=True)
    collection_item_id: Mapped[str | None] = mapped_column(
        ForeignKey("collection_items.id", ondelete="SET NULL"), index=True
    )
    mutation_key: Mapped[str | None] = mapped_column(String(36), index=True)
    quantity: Mapped[int]
    action: Mapped[str] = mapped_column(String(10))
    created_at: Mapped[str] = mapped_column(String, default=utc_now)


class CollectionItem(Base):
    __tablename__ = "collection_items"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="positive_quantity"),
        CheckConstraint(
            "purchase_price_minor IS NULL OR purchase_price_minor >= 0",
            name="nonnegative_purchase_price",
        ),
        CheckConstraint("origin IN ('lego','replica','third_party')", name="valid_origin"),
        CheckConstraint("condition IN ('new','used','damaged')", name="valid_condition"),
        CheckConstraint(
            "completeness IS NULL OR completeness IN ('complete','incomplete')",
            name="valid_completeness",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=identifier)
    figure_id: Mapped[str] = mapped_column(ForeignKey("minifigures.id"), index=True)
    origin: Mapped[str] = mapped_column(String(20))
    condition: Mapped[str] = mapped_column(String(20))
    completeness: Mapped[str | None] = mapped_column(String(20))
    quantity: Mapped[int]
    purchase_price_minor: Mapped[int | None]
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(String, default=utc_now)
    version: Mapped[int] = mapped_column(default=1)


class UndoAction(Base):
    __tablename__ = "undo_actions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=identifier)
    item_id: Mapped[str] = mapped_column(String(36))
    payload_json: Mapped[str] = mapped_column(Text)
    expires_at: Mapped[str] = mapped_column(String)
    used_at: Mapped[str | None] = mapped_column(String)


class Favorite(Base):
    __tablename__ = "favorites"

    figure_id: Mapped[str] = mapped_column(ForeignKey("minifigures.id"), primary_key=True)
    origin: Mapped[str] = mapped_column(String(20), primary_key=True)
    created_at: Mapped[str] = mapped_column(String, default=utc_now)


class UserMedia(Base):
    __tablename__ = "user_media"
    __table_args__ = (
        UniqueConstraint("content_hash"),
        CheckConstraint("width > 0 AND height > 0", name="positive_user_media_size"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=identifier)
    content_hash: Mapped[str] = mapped_column(String(64))
    original_ext: Mapped[str] = mapped_column(String(5))
    width: Mapped[int]
    height: Mapped[int]
    created_at: Mapped[str] = mapped_column(String, default=utc_now)


class FigurePhoto(Base):
    __tablename__ = "figure_photos"

    figure_id: Mapped[str] = mapped_column(ForeignKey("minifigures.id"), primary_key=True)
    origin: Mapped[str] = mapped_column(String(20), primary_key=True)
    media_id: Mapped[str] = mapped_column(ForeignKey("user_media.id"), index=True)


class WishlistItem(Base):
    __tablename__ = "wishlist"
    __table_args__ = (
        CheckConstraint("quantity_remaining > 0", name="positive_wishlist_quantity"),
        CheckConstraint("priority BETWEEN 1 AND 3", name="valid_wishlist_priority"),
        CheckConstraint(
            "target_price_minor IS NULL OR target_price_minor >= 0",
            name="nonnegative_target_price",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=identifier)
    figure_id: Mapped[str] = mapped_column(ForeignKey("minifigures.id"), index=True)
    desired_origin: Mapped[str | None] = mapped_column(String(20))
    quantity_remaining: Mapped[int]
    priority: Mapped[int] = mapped_column(default=2)
    target_price_minor: Mapped[int | None]
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(String, default=utc_now)
    version: Mapped[int] = mapped_column(default=1)


class Mutation(Base):
    __tablename__ = "mutations"
    __table_args__ = (UniqueConstraint("key"),)

    key: Mapped[str] = mapped_column(String(36), primary_key=True)
    request_hash: Mapped[str] = mapped_column(String(64))
    response_json: Mapped[str] = mapped_column(Text)


class Preference(Base):
    __tablename__ = "preferences"
    __table_args__ = (CheckConstraint("language IN ('pl','en')", name="valid_language"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    language: Mapped[str] = mapped_column(String(2), default="pl")
