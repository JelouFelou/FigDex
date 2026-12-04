from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Origin = Literal["lego", "replica", "third_party"]
Condition = Literal["new", "used", "damaged"]
Completeness = Literal["complete", "incomplete"]


class SetImportPreview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["lego_builder_json", "csv", "list"]
    content: str = Field(max_length=2 * 1024 * 1024)


class SetImportEntry(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    number: str = Field(pattern=r"^[0-9]{2,10}(?:-[1-9][0-9]{0,3})?$", max_length=15)
    name: str | None = Field(default=None, max_length=200)
    quantity: int = Field(ge=1, le=10000, strict=True)
    action: Literal["add", "keep", "replace"]


class SetImportCommit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["lego_builder_json", "csv", "list", "manual"]
    entries: list[SetImportEntry] = Field(max_length=5000)


class SetUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    version: int = Field(ge=1)
    name: str | None = Field(default=None, max_length=200)
    quantity: int = Field(ge=1, le=10000, strict=True)


class SetVariantSelection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = Field(ge=1)
    canonical_number: str = Field(pattern=r"^[0-9]{2,10}-[1-9][0-9]{0,3}$", max_length=15)


class SelectedSetVariant(BaseModel):
    model_config = ConfigDict(extra="forbid")
    number: str = Field(pattern=r"^[0-9]{2,10}-[1-9][0-9]{0,3}$", max_length=15)
    quantity: int = Field(ge=1, le=10000, strict=True)


class SetVariantSelectionList(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = Field(ge=1)
    variants: list[SelectedSetVariant] = Field(min_length=1, max_length=100)


class SetFigureImportDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    set_number: str = Field(pattern=r"^[0-9]{2,10}(?:-[1-9][0-9]{0,3})?$", max_length=15)
    external_id: str = Field(pattern=r"^fig-[0-9]+$", max_length=50)
    action: Literal["add", "link", "skip"]
    collection_item_id: str | None = Field(default=None, pattern=r"^[0-9a-f-]{36}$")
    quantity: int | None = Field(default=None, ge=1, le=10000, strict=True)
    condition: Condition = "used"
    completeness: Completeness | None = "complete"


class SetFigureImportCommit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    decisions: list[SetFigureImportDecision] = Field(max_length=10000)


class AddItem(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    figure_id: str | None = Field(default=None, pattern=r"^[0-9a-f-]{36}$")
    name: str | None = Field(default=None, min_length=1, max_length=200)
    theme: str | None = Field(default=None, max_length=120)
    origin: Origin
    condition: Condition
    completeness: Completeness | None = None
    quantity: int = Field(default=1, ge=1, le=10000, strict=True)
    notes: str | None = Field(default=None, max_length=4000)

    @model_validator(mode="after")
    def identity(self):
        if self.figure_id is None and self.name is None:
            raise ValueError("Name is required for a new figure")
        if self.figure_id is not None and (self.name is not None or self.theme is not None):
            raise ValueError("Existing figure metadata cannot be overwritten by adding a batch")
        return self


class ItemCreated(BaseModel):
    item_id: str
    figure_id: str


class CatalogCollectionAdd(BaseModel):
    origin: Origin
    condition: Condition
    completeness: Completeness | None = None
    quantity: int = Field(default=1, ge=1, le=10000, strict=True)
    notes: str | None = Field(default=None, max_length=4000)


class CatalogWishlistAdd(BaseModel):
    desired_origin: Origin | None = None
    quantity_remaining: int = Field(default=1, ge=1, le=10000, strict=True)
    priority: int = Field(default=2, ge=1, le=3, strict=True)
    notes: str | None = Field(default=None, max_length=4000)


class CollectionCard(BaseModel):
    figure_id: str
    name: str
    theme: str | None
    origin: Origin
    quantity: int
    favorite: bool
    image_url: str | None = None
    image_is_reference: bool = False


class UserPhotoResult(BaseModel):
    media_id: str
    image_url: str
    width: int
    height: int


class CollectionPage(BaseModel):
    items: list[CollectionCard]
    total: int
    page: int
    page_size: int


class Batch(BaseModel):
    id: str
    figure_id: str
    origin: Origin
    condition: Condition
    completeness: Completeness | None
    quantity: int
    notes: str | None
    purchase_price_minor: int | None
    version: int


class UpdateBatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = Field(ge=1)
    origin: Origin
    condition: Condition
    completeness: Completeness | None = None
    quantity: int = Field(ge=1, le=10000, strict=True)
    notes: str | None = Field(default=None, max_length=4000)
    purchase_price_minor: int | None = Field(default=None, ge=0, le=1000000000, strict=True)
    # 1 edits a single copy and leaves the rest in the original batch.
    scope: Literal["batch", "one"] = "batch"


class DeleteBatch(BaseModel):
    version: int = Field(ge=1)
    scope: Literal["batch", "one"] = "batch"


class DeletedBatch(BaseModel):
    undo_id: str
    expires_at: str


class WishlistCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    figure_id: str | None = Field(default=None, pattern=r"^[0-9a-f-]{36}$")
    name: str | None = Field(default=None, min_length=1, max_length=200)
    desired_origin: Origin | None = None
    quantity_remaining: int = Field(default=1, ge=1, le=10000, strict=True)
    priority: int = Field(default=2, ge=1, le=3, strict=True)
    target_price_minor: int | None = Field(default=None, ge=0, le=1000000000, strict=True)
    notes: str | None = Field(default=None, max_length=4000)

    @model_validator(mode="after")
    def identity(self):
        if (self.figure_id is None) == (self.name is None):
            raise ValueError("Provide either a figure ID or a new name")
        return self


class WishlistEntry(BaseModel):
    id: str
    figure_id: str
    name: str
    desired_origin: Origin | None
    quantity_remaining: int
    priority: int
    target_price_minor: int | None
    notes: str | None
    version: int
    image_url: str | None = None


class WishlistUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    version: int = Field(ge=1)
    desired_origin: Origin | None = None
    quantity_remaining: int = Field(ge=1, le=10000, strict=True)
    priority: int = Field(ge=1, le=3, strict=True)
    target_price_minor: int | None = Field(default=None, ge=0, le=1000000000, strict=True)
    notes: str | None = Field(default=None, max_length=4000)


class WishlistTransfer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = Field(ge=1)
    quantity: int = Field(ge=1, le=10000, strict=True)
    origin: Origin
    condition: Condition
    completeness: Completeness | None = None
    purchase_price_minor: int | None = Field(default=None, ge=0, le=1000000000, strict=True)
    confirm_origin_change: bool = False


class TransferResult(BaseModel):
    item_id: str
    figure_id: str
    quantity_remaining: int
    undo_id: str | None = None
    expires_at: str | None = None


class TransferUndone(BaseModel):
    wishlist_id: str
    figure_id: str
    quantity_remaining: int


class Statistics(BaseModel):
    copies: int
    variants: int
    groups: int
    duplicates: int


class Preferences(BaseModel):
    model_config = ConfigDict(extra="forbid")
    language: Literal["pl", "en"] = "pl"
