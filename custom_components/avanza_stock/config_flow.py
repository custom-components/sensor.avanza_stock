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
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import (
    CONF_CONVERSION_CURRENCY,
    CONF_HOLDING_KEY,
    CONF_HOLDINGS,
    CONF_INVERT_CONVERSION_CURRENCY,
    CONF_PURCHASE_DATE,
    CONF_PURCHASE_PRICE,
    CONF_SHARES,
    CONF_SHOW_TRENDING_ICON,
    CONF_YAML_SOURCES,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
)
from .holdings import as_float, new_holding_key, normalize_holding

_LOGGER = logging.getLogger(__name__)

CONF_QUERY = "query"
CONF_HIT = "hit"
CONF_HOLDING = "holding"
MANUAL_ID = "__manual__"

# Passed from the YAML platform to the import step, never stored as such: the
# identity of the item, and the identities of all items of its instrument.
CONF_YAML_SOURCE = "yaml_source"
CONF_YAML_PRESENT = "yaml_present"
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


def _details_schema(
    defaults: dict[str, Any] | None = None, *, with_id: bool = True
) -> vol.Schema:
    """Return the instrument details schema.

    The validators must stay serializable: Home Assistant converts this schema
    for the frontend, and a bare function is not a supported schema type. Use
    vol.Maybe so optional fields still accept "no value" and normalize empty
    strings in _normalize_optional before storing the entry.
    """
    defaults = defaults or {}
    schema: dict[Any, Any] = {}
    if with_id:
        schema[vol.Required(CONF_ID, default=defaults.get(CONF_ID))] = cv.positive_int
    schema.update(
        {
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
    return vol.Schema(schema)


def _holding_schema(defaults: dict[str, Any] | None = None) -> vol.Schema:
    """Return the schema for one extra holding."""
    defaults = defaults or {}
    return vol.Schema(
        {
            vol.Required(CONF_NAME, default=defaults.get(CONF_NAME) or ""): cv.string,
            vol.Optional(CONF_SHARES, default=defaults.get(CONF_SHARES)): vol.Maybe(
                vol.Coerce(float)
            ),
            vol.Optional(
                CONF_PURCHASE_PRICE, default=defaults.get(CONF_PURCHASE_PRICE)
            ): vol.Maybe(vol.Coerce(float)),
            vol.Optional(
                CONF_PURCHASE_DATE, default=defaults.get(CONF_PURCHASE_DATE)
            ): vol.Maybe(cv.string),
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


def instrument_unique_id(data: dict[str, Any]) -> str:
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


def _longest_shared_run(words: list[str], instrument: list[str]) -> tuple[int, int]:
    """Return the length and the start of the longest shared word run."""
    best_length = 0
    best_start = 0
    for start in range(len(words)):
        for other in range(len(instrument)):
            length = 0
            while (
                start + length < len(words)
                and other + length < len(instrument)
                and words[start + length].casefold()
                == instrument[other + length].casefold()
            ):
                length += 1
            if length > best_length:
                best_length = length
                best_start = start
    return best_length, best_start


def _import_label(name: str, instrument_name: str) -> str:
    """Return a holding label derived from a YAML sensor name.

    Old YAML named each position after the person and the instrument, in either
    order: "Test ETF Alice", "Alice Test ETF", and the entry itself may be
    named after one person ("Alice Test ETF"). Strip the longest run of
    words the name shares with the entry title, so the label is the part that
    identifies the position on its own.
    """
    label = (name or "").strip()
    if not label:
        return instrument_name

    words = label.split()
    instrument_words = (instrument_name or "").split()
    if not instrument_words:
        return label

    length, start = _longest_shared_run(words, instrument_words)
    if not length or length == len(words):
        return label

    remainder = " ".join([*words[:start], *words[start + length :]])
    return remainder.strip(" -–—:·,") or label


def _holding_numbers(holding: dict[str, Any]) -> dict[str, Any]:
    """Return the numbers of a holding, as stored."""
    return {
        CONF_SHARES: as_float(holding.get(CONF_SHARES)),
        CONF_PURCHASE_PRICE: as_float(holding.get(CONF_PURCHASE_PRICE)),
        CONF_PURCHASE_DATE: holding.get(CONF_PURCHASE_DATE) or None,
    }


def _same_source(first: dict[str, Any], second: dict[str, Any]) -> bool:
    """Return whether two records identify the same YAML item."""
    return (first["name"], first["occurrence"]) == (
        second["name"],
        second["occurrence"],
    )


def _find_source(
    sources: list[dict[str, Any]],
    source: dict[str, Any],
    present: list[dict[str, Any]],
) -> int | None:
    """Return the index of the imported record of a YAML item.

    An unknown item with the numbers of a record that is gone from the YAML is
    that item under a new name.
    """
    for index, item in enumerate(sources):
        if _same_source(item, source):
            return index
    for index, item in enumerate(sources):
        if _holding_numbers(item) == _holding_numbers(source) and not any(
            _same_source(item, other) for other in present
        ):
            return index
    return None


def _free_label(label: str, stored: list[dict[str, Any]]) -> str:
    """Return the label, numbered if another holding already uses it."""
    used = {str(item.get(CONF_NAME) or "").casefold() for item in stored}
    candidate = label
    number = 2
    while candidate.casefold() in used:
        candidate = f"{label} {number}"
        number += 1
    return candidate


class AvanzaStockConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle the Avanza Stock config flow."""

    VERSION = 1

    async def _async_search(self, query: str) -> dict[int, dict[str, Any]] | None:
        """Search Avanza for instruments."""
        session = async_get_clientsession(self.hass)
        try:
            result = await pyavanza.search_async(session, query, SEARCH_LIMIT)
        except Exception:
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
            await self.async_set_unique_id(instrument_unique_id(user_input))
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
                except Exception:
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
        present = import_config.pop(CONF_YAML_PRESENT)
        source = {
            **import_config.pop(CONF_YAML_SOURCE),
            **_holding_numbers(import_config),
            CONF_HOLDING_KEY: "",
        }
        import_config[CONF_SCAN_INTERVAL] = _scan_interval_seconds(
            import_config.get(CONF_SCAN_INTERVAL)
        )

        existing = self._entry_for_unique_id(instrument_unique_id(import_config))
        if existing is not None:
            return self._import_holding(existing, import_config, source, present)

        import_config[CONF_YAML_SOURCES] = [source]
        result = await self.async_step_details(import_config)
        if result.get("type") == "form":
            return self.async_abort(reason="cannot_connect")
        return result

    def _entry_for_unique_id(self, unique_id: str) -> config_entries.ConfigEntry | None:
        """Return the entry for an instrument, if it is already configured."""
        for entry in self.hass.config_entries.async_entries(DOMAIN):
            if entry.unique_id == unique_id:
                return entry
        return None

    @callback
    def _import_holding(
        self,
        entry: config_entries.ConfigEntry,
        import_config: dict[str, Any],
        source: dict[str, Any],
        present: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Import a YAML item of an instrument that already has an entry.

        Older YAML configuration listed the same instrument once per person,
        with a different name, shares, and purchase details. The first item is
        the position on the entry itself and every other item becomes a holding.
        Each item is imported once and recorded by its YAML identity, never by
        the entry title or a holding label: those can be edited in the UI.
        """
        abort = self.async_abort(reason="already_configured")
        sources = list(entry.data.get(CONF_YAML_SOURCES) or ())
        options = dict(entry.options)

        index = _find_source(sources, source, present)
        if index is not None:
            # Keep the record current so that a later rename is recognized.
            source[CONF_HOLDING_KEY] = sources[index][CONF_HOLDING_KEY]
            if sources[index] == source:
                return abort
            sources[index] = source
        elif not sources:
            # The entry predates the records, so this item is its own position.
            sources.append(source)
        else:
            holding = normalize_holding(import_config)
            if holding[CONF_SHARES] is None and holding[CONF_PURCHASE_PRICE] is None:
                _LOGGER.debug(
                    "Skipping YAML item %s of %s: no holding details",
                    source["name"],
                    entry.title,
                )
                return abort

            label = "Holding"
            if source["name"]:
                label = _import_label(source["name"], sources[0]["name"] or entry.title)
            stored = [
                item
                for item in options.get(CONF_HOLDINGS) or ()
                if isinstance(item, dict)
            ]
            claimed = {item[CONF_HOLDING_KEY] for item in sources}
            # A holding that was already added by hand is linked, not repeated.
            for item in stored:
                if (
                    str(item.get(CONF_NAME) or "").casefold() == label.casefold()
                    and item.get(CONF_HOLDING_KEY) not in claimed
                    and _holding_numbers(item) == _holding_numbers(source)
                ):
                    holding = item
                    break
            else:
                holding[CONF_NAME] = _free_label(label, stored)
                options[CONF_HOLDINGS] = [*stored, holding]
                _LOGGER.info(
                    "Imported %s as a holding of %s from YAML",
                    holding[CONF_NAME],
                    entry.title,
                )
            source[CONF_HOLDING_KEY] = holding[CONF_HOLDING_KEY]
            sources.append(source)

        self.hass.config_entries.async_update_entry(
            entry, data={**entry.data, CONF_YAML_SOURCES: sources}, options=options
        )
        return abort

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        """Return the options flow."""
        return AvanzaStockOptionsFlow()


class AvanzaStockOptionsFlow(config_entries.OptionsFlow):
    """Manage the instrument settings and the holdings of the instrument."""

    def __init__(self) -> None:
        """Initialize the options flow."""
        self._config: dict[str, Any] = {}
        self._holdings: list[dict[str, Any]] = []
        self._title: str | None = None
        self._holding_key: str | None = None
        self._removed: list[str] = []
        self._loaded = False

    @property
    def _menu_options(self) -> list[str]:
        """Return the options flow menu."""
        menu = ["instrument", "add_holding"]
        if self._holdings:
            menu += ["edit_holding", "remove_holding"]
        return [*menu, "save"]

    def _load(self) -> None:
        """Load the stored settings and holdings once."""
        config = {**self.config_entry.data, **self.config_entry.options}
        self._holdings = [
            normalize_holding(item)
            for item in config.get(CONF_HOLDINGS) or ()
            if isinstance(item, dict)
        ]
        self._config = {
            key: value
            for key, value in config.items()
            if key not in (CONF_HOLDINGS, CONF_YAML_SOURCES)
        }
        self._loaded = True

    def _holding_labels(self) -> dict[str, str]:
        """Return the selectable holdings, keyed by holding key."""
        return {
            str(holding[CONF_HOLDING_KEY]): str(
                holding.get(CONF_NAME) or holding[CONF_HOLDING_KEY]
            )
            for holding in self._holdings
        }

    def _find_holding(self, key: str | None) -> dict[str, Any] | None:
        """Return a pending holding by key."""
        for holding in self._holdings:
            if holding[CONF_HOLDING_KEY] == key:
                return holding
        return None

    def _validate_holding(
        self, holding: dict[str, Any], key: str | None = None
    ) -> dict[str, str]:
        """Return the validation errors of one holding."""
        errors: dict[str, str] = {}
        label = holding.get(CONF_NAME)
        if not label:
            errors[CONF_NAME] = "name_required"
        else:
            for other in self._holdings:
                if other[CONF_HOLDING_KEY] == key:
                    continue
                if str(other.get(CONF_NAME) or "").casefold() == label.casefold():
                    errors[CONF_NAME] = "name_exists"
                    break
        if (
            holding.get(CONF_SHARES) is None
            and holding.get(CONF_PURCHASE_PRICE) is None
        ):
            errors["base"] = "holding_empty"
        return errors

    @callback
    def _remove_holding_entities(self) -> None:
        """Remove the entities and the device of the removed holdings."""
        if not self._removed:
            return

        entry_id = self.config_entry.entry_id
        entity_registry = er.async_get(self.hass)
        device_registry = dr.async_get(self.hass)
        entities = er.async_entries_for_config_entry(entity_registry, entry_id)
        for key in self._removed:
            prefix = f"{entry_id}_{key}_"
            for item in entities:
                if item.unique_id and item.unique_id.startswith(prefix):
                    entity_registry.async_remove(item.entity_id)
            identifier = (DOMAIN, f"{entry_id}_{key}")
            if hasattr(device_registry, "async_get_device_by_identifier"):
                device = device_registry.async_get_device_by_identifier(
                    identifier, entry_id
                )
            else:
                device = device_registry.async_get_device(identifiers={identifier})
            if device is not None:
                device_registry.async_remove_device(device.id)
        self._removed = []

    async def async_step_init(self, user_input: dict[str, Any] | None = None):
        """Show the management menu."""
        if not self._loaded:
            self._load()
        return self.async_show_menu(step_id="init", menu_options=self._menu_options)

    async def async_step_instrument(self, user_input: dict[str, Any] | None = None):
        """Edit the instrument and the holding stored on the entry."""
        if user_input is not None:
            data = _normalize_optional(user_input)
            self._config.update(data)
            self._title = data.get(CONF_NAME) or self.config_entry.title
            return await self.async_step_init()

        return self.async_show_form(
            step_id="instrument",
            data_schema=_details_schema(self._config, with_id=False),
        )

    async def async_step_add_holding(self, user_input: dict[str, Any] | None = None):
        """Add a holding."""
        errors: dict[str, str] = {}
        if user_input is not None:
            holding = normalize_holding(user_input, key=new_holding_key())
            errors = self._validate_holding(holding)
            if not errors:
                self._holdings.append(holding)
                return await self.async_step_init()

        return self.async_show_form(
            step_id="add_holding",
            data_schema=_holding_schema(user_input),
            errors=errors,
        )

    async def async_step_edit_holding(self, user_input: dict[str, Any] | None = None):
        """Select the holding to edit."""
        if not self._holdings:
            return self.async_abort(reason="no_holdings")
        if user_input is not None:
            self._holding_key = user_input[CONF_HOLDING]
            return await self.async_step_edit_details()

        return self.async_show_form(
            step_id="edit_holding",
            data_schema=vol.Schema(
                {vol.Required(CONF_HOLDING): vol.In(self._holding_labels())}
            ),
        )

    async def async_step_edit_details(self, user_input: dict[str, Any] | None = None):
        """Edit the selected holding."""
        errors: dict[str, str] = {}
        holding = self._find_holding(self._holding_key)
        if holding is None:
            return self.async_abort(reason="no_holdings")

        key = str(holding[CONF_HOLDING_KEY])
        if user_input is not None:
            updated = normalize_holding(user_input, key=key)
            errors = self._validate_holding(updated, key=key)
            if not errors:
                self._holdings[self._holdings.index(holding)] = updated
                return await self.async_step_init()
            holding = updated

        return self.async_show_form(
            step_id="edit_details",
            data_schema=_holding_schema(holding),
            errors=errors,
        )

    async def async_step_remove_holding(self, user_input: dict[str, Any] | None = None):
        """Remove a holding."""
        if not self._holdings:
            return self.async_abort(reason="no_holdings")
        if user_input is not None:
            key = user_input[CONF_HOLDING]
            self._holdings = [
                holding
                for holding in self._holdings
                if holding[CONF_HOLDING_KEY] != key
            ]
            self._removed.append(key)
            return await self.async_step_init()

        return self.async_show_form(
            step_id="remove_holding",
            data_schema=vol.Schema(
                {vol.Required(CONF_HOLDING): vol.In(self._holding_labels())}
            ),
        )

    async def async_step_save(self, user_input: dict[str, Any] | None = None):
        """Store the settings and the holdings."""
        self._remove_holding_entities()
        options = {**self._config, CONF_HOLDINGS: self._holdings}
        updates: dict[str, Any] = {"options": options}
        if self._title and self._title != self.config_entry.title:
            updates["title"] = self._title
        self.hass.config_entries.async_update_entry(self.config_entry, **updates)
        return self.async_create_entry(title="", data=options)
