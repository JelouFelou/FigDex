from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import CheckConstraint, ForeignKey, String, Text, UniqueConstraint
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
