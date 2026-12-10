"""Config flow for the Avanza Stock integration."""

from __future__ import annotations

import logging
from typing import Any

import pyavanza
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.const import CONF_CURRENCY, CONF_ID, CONF_NAME
from homeassistant.core import callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import (
    CONF_CONVERSION_CURRENCY,
    CONF_INVERT_CONVERSION_CURRENCY,
    CONF_PURCHASE_DATE,
    CONF_PURCHASE_PRICE,
    CONF_SHARES,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)


def _optional_float(value: Any) -> float | None:
    """Return a float, or None for an empty value."""
    if value is None or value == "":
        return None
    return float(value)


def _optional_int(value: Any) -> int | None:
    """Return an int, or None for an empty value."""
    if value is None or value == "":
        return None
    return int(value)


def _optional_string(value: Any) -> str | None:
    """Return a string, or None for an empty value."""
    return value or None


def _schema(defaults: dict[str, Any] | None = None) -> vol.Schema:
    """Return the config schema."""
    defaults = defaults or {}
    return vol.Schema(
        {
            vol.Required(CONF_ID, default=defaults.get(CONF_ID)): cv.positive_int,
            vol.Optional(CONF_NAME, default=defaults.get(CONF_NAME)): _optional_string,
            vol.Optional(
                CONF_SHARES, default=defaults.get(CONF_SHARES)
            ): _optional_float,
            vol.Optional(
                CONF_PURCHASE_PRICE, default=defaults.get(CONF_PURCHASE_PRICE)
            ): _optional_float,
            vol.Optional(
                CONF_PURCHASE_DATE, default=defaults.get(CONF_PURCHASE_DATE)
            ): _optional_string,
            vol.Optional(
                CONF_CONVERSION_CURRENCY,
                default=defaults.get(CONF_CONVERSION_CURRENCY),
            ): _optional_int,
            vol.Optional(
                CONF_INVERT_CONVERSION_CURRENCY,
                default=defaults.get(CONF_INVERT_CONVERSION_CURRENCY, False),
            ): cv.boolean,
            vol.Optional(
                CONF_CURRENCY, default=defaults.get(CONF_CURRENCY)
            ): _optional_string,
        }
    )


def _unique_id(data: dict[str, Any]) -> str:
    """Return a stable id for one instrument configuration."""
    if data[CONF_ID] == 0:
        return f"0_{data.get(CONF_NAME) or ''}_{data.get(CONF_CURRENCY) or ''}"
    conversion = data.get(CONF_CONVERSION_CURRENCY) or 0
    invert = int(bool(data.get(CONF_INVERT_CONVERSION_CURRENCY)))
    currency = data.get(CONF_CURRENCY) or ""
    return f"{data[CONF_ID]}_{conversion}_{invert}_{currency}"


class AvanzaStockConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle the Avanza Stock config flow."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None):
        """Add an instrument."""
        errors: dict[str, str] = {}

        if user_input is not None:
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

        return self.async_show_form(
            step_id="user", data_schema=_schema(), errors=errors
        )

    async def async_step_import(self, import_config: dict[str, Any]):
        """Import an existing YAML configuration."""
        result = await self.async_step_user(import_config)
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
            title = user_input.get(CONF_NAME) or self.config_entry.title
            self.hass.config_entries.async_update_entry(self.config_entry, title=title)
            return self.async_create_entry(title="", data=user_input)

        defaults = {**self.config_entry.data, **self.config_entry.options}
        return self.async_show_form(step_id="init", data_schema=_schema(defaults))
