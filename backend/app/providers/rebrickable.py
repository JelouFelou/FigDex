"""Provisional read-only adapter. Tested with synthetic fixtures, not a live account.

Not enabled in the HTTP application until endpoint and retention review passes.
The caller owns/closes the AsyncClient. No image download, disk cache or import.
"""

import re
from urllib.parse import urlsplit

import httpx
from pydantic import ValidationError

from app.providers.contracts import CatalogFigure, CatalogPage, ProviderError

BASE_URL = "https://rebrickable.com/api/v3/lego/"


def is_complete_series_bundle(name: object) -> bool:
    """Rebrickable also lists a whole collectible series as a single set."""
    return isinstance(name, str) and bool(
        re.search(r"\bcomplete\s*[-–—]\s*all\s+sets\b", name, re.IGNORECASE)
    )


def catalog_image_url(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    url = urlsplit(value)
    if (
        url.scheme == "https"
        and url.netloc == "cdn.rebrickable.com"
        and url.path.startswith("/media/")
        and not url.username
        and not url.password
        and not url.query
        and not url.fragment
    ):
        return value
    return None


def figure_from_payload(payload: dict) -> CatalogFigure:
    return CatalogFigure(
        provider="rebrickable",
        external_id=payload["set_num"],
        name=payload.get("name") or payload["set_name"],
        # Show only provider-supplied CDN URLs. No server-side download or storage.
        image_url=catalog_image_url(payload.get("set_img_url")),
        quantity=payload.get("quantity", 1),
    )


class RebrickableProvider:
    attribution = "Rebrickable"
    retention_policy = "unverified; no persistent catalogue or image cache"
    verified_live = False

    def __init__(self, client: httpx.AsyncClient, api_key: str):
        self.client = client
        self._api_key = api_key

    async def _get(self, path: str, params: dict | None = None) -> dict:
        if not self._api_key:
            raise ProviderError("not_configured")
        try:
            response = await self.client.get(
                BASE_URL + path,
                params=params,
                headers={"Authorization": f"key {self._api_key}"},
                timeout=httpx.Timeout(15, connect=5),
                follow_redirects=False,
            )
        except httpx.RequestError as exc:
            raise ProviderError("provider_unavailable") from exc
        if response.status_code in {401, 403}:
            raise ProviderError("authentication_failed")
        if response.status_code == 429:
            raise ProviderError("rate_limited", response.headers.get("Retry-After"))
        if response.status_code == 404:
            raise ProviderError("not_found")
        if response.status_code != 200:
            raise ProviderError("provider_unavailable")
        try:
            data = response.json()
            if not isinstance(data, dict):
                raise ValueError()
            return data
        except ValueError as exc:
            raise ProviderError("invalid_response") from exc

    async def _page(self, path: str, page: int, params: dict | None = None) -> CatalogPage:
        if page < 1:
            raise ProviderError("invalid_page")
        data = await self._get(path, {**(params or {}), "page": page, "page_size": 48})
        try:
            return CatalogPage(
                items=[figure_from_payload(item) for item in data["results"]],
                total=data["count"],
                # Never fetch the provider's arbitrary next URL (SSRF / credential leak).
                next_page=page + 1 if data.get("next") else None,
            )
        except (KeyError, TypeError, AttributeError, ValidationError) as exc:
            raise ProviderError("invalid_response") from exc

    async def search(self, query: str, page: int = 1) -> CatalogPage:
        return await self._page("minifigs/", page, {"search": query})

    async def get_figure(self, external_id: str) -> CatalogFigure:
        if not re.fullmatch(r"fig-\d+", external_id):
            raise ProviderError("invalid_figure_id")
        try:
            return figure_from_payload(await self._get(f"minifigs/{external_id}/"))
        except (KeyError, TypeError, AttributeError, ValidationError) as exc:
            raise ProviderError("invalid_response") from exc

    async def get_set_figures(self, set_number: str, page: int = 1) -> CatalogPage:
        if not re.fullmatch(r"\d+-\d+", set_number):
            raise ProviderError("explicit_set_variant_required")
        return await self._page(f"sets/{set_number}/minifigs/", page)

    async def find_set_variants(self, base_number: str, page: int = 1) -> tuple[list[str], bool]:
        rows, has_next = await self.find_set_variant_details(base_number, page)
        return [row["number"] for row in rows], has_next

    async def find_set_variant_details(
        self, base_number: str, page: int = 1
    ) -> tuple[list[dict], bool]:
        if not re.fullmatch(r"[0-9]{2,10}", base_number) or not 1 <= page <= 10:
            raise ProviderError("invalid_set_number")
        data = await self._get(
            "sets/", {"search": base_number, "page": page, "page_size": 100}
        )
        try:
            matches = [
                {
                    "number": item["set_num"],
                    "name": item.get("name") if isinstance(item.get("name"), str) else None,
                    "year": item.get("year") if isinstance(item.get("year"), int) else None,
                    "num_parts": (
                        item.get("num_parts") if isinstance(item.get("num_parts"), int)
                        else None
                    ),
                    "image_url": catalog_image_url(item.get("set_img_url")),
                }
                for item in data["results"]
                if isinstance(item, dict)
                and isinstance(item.get("set_num"), str)
                and re.fullmatch(rf"{base_number}-[1-9][0-9]{{0,3}}", item["set_num"])
                and not is_complete_series_bundle(item.get("name"))
            ]
            return matches, bool(data.get("next"))
        except (KeyError, TypeError, AttributeError) as exc:
            raise ProviderError("invalid_response") from exc
