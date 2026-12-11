"""Config flow for the Avanza Stock integration."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

import pyavanza
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.const import (
    CONF_CURRENCY,
    CONF_ID,
    CONF_NAME,
    CONF_SCAN_INTERVAL,
)
from homeassistant.core import callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession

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

_LOGGER = logging.getLogger(__name__)

CONF_QUERY = "query"
CONF_HIT = "hit"
MANUAL_ID = "__manual__"
SEARCH_LIMIT = 20

SEARCH_TYPES = {
    "STOCK": "Stock",
    "EXCHANGE_TRADED_FUND": "ETF",
    "FUND": "Fund",
    "INDEX": "Index",
}


_OPTIONAL_TEXT_KEYS = (
    CONF_NAME,
    CONF_PURCHASE_DATE,
    CONF_CURRENCY,
)
_OPTIONAL_FLOAT_KEYS = (
    CONF_SHARES,
    CONF_PURCHASE_PRICE,
)
_OPTIONAL_INT_KEYS = (CONF_CONVERSION_CURRENCY,)


def _normalize_optional(data: dict[str, Any]) -> dict[str, Any]:
    """Turn empty optional strings into None so they can be cleared."""
    normalized = dict(data)
    for key in (
        *_OPTIONAL_TEXT_KEYS,
        *_OPTIONAL_FLOAT_KEYS,
        *_OPTIONAL_INT_KEYS,
        CONF_SCAN_INTERVAL,
    ):
        if normalized.get(key) == "":
            normalized[key] = None
    return normalized


def _details_schema(defaults: dict[str, Any] | None = None) -> vol.Schema:
    """Return the instrument details schema.

    The validators must stay serializable: Home Assistant converts this schema
    for the frontend, and a bare function is not a supported schema type. Use
    vol.Maybe so optional fields still accept "no value" and normalize empty
    strings in _normalize_optional before storing the entry.
    """
    defaults = defaults or {}
    return vol.Schema(
        {
            vol.Required(CONF_ID, default=defaults.get(CONF_ID)): cv.positive_int,
            vol.Optional(CONF_NAME, default=defaults.get(CONF_NAME)): vol.Maybe(
                cv.string
            ),
            vol.Optional(CONF_SHARES, default=defaults.get(CONF_SHARES)): vol.Maybe(
                vol.Coerce(float)
            ),
            vol.Optional(
                CONF_PURCHASE_PRICE, default=defaults.get(CONF_PURCHASE_PRICE)
            ): vol.Maybe(vol.Coerce(float)),
            vol.Optional(
                CONF_PURCHASE_DATE, default=defaults.get(CONF_PURCHASE_DATE)
            ): vol.Maybe(cv.string),
            vol.Optional(
                CONF_CONVERSION_CURRENCY,
                default=defaults.get(CONF_CONVERSION_CURRENCY),
            ): vol.Maybe(vol.Coerce(int)),
            vol.Optional(
                CONF_INVERT_CONVERSION_CURRENCY,
                default=defaults.get(CONF_INVERT_CONVERSION_CURRENCY, False),
            ): cv.boolean,
            vol.Optional(CONF_CURRENCY, default=defaults.get(CONF_CURRENCY)): vol.Maybe(
                cv.string
            ),
            vol.Optional(
                CONF_SHOW_TRENDING_ICON,
                default=defaults.get(CONF_SHOW_TRENDING_ICON, False),
            ): cv.boolean,
            vol.Optional(
                CONF_SCAN_INTERVAL,
                default=defaults.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
            ): vol.All(vol.Coerce(int), vol.Range(min=1)),
        }
    )


def _scan_interval_seconds(value: Any) -> int | None:
    """Return a scan interval from a timedelta, number, or string."""
    if value is None or value == "":
        return None
    if isinstance(value, timedelta):
        return max(1, int(value.total_seconds()))
    try:
        return max(1, int(value))
    except (TypeError, ValueError):
        return None


def _unique_id(data: dict[str, Any]) -> str:
    """Return a stable id for one instrument configuration."""
    if data[CONF_ID] == 0:
        return f"0_{data.get(CONF_NAME) or ''}_{data.get(CONF_CURRENCY) or ''}"
    conversion = data.get(CONF_CONVERSION_CURRENCY) or 0
    invert = int(bool(data.get(CONF_INVERT_CONVERSION_CURRENCY)))
    currency = data.get(CONF_CURRENCY) or ""
    return f"{data[CONF_ID]}_{conversion}_{invert}_{currency}"


def _hit_label(orderbook_id: int, hit: dict[str, Any]) -> str:
    """Return a readable label for a search hit."""
    type_label = SEARCH_TYPES.get(hit.get("type"), hit.get("type") or "Instrument")
    parts = [
        hit.get("title") or f"Id {orderbook_id}",
        type_label,
        hit.get("marketPlaceName"),
        str(orderbook_id),
    ]
    return " · ".join(str(part) for part in parts if part)


class AvanzaStockConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle the Avanza Stock config flow."""

    VERSION = 1

    async def _async_search(self, query: str) -> dict[int, dict[str, Any]] | None:
        """Search Avanza for instruments."""
        session = async_get_clientsession(self.hass)
        try:
            result = await pyavanza.search_async(session, query, SEARCH_LIMIT)
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Could not search Avanza for %s", query)
            return None

        hits: dict[int, dict[str, Any]] = {}
        for hit in result.get("hits", []):
            if hit.get("type") not in SEARCH_TYPES:
                continue
            try:
                orderbook_id = int(hit["orderBookId"])
            except (KeyError, TypeError, ValueError):
                continue
            hits[orderbook_id] = hit
        return hits

    async def async_step_user(self, user_input: dict[str, Any] | None = None):
        """Choose between searching and entering an id."""
        return self.async_show_menu(step_id="user", menu_options=["search", "manual"])

    async def async_step_search(self, user_input: dict[str, Any] | None = None):
        """Search for an instrument."""
        errors: dict[str, str] = {}

        if user_input is not None:
            query = user_input[CONF_QUERY].strip()
            hits = await self._async_search(query) if query else {}
            if hits is None:
                errors["base"] = "cannot_connect"
            elif not hits:
                errors["base"] = "no_results"
            else:
                self._hits = hits
                return await self.async_step_select()

        return self.async_show_form(
            step_id="search",
            data_schema=vol.Schema({vol.Required(CONF_QUERY): cv.string}),
            errors=errors,
        )

    async def async_step_manual(self, user_input: dict[str, Any] | None = None):
        """Enter an Avanza id manually."""
        self._selected = None
        return await self.async_step_details()

    async def async_step_select(self, user_input: dict[str, Any] | None = None):
        """Select one of the search results."""
        hits: dict[int, dict[str, Any]] = getattr(self, "_hits", {})
        if not hits:
            return await self.async_step_user()

        if user_input is not None:
            selected = user_input[CONF_HIT]
            if selected == MANUAL_ID:
                return await self.async_step_manual()
            self._selected = hits.get(int(selected))
            return await self.async_step_details()

        options = {
            str(orderbook_id): _hit_label(orderbook_id, hit)
            for orderbook_id, hit in hits.items()
        }
        options[MANUAL_ID] = "Enter the id manually"

        return self.async_show_form(
            step_id="select",
            data_schema=vol.Schema(
                {vol.Required(CONF_HIT, default=next(iter(options))): vol.In(options)}
            ),
        )

    async def async_step_details(self, user_input: dict[str, Any] | None = None):
        """Configure the selected instrument."""
        errors: dict[str, str] = {}

        if user_input is not None:
            user_input = _normalize_optional(user_input)
            await self.async_set_unique_id(_unique_id(user_input))
            self._abort_if_unique_id_configured()

            if user_input[CONF_ID] == 0:
                if user_input.get(CONF_PURCHASE_PRICE) is None:
                    errors["base"] = "purchase_price_required"
                elif not user_input.get(CONF_CURRENCY):
                    errors["base"] = "currency_required"
                instrument = {"name": user_input.get(CONF_NAME) or "Manual holding"}
            else:
                session = async_get_clientsession(self.hass)
                try:
                    instrument = await pyavanza.get_stock_async(
                        session, user_input[CONF_ID]
                    )
                except Exception:  # noqa: BLE001
                    _LOGGER.exception(
                        "Could not fetch instrument %s", user_input[CONF_ID]
                    )
                    instrument = {}

            if not errors and not instrument:
                errors["base"] = "cannot_connect"
            elif not errors:
                title = (
                    user_input.get(CONF_NAME)
                    or instrument.get("name")
                    or f"Avanza {user_input[CONF_ID]}"
                )
                return self.async_create_entry(
                    title=title,
                    data={
                        key: value
                        for key, value in user_input.items()
                        if value not in (None, "")
                    },
                )

        defaults = dict(user_input or {})
        selected = getattr(self, "_selected", None)
        if not defaults and selected:
            defaults = {
                CONF_ID: int(selected["orderBookId"]),
                CONF_NAME: selected.get("title"),
            }

        return self.async_show_form(
            step_id="details", data_schema=_details_schema(defaults), errors=errors
        )

    async def async_step_import(self, import_config: dict[str, Any]):
        """Import an existing YAML configuration."""
        import_config = _normalize_optional(import_config)
        import_config[CONF_SCAN_INTERVAL] = _scan_interval_seconds(
            import_config.get(CONF_SCAN_INTERVAL)
        )
        result = await self.async_step_details(import_config)
        if result.get("type") == "form":
            return self.async_abort(reason="cannot_connect")
        return result

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        """Return the options flow."""
        return AvanzaStockOptionsFlow()


class AvanzaStockOptionsFlow(config_entries.OptionsFlow):
    """Edit the holding details of an instrument."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None):
        """Manage the options."""
        if user_input is not None:
            user_input = _normalize_optional(user_input)
            title = user_input.get(CONF_NAME) or self.config_entry.title
            self.hass.config_entries.async_update_entry(self.config_entry, title=title)
            return self.async_create_entry(title="", data=user_input)

        defaults = {**self.config_entry.data, **self.config_entry.options}
        return self.async_show_form(
            step_id="init", data_schema=_details_schema(defaults)
        )
