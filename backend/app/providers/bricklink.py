"""Price Guide normalization spike; no network client or OAuth credentials yet."""

from decimal import Decimal, InvalidOperation

from app.providers.contracts import PriceQuote, ProviderError


def sold_price_from_payload(payload: dict, *, guide_type: str) -> PriceQuote:
    # Price Guide defaults to stock. The caller must explicitly request sold.
    if guide_type != "sold":
        raise ProviderError("sales_metric_required")
    try:
        if int(payload["meta"]["code"]) != 200:
            raise ProviderError("provider_unavailable")
        data = payload["data"]
        if data["item"]["type"] != "MINIFIG" or data["new_or_used"] not in {"N", "U"}:
            raise ValueError()
        count = int(data["total_quantity"])
        if count < 0:
            raise ValueError()
        amount = Decimal(str(data["qty_avg_price"])) if count else None
        if amount is not None and (not amount.is_finite() or amount < 0):
            raise ValueError()
        return PriceQuote(
            external_id=data["item"]["no"],
            condition="new" if data["new_or_used"] == "N" else "used",
            currency=data["currency_code"],
            amount=amount,
            sold_quantity=count,
        )
    except (KeyError, TypeError, ValueError, InvalidOperation) as exc:
        raise ProviderError("invalid_response") from exc
