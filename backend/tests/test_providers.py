import asyncio
import json
from decimal import Decimal
from pathlib import Path

import httpx
import pytest

from app.providers.bricklink import sold_price_from_payload
from app.providers.contracts import ProviderError
from app.providers.rebrickable import RebrickableProvider, catalog_image_url

FIXTURES = Path(__file__).parent / "fixtures"


def fixture(name):
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


def test_rebrickable_search_pagination_and_unknown_fields():
    requests = []

    def handler(request):
        requests.append(request)
        assert request.url.host == "rebrickable.com"
        assert request.headers["Authorization"] == "key fixture-key"
        assert request.url.params["search"] == "Jay"
        return httpx.Response(200, json=fixture("rebrickable"))

    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            provider = RebrickableProvider(client, "fixture-key")
            first = await provider.search("Jay")
            second = await provider.search("Jay", page=first.next_page)
            assert first.items[0].stable_source_id == second.items[0].stable_source_id
            assert first.items[0].season is None
            assert first.items[0].character is None
            assert first.items[0].image_url is None
            assert first.items[1].image_url == "https://cdn.rebrickable.com/media/test.png"
            assert requests[1].url.params["page"] == "2"

    asyncio.run(scenario())


def test_catalog_image_urls_accept_only_provider_cdn():
    assert catalog_image_url("https://cdn.rebrickable.com/media/sets/fig-1/1.jpg")
    assert catalog_image_url("https://cdn.rebrickable.com.evil.test/media/a.jpg") is None
    assert catalog_image_url("http://cdn.rebrickable.com/media/a.jpg") is None
    assert catalog_image_url("https://cdn.rebrickable.com/private/a.jpg") is None


@pytest.mark.parametrize(
    "status,code",
    [
        (401, "authentication_failed"),
        (403, "authentication_failed"),
        (429, "rate_limited"),
        (503, "provider_unavailable"),
        (302, "provider_unavailable"),
    ],
)
def test_provider_failures_do_not_retry_or_follow_redirects(status, code):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(status, headers={"Retry-After": "60", "Location": "http://127.0.0.1"})

    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            with pytest.raises(ProviderError) as error:
                await RebrickableProvider(client, "fixture-key").search("Jay")
            assert error.value.code == code
            if status == 429:
                assert error.value.retry_after == "60"
        assert len(calls) == 1

    asyncio.run(scenario())


def test_set_membership_preserves_quantity_and_does_not_invent_season():
    def handler(request):
        assert request.url.path == "/api/v3/lego/sets/70614-1/minifigs/"
        return httpx.Response(
            200,
            json={
                "count": 1,
                "next": None,
                "results": [
                    {"set_num": "fig-900001", "set_name": "Synthetic Jay", "quantity": 2},
                ],
            },
        )

    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            provider = RebrickableProvider(client, "fixture-key")
            page = await provider.get_set_figures("70614-1")
            assert page.items[0].quantity == 2
            assert page.items[0].year is None
            with pytest.raises(ProviderError, match="explicit_set_variant_required"):
                await provider.get_set_figures("70614")
            with pytest.raises(ProviderError, match="invalid_figure_id"):
                await provider.get_figure("../../settings")

    asyncio.run(scenario())


def test_set_variant_search_uses_exact_number_and_reports_ambiguity():
    def handler(request):
        assert request.url.path == "/api/v3/lego/sets/"
        assert request.url.params["search"] == "12345"
        return httpx.Response(200, json={
            "count": 5, "next": None,
            "results": [
                {"set_num": "12345-1", "name": "A", "year": 2020,
                 "num_parts": 100, "set_img_url": "https://cdn.rebrickable.com/media/a.jpg"},
                {"set_num": "12345-2", "name": "B"},
                {"set_num": "12345-17", "name": "Series 9 - Complete - All Sets"},
                {"set_num": "12345-18", "name": "Series 9 Complete Figure"},
                {"set_num": "912345-1", "name": "Unrelated"},
            ],
        })

    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            variants, has_next = await RebrickableProvider(
                client, "fixture-key"
            ).find_set_variants("12345")
            assert variants == ["12345-1", "12345-2", "12345-18"]
            assert not has_next
            details, _ = await RebrickableProvider(
                client, "fixture-key"
            ).find_set_variant_details("12345")
            assert details[0]["name"] == "A"
            assert details[0]["year"] == 2020
            assert details[0]["num_parts"] == 100
            assert details[0]["image_url"] == "https://cdn.rebrickable.com/media/a.jpg"
            assert [row["number"] for row in details] == variants

    asyncio.run(scenario())


def test_sold_price_uses_decimal_weighted_metric():
    data = fixture("bricklink")
    quote = sold_price_from_payload(data, guide_type="sold")
    assert quote.amount == Decimal("12.3456")
    assert quote.condition == "used"
    with pytest.raises(ProviderError, match="sales_metric_required"):
        sold_price_from_payload(data, guide_type="stock")
    data["data"]["total_quantity"] = 0
    assert sold_price_from_payload(data, guide_type="sold").amount is None
    data["data"]["total_quantity"] = 1
    data["data"]["qty_avg_price"] = "0.0000"
    assert sold_price_from_payload(data, guide_type="sold").amount == Decimal(0)


def test_unconfigured_and_timeout_are_explicit_errors():
    def handler(request):
        raise httpx.ReadTimeout("synthetic timeout", request=request)

    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            with pytest.raises(ProviderError, match="not_configured"):
                await RebrickableProvider(client, "").search("Jay")
            with pytest.raises(ProviderError, match="provider_unavailable"):
                await RebrickableProvider(client, "fixture-key").search("Jay")

    asyncio.run(scenario())


@pytest.mark.parametrize("amount", ["NaN", "Infinity", "-1"])
def test_invalid_price_is_never_a_valuation(amount):
    data = fixture("bricklink")
    data["data"]["qty_avg_price"] = amount
    with pytest.raises(ProviderError, match="invalid_response"):
        sold_price_from_payload(data, guide_type="sold")
