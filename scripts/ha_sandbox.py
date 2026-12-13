"""Run the Avanza Stock integration in an isolated Home Assistant sandbox.

This is a development harness, not part of the integration. It loads the
component into a minimal Home Assistant instance, drives the real config flow,
and asserts the resulting entries, entities, and values.

Usage:
    python scripts/ha_sandbox.py --scenario all
"""

from __future__ import annotations

import argparse
import asyncio
import json
import shutil
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import aiohttp
import voluptuous_serialize
from homeassistant import loader
from homeassistant.config_entries import ConfigEntries
from homeassistant.const import CONF_SCAN_INTERVAL
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from custom_components.avanza_stock import (  # noqa: E402
    config_flow,
    coordinator,
    sensor,
)
from custom_components.avanza_stock.const import (  # noqa: E402
    CONF_HOLDING_KEY,
    CONF_HOLDINGS,
    CONF_SHARES,
    DOMAIN,
)
from custom_components.avanza_stock.holdings import (  # noqa: E402
    Holding,
    parse_holdings,
)

STOCK_ID = 5361
ETF_ID = 12251
FUND_ID = 325406
DEFAULT_CONFIG_DIR = Path("/tmp/ha-avanza-config")
ALLOWED_ATTRIBUTES = {
    "friendly_name",
    "icon",
    "unit_of_measurement",
    "device_class",
    "state_class",
}


def check(condition: Any, message: str) -> None:
    """Raise a readable assertion error."""
    if not condition:
        raise AssertionError(message)


