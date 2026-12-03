from decimal import Decimal
from typing import Literal, Protocol
from uuid import NAMESPACE_URL, uuid5

from pydantic import BaseModel, Field


class CatalogFigure(BaseModel):
    provider: str
    external_id: str
    name: str
    image_url: str | None = None
    # Do not infer character, year or season from names or set release dates.
    character: str | None = None
    season: str | None = None
    year: int | None = None
    quantity: int = Field(default=1, ge=1)

    @property
    def stable_source_id(self) -> str:
        # Source identity only. This does not claim a cross-provider match.
        return str(uuid5(NAMESPACE_URL, f"figdex:{self.provider}:{self.external_id}"))


class CatalogPage(BaseModel):
    items: list[CatalogFigure]
    total: int
    next_page: int | None = None


class PriceQuote(BaseModel):
    provider: Literal["bricklink"] = "bricklink"
    external_id: str
    condition: Literal["new", "used"]
    currency: str
    amount: Decimal | None
    sold_quantity: int
    metric: Literal["quantity_weighted_sales_mean"] = "quantity_weighted_sales_mean"
    period: Literal["last_6_months"] = "last_6_months"


class ProviderError(Exception):
    def __init__(self, code: str, retry_after: str | None = None):
        super().__init__(code)
        self.code = code
        self.retry_after = retry_after


class CatalogProvider(Protocol):
    async def search(self, query: str, page: int = 1) -> CatalogPage: ...

    async def get_figure(self, external_id: str) -> CatalogFigure: ...

    async def get_set_figures(self, set_number: str, page: int = 1) -> CatalogPage: ...
