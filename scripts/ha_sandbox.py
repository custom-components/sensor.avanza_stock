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
from datetime import timedelta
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

import custom_components.avanza_stock.config_flow as config_flow  # noqa: E402
import custom_components.avanza_stock.coordinator as coordinator  # noqa: E402
import custom_components.avanza_stock.sensor as sensor  # noqa: E402
from custom_components.avanza_stock.const import (  # noqa: E402
    CONF_PURCHASE_PRICE,
    CONF_SHARES,
    DOMAIN,
)

STOCK_ID = 5361
ETF_ID = 12251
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

    def registry_entries(self, entry: Any) -> list[Any]:
        """Return registry entries belonging to a config entry."""
        registry = er.async_get(self.hass)
        prefix = f"{entry.entry_id}_"
        return [
            item
            for item in registry.entities.values()
            if item.platform == DOMAIN
            and item.unique_id is not None
            and item.unique_id.startswith(prefix)
        ]

    def expected_keys(self, entry: Any) -> tuple[set[str], set[str]]:
        """Return all expected keys and the expected default-enabled keys."""
        config = {**entry.data, **entry.options}
        shares = config.get(CONF_SHARES)
        purchase_price = config.get(CONF_PURCHASE_PRICE)

        expected: set[str] = set()
        enabled: set[str] = set()
        for description in sensor.SENSOR_TYPES:
            if description.requires_shares and shares is None:
                continue
            if description.requires_purchase_price and purchase_price is None:
                continue
            expected.add(description.key)
            if description.entity_registry_enabled_default:
                enabled.add(description.key)
        return expected, enabled

    def assert_entity_shape(self, entry: Any) -> None:
        """Assert registry entries, defaults, and attributes match descriptions."""
        expected, expected_enabled = self.expected_keys(entry)
        prefix = f"{entry.entry_id}_"
        registered = self.registry_entries(entry)
        keys = {item.unique_id.removeprefix(prefix) for item in registered}
        enabled = {
            item.unique_id.removeprefix(prefix)
            for item in registered
            if item.disabled_by is None
        }

        check(
            keys == expected,
            f"entity keys differ: missing={expected - keys} extra={keys - expected}",
        )
        check(
            enabled == expected_enabled,
            f"enabled defaults differ: missing={expected_enabled - enabled} extra={enabled - expected_enabled}",
        )

        for item in registered:
            state = self.hass.states.get(item.entity_id)
            if state is None:
                continue
            extra = set(state.attributes) - ALLOWED_ATTRIBUTES
            check(not extra, f"{item.entity_id} has custom attributes: {sorted(extra)}")

    def assert_state(self, entry: Any, key: str) -> Any:
        """Return a state and assert it exists."""
        registry = er.async_get(self.hass)
        entity_id = registry.async_get_entity_id(
            "sensor", DOMAIN, f"{entry.entry_id}_{key}"
        )
        check(entity_id is not None, f"missing entity {key}")
        state = self.hass.states.get(entity_id)
        check(state is not None, f"missing state for {entity_id}")
        return state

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
        options = await self.configure_options(
            options,
            {
                "id": STOCK_ID,
                "name": entry.title,
                "shares": 20,
                "purchase_price": 250,
                "scan_interval": 600,
            },
        )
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
        """Exercise the YAML import path and deprecated keys."""
        await sensor.async_setup_platform(
            self.hass,
            {
                "stock": ETF_ID,
                "name": "Test ETF",
                "shares": 2,
                "monitored_conditions": ["change"],
                "show_trending_icon": True,
                "scan_interval": timedelta(minutes=5),
            },
            lambda entities: None,
        )
        await self.hass.async_block_till_done()

        entry = self.entry(ETF_ID)
        check("monitored_conditions" not in entry.data, "deprecated key was stored")
        check(entry.data.get("show_trending_icon") is True, "trending icon lost")
        check(entry.data.get(CONF_SCAN_INTERVAL) == 300, "YAML scan interval lost")
        self.assert_update_interval(entry, 300)
        self.assert_entity_shape(entry)
        check(float(self.assert_state(entry, "price").state) > 0, "ETF price")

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

    async def run(self, scenario: str) -> None:
        """Run one or all scenarios."""
        await self.start()
        try:
            self.assert_translations()
            scenarios = (
                ["search", "manual", "yaml"] if scenario == "all" else [scenario]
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
        choices=("search", "manual", "yaml", "all"),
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