class Sandbox:
    """Minimal Home Assistant sandbox for this integration."""

    def __init__(self, config_dir: Path) -> None:
        """Initialize the sandbox."""
        temp_dir = Path(tempfile.gettempdir()).resolve()
        resolved = config_dir.resolve()
        if temp_dir not in resolved.parents:
            raise SystemExit(f"Refusing to modify non-temp config dir: {resolved}")
        self.config_dir = resolved
        self.hass: HomeAssistant | None = None
        self.session: aiohttp.ClientSession | None = None

    async def start(self) -> None:
        """Start a fresh Home Assistant instance."""
        shutil.rmtree(self.config_dir / ".storage", ignore_errors=True)
        custom_components = self.config_dir / "custom_components"
        custom_components.mkdir(parents=True, exist_ok=True)
        (self.config_dir / "configuration.yaml").touch()

        link = custom_components / "avanza_stock"
        if link.is_symlink() or link.exists():
            if link.is_symlink():
                link.unlink()
            else:
                shutil.rmtree(link)
        link.symlink_to(ROOT / "custom_components" / "avanza_stock")

        hass = HomeAssistant(str(self.config_dir))
        loader.async_setup(hass)
        hass.config_entries = ConfigEntries(hass, {})
        self.hass = hass

        self.session = aiohttp.ClientSession()
        config_flow.async_get_clientsession = lambda _: self.session
        coordinator.async_get_clientsession = lambda _: self.session

        await hass.async_start()
        await er.async_get(hass).async_load()
        await dr.async_get(hass).async_load()

    async def stop(self) -> None:
        """Stop the sandbox."""
        if self.session is not None:
            await self.session.close()
        if self.hass is not None:
            await self.hass.async_stop()

    def assert_serializable(self, flow: dict[str, Any]) -> None:
        """Assert a form schema can be serialized for the frontend."""
        if (data_schema := flow.get("data_schema")) is not None:
            voluptuous_serialize.convert(
                data_schema, custom_serializer=cv.custom_serializer
            )

    async def new_flow(self) -> dict[str, Any]:
        """Start a user config flow."""
        check(self.hass is not None, "sandbox not started")
        flow = await self.hass.config_entries.flow.async_init(
            DOMAIN, context={"source": "user"}
        )
        self.assert_serializable(flow)
        return flow

    async def configure(
        self, flow: dict[str, Any], data: dict[str, Any]
    ) -> dict[str, Any]:
        """Configure the current config flow step."""
        check(self.hass is not None, "sandbox not started")
        flow = await self.hass.config_entries.flow.async_configure(
            flow["flow_id"], data
        )
        self.assert_serializable(flow)
        return flow

    async def configure_options(
        self, flow: dict[str, Any], data: dict[str, Any]
    ) -> dict[str, Any]:
        """Configure the current options flow step."""
        check(self.hass is not None, "sandbox not started")
        flow = await self.hass.config_entries.options.async_configure(
            flow["flow_id"], data
        )
        self.assert_serializable(flow)
        return flow

    async def search_and_select(self, query: str, orderbook_id: int) -> dict[str, Any]:
        """Walk menu -> search -> select and return the details form result."""
        flow = await self.new_flow()
        check(flow["type"] == "menu", f"expected menu, got {flow['type']}")

        flow = await self.configure(flow, {"next_step_id": "search"})
        check(flow.get("step_id") == "search", f"expected search step, got {flow}")

        flow = await self.configure(flow, {"query": query})
        check(flow.get("step_id") == "select", f"search failed: {flow}")

        flow = await self.configure(flow, {"hit": str(orderbook_id)})
        check(
            flow.get("step_id") == "details",
            f"search result {orderbook_id} not found for {query!r}",
        )
        return flow

    def entry(self, orderbook_id: int) -> Any:
        """Return the config entry for an instrument id."""
        check(self.hass is not None, "sandbox not started")
        for entry in self.hass.config_entries.async_entries(DOMAIN):
            if entry.data.get("id") == orderbook_id:
                return entry
        raise AssertionError(f"no config entry for instrument {orderbook_id}")

    def assert_update_interval(self, entry: Any, seconds: int) -> None:
        """Assert the coordinator uses the configured update interval."""
        check(self.hass is not None, "sandbox not started")
        coordinator_obj = self.hass.data[DOMAIN][entry.entry_id]
        check(
            coordinator_obj.update_interval == timedelta(seconds=seconds),
            f"update interval is {coordinator_obj.update_interval}, expected {seconds}s",
        )

    def device_entities(self, identifier: str) -> list[Any]:
        """Return the registry entries of one device of a config entry."""
        devices = dr.async_get(self.hass)
        device = devices.async_get_device(identifiers={(DOMAIN, identifier)})
        check(device is not None, f"missing device {identifier}")
        return er.async_entries_for_device(
            er.async_get(self.hass), device.id, include_disabled_entities=True
        )

    def expected_keys(self, holding: Holding, full: bool) -> tuple[set[str], set[str]]:
        """Return all expected keys and the expected default-enabled keys."""
        expected: set[str] = set()
        enabled: set[str] = set()
        for description in sensor.SENSOR_TYPES:
            if not full and not description.holding_scope:
                continue
            if description.requires_shares and holding.shares is None:
                continue
            if description.requires_purchase_price and holding.purchase_price is None:
                continue
            expected.add(description.key)
            if description.entity_registry_enabled_default:
                enabled.add(description.key)
        return expected, enabled

    def assert_device_shape(
        self, identifier: str, prefix: str, holding: Holding, full: bool
    ) -> None:
        """Assert the registry entries of one device match its descriptions."""
        expected, expected_enabled = self.expected_keys(holding, full)
        registered = self.device_entities(identifier)
        keys = {item.unique_id.removeprefix(prefix) for item in registered}
        enabled = {
            item.unique_id.removeprefix(prefix)
            for item in registered
            if item.disabled_by is None
        }

        check(
            keys == expected,
            f"entity keys differ for {identifier}: missing={expected - keys} extra={keys - expected}",
        )
        check(
            enabled == expected_enabled,
            f"enabled defaults differ for {identifier}: "
            f"missing={expected_enabled - enabled} extra={enabled - expected_enabled}",
        )

        for item in registered:
            state = self.hass.states.get(item.entity_id)
            if state is None:
                continue
            extra = set(state.attributes) - ALLOWED_ATTRIBUTES
            check(not extra, f"{item.entity_id} has custom attributes: {sorted(extra)}")

    def assert_entity_shape(self, entry: Any) -> None:
        """Assert registry entries, defaults, and attributes match descriptions."""
        coordinator = self.hass.data[DOMAIN][entry.entry_id]
        self.assert_device_shape(
            entry.entry_id,
            f"{entry.entry_id}_",
            coordinator.default_holding,
            full=True,
        )
        check(
            coordinator.holdings == parse_holdings({**entry.data, **entry.options}),
            "coordinator holdings differ from the config entry",
        )
        for holding in coordinator.holdings:
            self.assert_device_shape(
                f"{entry.entry_id}_{holding.key}",
                f"{entry.entry_id}_{holding.key}_",
                holding,
                full=False,
            )

    def assert_state(self, entry: Any, key: str) -> Any:
        """Return a state and assert it exists."""
        return self.assert_unique_state(entry, f"{entry.entry_id}_{key}")

    def assert_unique_state(self, entry: Any, unique_id: str) -> Any:
        """Return the state of one entity of an entry by unique id."""
        registry = er.async_get(self.hass)
        entity_id = registry.async_get_entity_id("sensor", DOMAIN, unique_id)
        check(entity_id is not None, f"missing entity {unique_id}")
        state = self.hass.states.get(entity_id)
        check(state is not None, f"missing state for {entity_id}")
        return state

    def holding(self, entry: Any, label: str) -> Any:
        """Return a stored holding by label."""
        for holding in entry.options.get(CONF_HOLDINGS) or ():
            if holding.get("name") == label:
                return holding
        raise AssertionError(f"no holding labelled {label!r} in {entry.options}")

    def holding_key(self, entry: Any, label: str) -> str:
        """Return the key of a stored holding by label."""
        for holding in entry.options.get(CONF_HOLDINGS) or ():
            if holding.get("name") == label:
                return holding[CONF_HOLDING_KEY]
        raise AssertionError(f"no holding labelled {label!r} in {entry.options}")

    async def scenario_search(self) -> None:
        """Exercise search, default values, options, and duplicate detection."""
        details = await self.search_and_select("Avanza Bank", STOCK_ID)
        details = await self.configure(
            details,
            {
                "id": STOCK_ID,
                "name": "Avanza Bank Holding",
                "shares": 10,
                "purchase_price": 250,
                "scan_interval": 300,
            },
        )
        check(details["type"] == "create_entry", f"create failed: {details}")

        entry = self.entry(STOCK_ID)
        await self.hass.async_block_till_done()
        check(entry.state.name == "LOADED", f"entry not loaded: {entry.state}")
        check(entry.data.get(CONF_SCAN_INTERVAL) == 300, "scan interval not stored")
        self.assert_update_interval(entry, 300)
        self.assert_entity_shape(entry)

        price = self.assert_state(entry, "price")
        check(float(price.state) > 0, f"invalid price: {price.state}")
        check(price.attributes.get("unit_of_measurement") == "SEK", "wrong price unit")
        check(
            self.assert_state(entry, "change_percent").attributes.get(
                "unit_of_measurement"
            )
            == "%",
            "wrong change percent unit",
        )

        price_value = float(price.state)
        options = await self.hass.config_entries.options.async_init(entry.entry_id)
        self.assert_serializable(options)
        check(
            options["type"] == "menu",
            f"options flow does not start with a menu: {options}",
        )
        options = await self.configure_options(options, {"next_step_id": "instrument"})
        check(
            options.get("step_id") == "instrument",
            f"instrument step failed: {options}",
        )
        self.assert_serializable(options)
        options = await self.configure_options(
            options,
            {
                "name": entry.title,
                "shares": 20,
                "purchase_price": 250,
                "scan_interval": 600,
            },
        )
        check(options["type"] == "menu", f"expected the menu after saving: {options}")
        options = await self.configure_options(options, {"next_step_id": "save"})
        check(options["type"] == "create_entry", f"options failed: {options}")
        await self.hass.async_block_till_done()
        check(entry.options.get(CONF_SCAN_INTERVAL) == 600, "option not stored")
        self.assert_update_interval(entry, 600)

        total = float(self.assert_state(entry, "total_value").state)
        check(
            abs(total - price_value * 20) < 0.01,
            f"total value {total} does not match price {price_value} x 20",
        )

        duplicate = await self.search_and_select("Avanza Bank", STOCK_ID)
        duplicate = await self.configure(duplicate, {"id": STOCK_ID})
        check(
            duplicate["type"] == "abort"
            and duplicate.get("reason") == "already_configured",
            f"duplicate not aborted: {duplicate}",
        )

    async def scenario_holdings(self) -> None:
        """Track several people's holdings of one instrument."""
        details = await self.search_and_select("Spiltan", FUND_ID)
        details = await self.configure(
            details,
            {
                "id": FUND_ID,
                "name": "Avanza Holdings",
                "shares": 10,
                "purchase_price": 250,
            },
        )
        check(details["type"] == "create_entry", f"create failed: {details}")

        entry = self.entry(FUND_ID)
        await self.hass.async_block_till_done()
        self.assert_entity_shape(entry)
        price = float(self.assert_state(entry, "price").state)

        options = await self.hass.config_entries.options.async_init(entry.entry_id)
        options = await self.configure_options(options, {"next_step_id": "add_holding"})
        check(options.get("step_id") == "add_holding", f"add step failed: {options}")
        self.assert_serializable(options)
        options = await self.configure_options(
            options,
            {
                "name": "Alice",
                "shares": 5,
                "purchase_price": 200,
                "purchase_date": "2020-01-02",
            },
        )
        check(
            options["type"] == "menu",
            f"adding a holding did not return to the menu: {options}",
        )
        options = await self.configure_options(options, {"next_step_id": "add_holding"})
        options = await self.configure_options(
            options, {"name": "Carol", "shares": 2.5, "purchase_price": 300}
        )
        check(options["type"] == "menu", f"second holding failed: {options}")

        options = await self.configure_options(options, {"next_step_id": "add_holding"})
        duplicate = await self.configure_options(
            options, {"name": "alice", "shares": 1}
        )
        check(
            duplicate.get("errors", {}).get("name") == "name_exists",
            f"duplicate holding name not rejected: {duplicate}",
        )
        empty = await self.configure_options(
            duplicate, {"name": "Bob", "shares": None, "purchase_price": None}
        )
        check(
            empty.get("errors", {}).get("base") == "holding_empty",
            f"holding without numbers not rejected: {empty}",
        )
        unnamed = await self.configure_options(empty, {"name": "", "shares": 1})
        check(
            unnamed.get("errors", {}).get("name") == "name_required",
            f"holding without a name not rejected: {unnamed}",
        )
        options = await self.configure_options(unnamed, {"name": "Bob", "shares": 1})
        check(options["type"] == "menu", f"third holding failed: {options}")

        saved = await self.configure_options(options, {"next_step_id": "save"})
        check(saved["type"] == "create_entry", f"save failed: {saved}")
        await self.hass.async_block_till_done()

        check(
            len(entry.options.get(CONF_HOLDINGS) or ()) == 3,
            f"expected three holdings, got {entry.options.get(CONF_HOLDINGS)}",
        )
        self.assert_entity_shape(entry)

        alice = self.holding_key(entry, "Alice")
        devices = dr.async_get(self.hass)
        parent = devices.async_get_device(identifiers={(DOMAIN, entry.entry_id)})
        holding_device = devices.async_get_device(
            identifiers={(DOMAIN, f"{entry.entry_id}_{alice}")}
        )
        check(parent is not None, "missing instrument device")
        check(holding_device is not None, "missing holding device")
        check(
            holding_device.name == "Avanza Holdings (Alice)",
            f"unexpected holding device name {holding_device.name!r}",
        )
        check(
            holding_device.via_device_id == parent.id,
            "holding device is not connected to the instrument device",
        )

        total = float(
            self.assert_unique_state(
                entry, f"{entry.entry_id}_{alice}_total_value"
            ).state
        )
        check(
            abs(total - price * 5) < 0.01,
            f"Alice total value {total} does not match {price} x 5",
        )
        profit = float(
            self.assert_unique_state(
                entry, f"{entry.entry_id}_{alice}_total_profit_loss"
            ).state
        )
        check(
            abs(profit - 5 * (price - 200)) < 0.01,
            f"Alice total profit/loss {profit} is wrong",
        )
        coordinator = self.hass.data[DOMAIN][entry.entry_id]
        check(
            coordinator.holding_values[alice].get("purchase_date") == date(2020, 1, 2),
            f"holding purchase date not parsed: {coordinator.holding_values[alice]}",
        )
        check(
            er.async_get(self.hass).async_get_entity_id(
                "sensor", DOMAIN, f"{entry.entry_id}_{alice}_purchase_date"
            )
            is not None,
            "holding purchase date entity is missing",
        )

        options = await self.hass.config_entries.options.async_init(entry.entry_id)
        options = await self.configure_options(
            options, {"next_step_id": "edit_holding"}
        )
        check(
            options.get("step_id") == "edit_holding", f"edit select failed: {options}"
        )
        options = await self.configure_options(options, {"holding": alice})
        check(options.get("step_id") == "edit_details", f"edit form failed: {options}")
        options = await self.configure_options(
            options,
            {
                "name": "Alice",
                "shares": 8,
                "purchase_price": 200,
                "purchase_date": None,
            },
        )
        options = await self.configure_options(options, {"next_step_id": "save"})
        check(options["type"] == "create_entry", f"edit save failed: {options}")
        await self.hass.async_block_till_done()

        check(
            self.holding_key(entry, "Alice") == alice,
            "editing a holding changed its key",
        )
        total = float(
            self.assert_unique_state(
                entry, f"{entry.entry_id}_{alice}_total_value"
            ).state
        )
        check(
            abs(total - price * 8) < 0.01,
            f"edited total value {total} does not match {price} x 8",
        )
        coordinator = self.hass.data[DOMAIN][entry.entry_id]
        check(
            coordinator.holding_values[alice].get("purchase_date") is None,
            "clearing the purchase date did not take effect",
        )

        options = await self.hass.config_entries.options.async_init(entry.entry_id)
        options = await self.configure_options(
            options, {"next_step_id": "remove_holding"}
        )
        check(
            options.get("step_id") == "remove_holding",
            f"remove select failed: {options}",
        )
        options = await self.configure_options(options, {"holding": alice})
        options = await self.configure_options(options, {"next_step_id": "save"})
        check(options["type"] == "create_entry", f"remove save failed: {options}")
        await self.hass.async_block_till_done()

        check(
            len(entry.options.get(CONF_HOLDINGS) or ()) == 2,
            f"holding not removed: {entry.options.get(CONF_HOLDINGS)}",
        )
        check(
            devices.async_get_device(
                identifiers={(DOMAIN, f"{entry.entry_id}_{alice}")}
            )
            is None,
            "removed holding device still registered",
        )
        registry = er.async_get(self.hass)
        check(
            registry.async_get_entity_id(
                "sensor", DOMAIN, f"{entry.entry_id}_{alice}_total_value"
            )
            is None,
            "removed holding entities still registered",
        )
        carol = self.holding_key(entry, "Carol")
        self.assert_unique_state(entry, f"{entry.entry_id}_{carol}_total_value")
        self.assert_entity_shape(entry)

    async def scenario_manual(self) -> None:
        """Exercise the manual holding path."""
        flow = await self.new_flow()
        flow = await self.configure(flow, {"next_step_id": "manual"})
        check(flow.get("step_id") == "details", f"manual step failed: {flow}")

        flow = await self.configure(
            flow,
            {
                "id": 0,
                "name": "Manual holding",
                "shares": 2,
                "purchase_price": 600,
                "currency": "SEK",
            },
        )
        check(flow["type"] == "create_entry", f"manual create failed: {flow}")

        entry = self.entry(0)
        await self.hass.async_block_till_done()
        self.assert_entity_shape(entry)
        check(float(self.assert_state(entry, "price").state) == 600.0, "manual price")
        check(
            float(self.assert_state(entry, "total_value").state) == 1200.0,
            "manual total value",
        )

        missing = await self.new_flow()
        missing = await self.configure(missing, {"next_step_id": "manual"})
        missing = await self.configure(missing, {"id": 0, "name": "Other"})
        check(
            missing.get("errors", {}).get("base") == "purchase_price_required",
            f"manual validation failed: {missing}",
        )

    async def scenario_yaml(self) -> None:
        """Exercise the YAML import path, deprecated keys, and repeated stocks."""
        yaml_config = {
            # The first item names the entry, here after one person. The repeats
            # either keep the person first or put her after the instrument, which
            # is how the old YAML of this integration looks.
            "stock": [
                {
                    "id": ETF_ID,
                    "name": "Test ETF Alice",
                    "shares": 2,
                },
                {
                    "id": ETF_ID,
                    "name": "Bob Test ETF",
                    "shares": 5,
                    "purchase_price": 50,
                },
                {
                    "id": ETF_ID,
                    "name": "Test ETF Carol",
                    "shares": 3,
                    "purchase_price": 100,
                    "purchase_date": "2020-01-02",
                },
            ],
            "monitored_conditions": ["change"],
            "show_trending_icon": True,
            "scan_interval": timedelta(minutes=5),
        }
        await sensor.async_setup_platform(self.hass, yaml_config, lambda entities: None)
        await self.hass.async_block_till_done()

        entry = self.entry(ETF_ID)
        check("monitored_conditions" not in entry.data, "deprecated key was stored")
        check(entry.data.get("show_trending_icon") is True, "trending icon lost")
        check(entry.data.get(CONF_SCAN_INTERVAL) == 300, "YAML scan interval lost")
        self.assert_update_interval(entry, 300)
        self.assert_entity_shape(entry)
        check(float(self.assert_state(entry, "price").state) > 0, "ETF price")

        check(
            entry.title == "Test ETF Alice",
            f"unexpected entry title {entry.title!r}",
        )
        holdings = entry.options.get(CONF_HOLDINGS) or ()
        check(len(holdings) == 2, f"repeated YAML stocks were not migrated: {holdings}")
        bob = self.holding(entry, "Bob")
        carol = self.holding(entry, "Carol")
        check(bob.get(CONF_SHARES) == 5.0, f"holding shares lost: {bob}")
        check(carol.get(CONF_SHARES) == 3.0, f"holding shares lost: {carol}")
        self.assert_unique_state(
            entry, f"{entry.entry_id}_{bob[CONF_HOLDING_KEY]}_total_value"
        )
        self.assert_unique_state(
            entry, f"{entry.entry_id}_{carol[CONF_HOLDING_KEY]}_total_value"
        )

        # A second YAML import, as on every restart, must not duplicate holdings.
        await sensor.async_setup_platform(self.hass, yaml_config, lambda entities: None)
        await self.hass.async_block_till_done()
        check(
            len(entry.options.get(CONF_HOLDINGS) or ()) == 2,
            f"YAML import is not idempotent: {entry.options.get(CONF_HOLDINGS)}",
        )
        same_instrument = [
            item
            for item in self.hass.config_entries.async_entries(DOMAIN)
            if item.unique_id == entry.unique_id
        ]
        check(
            same_instrument == [entry],
            f"YAML import created a second entry: {same_instrument}",
        )

        # Editing the YAML must update the holding instead of adding a second one.
        edited = {
            **yaml_config,
            "stock": [
                yaml_config["stock"][0],
                {**yaml_config["stock"][1], "shares": 4},
                yaml_config["stock"][2],
            ],
        }
        await sensor.async_setup_platform(self.hass, edited, lambda entities: None)
        await self.hass.async_block_till_done()
        holdings = entry.options.get(CONF_HOLDINGS) or ()
        check(len(holdings) == 2, f"YAML edit duplicated a holding: {holdings}")
        check(
            self.holding(entry, "Bob")[CONF_HOLDING_KEY] == bob[CONF_HOLDING_KEY],
            "YAML edit replaced the holding key and lost its history",
        )
        check(
            self.holding(entry, "Bob").get(CONF_SHARES) == 4.0,
            f"YAML edit was not applied: {holdings}",
        )
        check(
            self.holding(entry, "Carol")[CONF_HOLDING_KEY] == carol[CONF_HOLDING_KEY],
            "editing one holding replaced another",
        )

        # Editing the item that created the entry updates its default holding.
        coordinator = self.hass.data[DOMAIN][entry.entry_id]
        check(
            coordinator.shares == 2.0,
            f"unexpected default holding shares: {coordinator.shares}",
        )
        default_edited = {
            **yaml_config,
            "stock": [{**yaml_config["stock"][0], "shares": 7}, *edited["stock"][1:]],
        }
        await sensor.async_setup_platform(
            self.hass, default_edited, lambda entities: None
        )
        await self.hass.async_block_till_done()
        check(
            self.hass.data[DOMAIN][entry.entry_id].shares == 7.0,
            "the YAML edit of the default holding was not applied",
        )
        self.assert_entity_shape(self.entry(ETF_ID))
        check(
            len(self.entry(ETF_ID).options.get(CONF_HOLDINGS) or ()) == 2,
            "editing the default holding duplicated the YAML holdings",
        )

    def assert_translations(self) -> None:
        """Assert descriptions and translations cover the same keys."""
        translations = json.loads(
            (
                ROOT / "custom_components" / "avanza_stock" / "translations" / "en.json"
            ).read_text()
        )
        names = set(translations["entity"]["sensor"])
        keys = {description.key for description in sensor.SENSOR_TYPES}
        check(
            keys == names,
            f"translation mismatch: missing={keys - names} extra={names - keys}",
        )
        for step in ("user", "search", "select", "details"):
            check(step in translations["config"]["step"], f"missing config step {step}")
        options = translations["options"]["step"]
        for step in (
            "init",
            "instrument",
            "add_holding",
            "edit_holding",
            "edit_details",
            "remove_holding",
        ):
            check(step in options, f"missing options step {step}")
        for name in (
            "instrument",
            "add_holding",
            "edit_holding",
            "remove_holding",
            "save",
        ):
            check(
                name in options["init"]["menu_options"],
                f"missing options menu entry {name}",
            )

    async def run(self, scenario: str) -> None:
        """Run one or all scenarios."""
        await self.start()
        try:
            self.assert_translations()
            scenarios = (
                ["search", "holdings", "manual", "yaml"]
                if scenario == "all"
                else [scenario]
            )
            for name in scenarios:
                await getattr(self, f"scenario_{name}")()
                print(f"PASS {name}")
        finally:
            await self.stop()


def main() -> int:
    """Run the sandbox."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--scenario",
        choices=("search", "holdings", "manual", "yaml", "all"),
        default="all",
    )
    parser.add_argument("--config-dir", type=Path, default=DEFAULT_CONFIG_DIR)
    args = parser.parse_args()

    try:
        asyncio.run(Sandbox(args.config_dir).run(args.scenario))
    except Exception as exc:  # noqa: BLE001
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
