"""Fetch and shape data from the Avanza API."""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime
from typing import Any

import pyavanza

from .const import HISTORICAL_PERIODS

_LOGGER = logging.getLogger(__name__)

# Avanza starts timing out when many instruments are fetched at once. Each
# instrument needs up to four requests, so cap the number of instruments in
# flight instead of letting every config entry hit the API simultaneously.
MAX_CONCURRENT_FETCHES = 4
FETCH_TIMEOUT = 30
_FETCH_SEMAPHORE = asyncio.Semaphore(MAX_CONCURRENT_FETCHES)


async def _async_fetch_details(session, orderbook_id: int, instrument_type: str):
    """Fetch details from the endpoint for the instrument type."""
    if instrument_type == pyavanza.InstrumentType.ExchangeTradedFund:
        return await pyavanza.get_etf_details_async(session, orderbook_id)
    if instrument_type == pyavanza.InstrumentType.Fund:
        return await pyavanza.get_fund_orderbook_async(session, orderbook_id)
    return await pyavanza.get_stock_details_async(session, orderbook_id)


async def async_fetch_instrument(session, orderbook_id: int) -> dict[str, Any]:
    """Fetch and combine data from the split Avanza endpoints."""
    async with _FETCH_SEMAPHORE:
        try:
            async with asyncio.timeout(FETCH_TIMEOUT):
                data = await pyavanza.get_stock_async(session, orderbook_id)
                if not data:
                    return {}

                instrument_type = data.get("instrumentType")
                details, quote, historical = await asyncio.gather(
                    _async_fetch_details(session, orderbook_id, instrument_type),
                    pyavanza.get_stock_quote_async(session, orderbook_id),
                    pyavanza.get_stock_historical_closing_prices_async(
                        session, orderbook_id
                    ),
                )

                data.update(details or {})
                data["quote"] = quote or {}
                data["historicalClosingPrices"] = historical or {}
                return data
        except TimeoutError:
            _LOGGER.warning("Timed out fetching instrument %s", orderbook_id)
            return {}


def _as_float(value: Any) -> float | None:
    """Return value as a float, or None."""
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _get(data: Any, *keys: str) -> Any:
    """Return a nested dictionary value, or None."""
    for key in keys:
        if not isinstance(data, dict):
            return None
        data = data.get(key)
    return data


def _round(value: float | None, digits: int = 5) -> float | None:
    """Round a value if it is not None."""
    return None if value is None else round(value, digits)


def _money(value: Any, rate: float, digits: int = 5) -> float | None:
    """Convert a monetary value to the target currency."""
    number = _as_float(value)
    return None if number is None else round(number * rate, digits)


def _to_datetime(value: Any) -> datetime | None:
    """Convert a millisecond timestamp or ISO string to a datetime."""
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(value / 1000, tz=UTC)
        except (OverflowError, OSError, ValueError):
            return None
    if isinstance(value, str) and value:
        try:
            parsed = datetime.fromisoformat(value)
        except ValueError:
            return None
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
    return None


def _conversion(
    instrument: dict[str, Any], conversion: dict[str, Any] | None, invert: bool
) -> tuple[float, str | None]:
    """Return the conversion rate and the resulting currency."""
    currency = _get(instrument, "listing", "currency")
    if not conversion:
        return 1.0, currency

    rate = _as_float(_get(conversion, "quote", "last"))
    if not rate:
        return 1.0, currency

    name = _get(conversion, "name") or ""
    if invert:
        return 1.0 / rate, name.split("/")[0] if "/" in name else currency
    return rate, name.split("/")[1] if "/" in name else currency


