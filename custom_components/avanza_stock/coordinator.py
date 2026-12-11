"""Data coordinator for the Avanza Stock integration."""

from __future__ import annotations

import logging
from datetime import date, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_CURRENCY, CONF_ID, CONF_SCAN_INTERVAL
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import (
    CONF_CONVERSION_CURRENCY,
    CONF_INVERT_CONVERSION_CURRENCY,
    CONF_PURCHASE_DATE,
    CONF_PURCHASE_PRICE,
    CONF_SHARES,
    CONF_SHOW_TRENDING_ICON,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
)
from .data import async_fetch_instrument, build_values

_LOGGER = logging.getLogger(__name__)


class AvanzaDataUpdateCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Fetch data once per configured instrument and share it with its sensors."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        """Initialize the coordinator."""
        self.entry = entry
        self.stock_id: int = entry.data[CONF_ID]

        config = {**entry.data, **entry.options}
        self.shares = config.get(CONF_SHARES)
        self.purchase_price = config.get(CONF_PURCHASE_PRICE)
        self.purchase_date = config.get(CONF_PURCHASE_DATE)
        self.conversion_currency = config.get(CONF_CONVERSION_CURRENCY)
        self.invert_conversion_currency = config.get(
            CONF_INVERT_CONVERSION_CURRENCY, False
        )
        self.currency_override = config.get(CONF_CURRENCY)
        self.show_trending_icon = config.get(CONF_SHOW_TRENDING_ICON, False)
        self.instrument_type: str | None = None

        scan_interval = config.get(CONF_SCAN_INTERVAL)
        if isinstance(scan_interval, timedelta):
            scan_interval = int(scan_interval.total_seconds())
        try:
            scan_interval = max(1, int(scan_interval))
        except (TypeError, ValueError):
            scan_interval = DEFAULT_SCAN_INTERVAL

        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {self.stock_id}",
            update_interval=timedelta(seconds=scan_interval),
            always_update=False,
        )

    @property
    def currency(self) -> str | None:
        """Return the currency used by the monetary sensors."""
        if self.currency_override:
            return self.currency_override
        if self.data:
            return self.data.get("currency")
        return None

    async def _async_update_data(self) -> dict[str, Any]:
        """Fetch the instrument and build the shared sensor values."""
        if self.stock_id == 0:
            self.instrument_type = "MANUAL"
            instrument = {
                "instrumentType": "MANUAL",
                "name": self.entry.title,
                "listing": {"currency": self.currency_override},
                "quote": {
                    "last": self.purchase_price,
                    "change": 0,
                    "changePercent": 0,
                },
                "historicalClosingPrices": {},
            }
            values = build_values(
                instrument,
                shares=self.shares,
                purchase_price=self.purchase_price,
            )
            return self._with_holding_values(values)

        session = async_get_clientsession(self.hass)
        instrument = await async_fetch_instrument(session, self.stock_id)
        if not instrument:
            raise UpdateFailed(f"No data returned for instrument {self.stock_id}")

        conversion = None
        if self.conversion_currency and self.conversion_currency != self.stock_id:
            conversion = await async_fetch_instrument(session, self.conversion_currency)
            if not conversion:
                _LOGGER.warning(
                    "Could not fetch conversion currency %s for instrument %s",
                    self.conversion_currency,
                    self.stock_id,
                )

        self.instrument_type = instrument.get("instrumentType")
        values = build_values(
            instrument,
            conversion=conversion,
            invert=self.invert_conversion_currency,
            shares=self.shares,
            purchase_price=self.purchase_price,
        )
        if self.currency_override:
            values["currency"] = self.currency_override
        return self._with_holding_values(values)

    def _with_holding_values(self, values: dict[str, Any]) -> dict[str, Any]:
        """Add the configured holding details to the values."""
        if self.purchase_price is not None:
            values["purchase_price"] = self.purchase_price
        if self.purchase_date:
            try:
                values["purchase_date"] = date.fromisoformat(self.purchase_date)
            except (TypeError, ValueError):
                values["purchase_date"] = None
        return values