def build_values(
    instrument: dict[str, Any],
    conversion: dict[str, Any] | None = None,
    invert: bool = False,
    shares: float | None = None,
    purchase_price: float | None = None,
) -> dict[str, Any]:
    """Build the sensor values for one instrument."""
    rate, currency = _conversion(instrument, conversion, invert)
    quote = instrument.get("quote") or {}
    historical = instrument.get("historicalClosingPrices") or {}
    listing = instrument.get("listing") or {}
    key_indicators = instrument.get("keyIndicators") or {}
    company = instrument.get("company") or {}

    last = _as_float(quote.get("last"))
    change = _as_float(quote.get("change"))

    values: dict[str, Any] = {
        "currency": currency,
        "instrument_type": instrument.get("instrumentType"),
        "isin": instrument.get("isin"),
        "ticker_symbol": listing.get("tickerSymbol"),
        "marketplace": listing.get("marketPlaceName"),
        "country": listing.get("countryCode"),
    }

    if last is not None:
        values["price"] = _round(last * rate)
    if change is not None:
        values["change"] = _round(change * rate)
        if change > 0:
            values["trending"] = "up"
        elif change < 0:
            values["trending"] = "down"
        else:
            values["trending"] = "neutral"
    if quote.get("changePercent") is not None:
        values["change_percent"] = _round(_as_float(quote.get("changePercent")), 3)

    for value_key, quote_key in (
        ("high", "highest"),
        ("low", "lowest"),
        ("closing", "closing"),
        ("spread", "spread"),
        ("volume_weighted_average_price", "volumeWeightedAveragePrice"),
    ):
        value = _as_float(quote.get(quote_key))
        if value is not None:
            values[value_key] = _round(value * rate)

    if quote.get("totalVolumeTraded") is not None:
        values["volume"] = _as_float(quote.get("totalVolumeTraded"))
    turnover = _money(quote.get("totalValueTraded"), rate)
    if turnover is not None:
        values["turnover"] = turnover

    values["updated"] = _to_datetime(quote.get("updated"))
    values["time_of_last"] = _to_datetime(quote.get("timeOfLast"))

    if shares is not None:
        if last is not None:
            values["total_value"] = _round(last * rate * shares)
        if change is not None:
            values["total_change"] = _round(change * rate * shares)

    if purchase_price is not None and last is not None:
        price = last * rate
        values["profit_loss"] = _round(price - purchase_price)
        if purchase_price:
            values["profit_loss_percent"] = _round(
                100 * (price - purchase_price) / purchase_price, 3
            )
        if shares is not None:
            values["total_profit_loss"] = _round(shares * (price - purchase_price))

    for suffix, api_key in HISTORICAL_PERIODS.items():
        value = _as_float(historical.get(api_key))
        if value is None:
            continue
        values[f"price_{suffix}"] = _round(value * rate)
        if last is None:
            continue
        period_change = (last - value) * rate
        values[f"change_{suffix}"] = _round(period_change)
        if value:
            values[f"change_percent_{suffix}"] = _round(100 * (last - value) / value, 3)
        if shares is not None:
            values[f"total_change_{suffix}"] = _round(period_change * shares)

    market_capital = _get(key_indicators, "marketCapital", "value")
    market_capital = _money(market_capital, rate)
    if market_capital is not None:
        values["market_cap"] = market_capital

    direct_yield = key_indicators.get("ordinaryDirectYield")
    if direct_yield is None:
        direct_yield = key_indicators.get("totalDirectYield")
    direct_yield = _as_float(direct_yield)
    if direct_yield is not None:
        values["direct_yield"] = _round(direct_yield * 100, 3)

    for value_key, indicator_key, multiplier in (
        ("price_earnings_ratio", "priceEarningsRatio", 1),
        ("volatility", "volatility", 100),
        ("beta", "beta", 1),
        ("number_of_owners", "numberOfOwners", 1),
        ("dividends_per_year", "dividendsPerYear", 1),
    ):
        indicator = _as_float(key_indicators.get(indicator_key))
        if indicator is not None:
            values[value_key] = _round(indicator * multiplier, 3)

    dividend = key_indicators.get("dividend") or {}
    dividend_amount = _money(dividend.get("amount"), rate)
    if dividend_amount is not None:
        values["dividend_amount"] = dividend_amount

    if company.get("totalNumberOfShares") is not None:
        values["total_number_of_shares"] = company.get("totalNumberOfShares")

    sectors = instrument.get("sectors") or []
    sector_names = [
        sector.get("sectorName")
        for sector in sectors
        if isinstance(sector, dict) and sector.get("sectorName")
    ]
    if sector_names:
        values["sector"] = ", ".join(sector_names)

    for value_key, detail_key in (
        ("category", "category"),
        ("sub_category", "subCategory"),
        ("issuer", "issuer"),
        ("risk_score", "riskScore"),
    ):
        detail = instrument.get(detail_key)
        if isinstance(detail, (str, int, float)):
            values[value_key] = detail

    underlying = instrument.get("underlying")
    if isinstance(underlying, dict):
        underlying = underlying.get("name")
    if isinstance(underlying, str):
        values["underlying"] = underlying

    nav = _money(instrument.get("nav"), rate)
    if nav is not None:
        values["nav"] = nav
    if instrument.get("navDate"):
        values["nav_date"] = _to_datetime(instrument.get("navDate"))
    product_fee = _as_float(instrument.get("productFee"))
    if product_fee is not None:
        values["product_fee"] = _round(product_fee * 100, 3)
    buy_commission = _as_float(instrument.get("buyCommission"))
    if buy_commission is not None:
        values["buy_commission"] = _round(buy_commission * 100, 3)
    minimum_threshold = _money(instrument.get("minimumThresholdBuy"), rate)
    if minimum_threshold is not None:
        values["minimum_threshold_buy"] = minimum_threshold

    return values
