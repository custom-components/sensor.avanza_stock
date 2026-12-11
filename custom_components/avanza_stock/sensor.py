"""Sensor platform for the Avanza Stock integration."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.components.sensor import (
    PLATFORM_SCHEMA,
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    CONF_CURRENCY,
    CONF_ID,
    CONF_MONITORED_CONDITIONS,
    CONF_NAME,
    CONF_SCAN_INTERVAL,
    EntityCategory,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
    CONF_CONVERSION_CURRENCY,
    CONF_INVERT_CONVERSION_CURRENCY,
    CONF_PURCHASE_DATE,
    CONF_PURCHASE_PRICE,
    CONF_SHARES,
    CONF_SHOW_TRENDING_ICON,
    CONF_STOCK,
    DOMAIN,
)
from .coordinator import AvanzaDataUpdateCoordinator

_LOGGER = logging.getLogger(__name__)

STOCK_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_ID): cv.positive_int,
        vol.Optional(CONF_NAME): cv.string,
        vol.Optional(CONF_SHARES): vol.Coerce(float),
        vol.Optional(CONF_PURCHASE_DATE): cv.string,
        vol.Optional(CONF_PURCHASE_PRICE): vol.Coerce(float),
        vol.Optional(CONF_CONVERSION_CURRENCY): cv.positive_int,
        vol.Optional(CONF_INVERT_CONVERSION_CURRENCY, default=False): cv.boolean,
        vol.Optional(CONF_CURRENCY): cv.string,
    }
)

PLATFORM_SCHEMA = PLATFORM_SCHEMA.extend(
    {
        vol.Required(CONF_STOCK): vol.Any(
            cv.positive_int, vol.All(cv.ensure_list, [STOCK_SCHEMA])
        ),
        vol.Optional(CONF_NAME): cv.string,
        vol.Optional(CONF_SHARES): vol.Coerce(float),
        vol.Optional(CONF_PURCHASE_DATE): cv.string,
        vol.Optional(CONF_PURCHASE_PRICE): vol.Coerce(float),
        vol.Optional(CONF_CONVERSION_CURRENCY): cv.positive_int,
        vol.Optional(CONF_INVERT_CONVERSION_CURRENCY, default=False): cv.boolean,
        vol.Optional(CONF_CURRENCY): cv.string,
        # Deprecated keys, accepted so existing YAML keeps loading.
        vol.Optional(CONF_MONITORED_CONDITIONS): object,
        vol.Optional(CONF_SHOW_TRENDING_ICON): cv.boolean,
    }
)


@dataclass(frozen=True, kw_only=True)
class AvanzaStockSensorEntityDescription(SensorEntityDescription):
    """Description of an Avanza Stock sensor."""

    value_fn: Callable[[dict[str, Any]], Any]
    requires_shares: bool = False
    requires_purchase_price: bool = False


def _sensor(
    key: str,
    name: str,
    *,
    device_class: SensorDeviceClass | None = None,
    state_class: SensorStateClass | None = None,
    unit: str | None = None,
    icon: str | None = None,
    enabled_default: bool = True,
    diagnostic: bool = False,
    requires_shares: bool = False,
    requires_purchase_price: bool = False,
) -> AvanzaStockSensorEntityDescription:
    """Create a sensor description."""
    return AvanzaStockSensorEntityDescription(
        key=key,
        translation_key=key,
        name=name,
        device_class=device_class,
        state_class=state_class,
        native_unit_of_measurement=unit,
        icon=icon,
        entity_registry_enabled_default=enabled_default,
        entity_category=EntityCategory.DIAGNOSTIC if diagnostic else None,
        value_fn=lambda values: values.get(key),
        requires_shares=requires_shares,
        requires_purchase_price=requires_purchase_price,
    )


_PERIOD_NAMES = {
    "one_day": "one day",
    "one_week": "one week",
    "one_month": "one month",
    "three_months": "three months",
    "six_months": "six months",
    "start_of_year": "this year",
    "one_year": "one year",
    "three_years": "three years",
    "five_years": "five years",
    "ten_years": "ten years",
}

SENSOR_TYPES: tuple[AvanzaStockSensorEntityDescription, ...] = (
    _sensor(
        "price",
        "Price",
        device_class=SensorDeviceClass.MONETARY,
        icon="mdi:cash",
    ),
    _sensor(
        "change",
        "Change",
        device_class=SensorDeviceClass.MONETARY,
        icon="mdi:trending-up",
    ),
    _sensor(
        "change_percent",
        "Change percent",
        state_class=SensorStateClass.MEASUREMENT,
        unit="%",
        icon="mdi:percent",
    ),
    _sensor(
        "trending",
        "Trending",
        icon="mdi:trending-neutral",
        enabled_default=False,
    ),
    _sensor(
        "total_value",
        "Total value",
        device_class=SensorDeviceClass.MONETARY,
        icon="mdi:cash-multiple",
        requires_shares=True,
    ),
    _sensor(
        "total_change",
        "Total change",
        device_class=SensorDeviceClass.MONETARY,
        icon="mdi:trending-up",
        requires_shares=True,
    ),
    _sensor(
        "profit_loss",
        "Profit/loss",
        device_class=SensorDeviceClass.MONETARY,
        icon="mdi:cash-check",
        requires_purchase_price=True,
    ),
    _sensor(
        "profit_loss_percent",
        "Profit/loss percent",
        state_class=SensorStateClass.MEASUREMENT,
        unit="%",
        icon="mdi:percent",
        requires_purchase_price=True,
    ),
    _sensor(
        "total_profit_loss",
        "Total profit/loss",
        device_class=SensorDeviceClass.MONETARY,
        icon="mdi:cash-check",
        requires_shares=True,
        requires_purchase_price=True,
    ),
    _sensor(
        "purchase_price",
        "Purchase price",
        device_class=SensorDeviceClass.MONETARY,
        icon="mdi:cash",
        enabled_default=False,
        diagnostic=True,
    ),
    _sensor(
        "purchase_date",
        "Purchase date",
        device_class=SensorDeviceClass.DATE,
        icon="mdi:calendar",
        enabled_default=False,
        diagnostic=True,
    ),
    _sensor(
        "high",
        "High",
        device_class=SensorDeviceClass.MONETARY,
        icon="mdi:arrow-up",
        enabled_default=False,
    ),
    _sensor(
        "low",
        "Low",
        device_class=SensorDeviceClass.MONETARY,
        icon="mdi:arrow-down",
        enabled_default=False,
    ),
    _sensor(
        "closing",
        "Previous close",
        device_class=SensorDeviceClass.MONETARY,
        icon="mdi:calendar-clock",
        enabled_default=False,
    ),
    _sensor(
        "spread",
        "Spread",
        device_class=SensorDeviceClass.MONETARY,
        icon="mdi:arrow-left-right",
        enabled_default=False,
    ),
    _sensor(
        "volume_weighted_average_price",
        "Volume weighted average price",
        device_class=SensorDeviceClass.MONETARY,
        icon="mdi:chart-bell-curve",
        enabled_default=False,
    ),
    _sensor(
        "volume",
        "Volume",
        icon="mdi:chart-bar",
        enabled_default=False,
    ),
    _sensor(
        "turnover",
        "Turnover",
        device_class=SensorDeviceClass.MONETARY,
        icon="mdi:cash-sync",
        enabled_default=False,
    ),
    _sensor(
        "market_cap",
        "Market cap",
        device_class=SensorDeviceClass.MONETARY,
        icon="mdi:bank",
        enabled_default=False,
    ),
    _sensor(
        "direct_yield",
        "Direct yield",
        state_class=SensorStateClass.MEASUREMENT,
        unit="%",
        icon="mdi:percent",
        enabled_default=False,
    ),
    _sensor(
        "price_earnings_ratio",
        "P/E ratio",
        icon="mdi:division",
        enabled_default=False,
    ),
    _sensor(
        "volatility",
        "Volatility",
        state_class=SensorStateClass.MEASUREMENT,
        unit="%",
        icon="mdi:chart-line-variant",
        enabled_default=False,
    ),
    _sensor(
        "beta",
        "Beta",
        icon="mdi:chart-bell-curve",
        enabled_default=False,
    ),
    _sensor(
        "number_of_owners",
        "Owners",
        icon="mdi:account-group",
        enabled_default=False,
    ),
    _sensor(
        "dividends_per_year",
        "Dividends per year",
        icon="mdi:calendar-repeat",
        enabled_default=False,
    ),
    _sensor(
        "dividend_amount",
        "Dividend amount",
        device_class=SensorDeviceClass.MONETARY,
        icon="mdi:cash-plus",
        enabled_default=False,
    ),
    _sensor(
        "total_number_of_shares",
        "Shares outstanding",
        icon="mdi:counter",
        enabled_default=False,
        diagnostic=True,
    ),
    _sensor(
        "category",
        "Category",
        icon="mdi:tag",
        enabled_default=False,
        diagnostic=True,
    ),
    _sensor(
        "sub_category",
        "Sub category",
        icon="mdi:tag-multiple",
        enabled_default=False,
        diagnostic=True,
    ),
    _sensor(
        "issuer",
        "Issuer",
        icon="mdi:domain",
        enabled_default=False,
        diagnostic=True,
    ),
    _sensor(
        "risk_score",
        "Risk score",
        icon="mdi:gauge",
        enabled_default=False,
    ),
    _sensor(
        "underlying",
        "Underlying",
        icon="mdi:layers",
        enabled_default=False,
        diagnostic=True,
    ),
    _sensor(
        "nav",
        "NAV",
        device_class=SensorDeviceClass.MONETARY,
        icon="mdi:cash",
        enabled_default=False,
    ),
    _sensor(
        "nav_date",
        "NAV date",
        device_class=SensorDeviceClass.TIMESTAMP,
        icon="mdi:calendar-clock",
        enabled_default=False,
        diagnostic=True,
    ),
    _sensor(
        "product_fee",
        "Product fee",
        state_class=SensorStateClass.MEASUREMENT,
        unit="%",
        icon="mdi:percent",
        enabled_default=False,
    ),
    _sensor(
        "buy_commission",
        "Buy commission",
        state_class=SensorStateClass.MEASUREMENT,
        unit="%",
        icon="mdi:percent",
        enabled_default=False,
    ),
    _sensor(
        "minimum_threshold_buy",
        "Minimum buy",
        device_class=SensorDeviceClass.MONETARY,
        icon="mdi:cash-lock",
        enabled_default=False,
    ),
    _sensor(
        "isin",
        "ISIN",
        icon="mdi:identifier",
        enabled_default=False,
        diagnostic=True,
    ),
    _sensor(
        "currency",
        "Currency",
        icon="mdi:currency-usd",
        enabled_default=False,
        diagnostic=True,
    ),
    _sensor(
        "ticker_symbol",
        "Ticker",
        icon="mdi:format-letter-case",
        enabled_default=False,
        diagnostic=True,
    ),
    _sensor(
        "marketplace",
        "Marketplace",
        icon="mdi:storefront",
        enabled_default=False,
        diagnostic=True,
    ),
    _sensor(
        "country",
        "Country",
        icon="mdi:flag",
        enabled_default=False,
        diagnostic=True,
    ),
    _sensor(
        "sector",
        "Sector",
        icon="mdi:briefcase",
        enabled_default=False,
        diagnostic=True,
    ),
    _sensor(
        "instrument_type",
        "Instrument type",
        icon="mdi:shape",
        enabled_default=False,
        diagnostic=True,
    ),
    _sensor(
        "updated",
        "Updated",
        device_class=SensorDeviceClass.TIMESTAMP,
        icon="mdi:clock-outline",
        enabled_default=False,
        diagnostic=True,
    ),
    _sensor(
        "time_of_last",
        "Last trade time",
        device_class=SensorDeviceClass.TIMESTAMP,
        icon="mdi:clock-check-outline",
        enabled_default=False,
        diagnostic=True,
    ),
)

for _suffix, _label in _PERIOD_NAMES.items():
    SENSOR_TYPES += (
        _sensor(
            f"price_{_suffix}",
            f"Price {_label}",
            device_class=SensorDeviceClass.MONETARY,
            icon="mdi:history",
            enabled_default=False,
        ),
        _sensor(
            f"change_{_suffix}",
            f"Change {_label}",
            device_class=SensorDeviceClass.MONETARY,
            icon="mdi:trending-up",
            enabled_default=False,
        ),
        _sensor(
            f"change_percent_{_suffix}",
            f"Change percent {_label}",
            state_class=SensorStateClass.MEASUREMENT,
            unit="%",
            icon="mdi:percent",
            enabled_default=False,
        ),
        _sensor(
            f"total_change_{_suffix}",
            f"Total change {_label}",
            device_class=SensorDeviceClass.MONETARY,
            icon="mdi:cash",
            enabled_default=False,
            requires_shares=True,
        ),
    )


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the Avanza Stock sensors from a config entry."""
    coordinator: AvanzaDataUpdateCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities = [
        AvanzaStockSensor(coordinator, description)
        for description in SENSOR_TYPES
        if (not description.requires_shares or coordinator.shares is not None)
        and (
            not description.requires_purchase_price
            or coordinator.purchase_price is not None
        )
    ]
    async_add_entities(entities)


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


def _instrument_from_config(config: dict[str, Any]) -> dict[str, Any]:
    """Return one imported instrument from a YAML configuration."""
    return {
        CONF_ID: config[CONF_ID],
        CONF_NAME: config.get(CONF_NAME),
        CONF_SHARES: config.get(CONF_SHARES),
        CONF_PURCHASE_DATE: config.get(CONF_PURCHASE_DATE),
        CONF_PURCHASE_PRICE: config.get(CONF_PURCHASE_PRICE),
        CONF_CONVERSION_CURRENCY: config.get(CONF_CONVERSION_CURRENCY),
        CONF_INVERT_CONVERSION_CURRENCY: config.get(
            CONF_INVERT_CONVERSION_CURRENCY, False
        ),
        CONF_CURRENCY: config.get(CONF_CURRENCY),
        CONF_SHOW_TRENDING_ICON: config.get(CONF_SHOW_TRENDING_ICON, False),
    }


async def async_setup_platform(
    hass: HomeAssistant,
    config: dict[str, Any],
    async_add_entities: AddEntitiesCallback,
    discovery_info: dict[str, Any] | None = None,
) -> None:
    """Import a YAML configuration into a config entry."""
    if CONF_MONITORED_CONDITIONS in config:
        _LOGGER.warning(
            "monitored_conditions is deprecated and ignored. Each value is now a "
            "separate sensor entity."
        )

    stock = config[CONF_STOCK]
    show_trending_icon = config.get(CONF_SHOW_TRENDING_ICON, False)
    if isinstance(stock, int):
        instruments = [_instrument_from_config({**config, CONF_ID: stock})]
    else:
        # Top-level holding settings only applied to the single-id form. Keep
        # the old list semantics and only take the platform-wide options here.
        instruments = [_instrument_from_config(item) for item in stock]
        for instrument in instruments:
            instrument[CONF_SHOW_TRENDING_ICON] = show_trending_icon

    scan_interval = _scan_interval_seconds(config.get(CONF_SCAN_INTERVAL))
    for instrument in instruments:
        instrument[CONF_SCAN_INTERVAL] = scan_interval
        await hass.config_entries.flow.async_init(
            DOMAIN,
            context={"source": config_entries.SOURCE_IMPORT},
            data=instrument,
        )


class AvanzaStockSensor(CoordinatorEntity[AvanzaDataUpdateCoordinator], SensorEntity):
    """Representation of one Avanza value."""

    _attr_has_entity_name = True
    entity_description: AvanzaStockSensorEntityDescription

    def __init__(
        self,
        coordinator: AvanzaDataUpdateCoordinator,
        description: AvanzaStockSensorEntityDescription,
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"{coordinator.entry.entry_id}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coordinator.entry.entry_id)},
            name=coordinator.entry.title,
            manufacturer="Avanza",
            model=coordinator.instrument_type,
            entry_type=DeviceEntryType.SERVICE,
            configuration_url="https://www.avanza.se",
        )

    @property
    def icon(self) -> str | None:
        """Return the icon, using the legacy trending icon when requested."""
        if (
            self.entity_description.key == "price"
            and self.coordinator.show_trending_icon
            and self.coordinator.data
        ):
            trending = self.coordinator.data.get("trending")
            if trending:
                return f"mdi:trending-{trending}"
        return self.entity_description.icon

    @property
    def native_value(self) -> Any:
        """Return the sensor value."""
        if self.coordinator.data is None:
            return None
        return self.coordinator.data.get(self.entity_description.key)

    @property
    def native_unit_of_measurement(self) -> str | None:
        """Return the unit of measurement."""
        if self.entity_description.device_class == SensorDeviceClass.MONETARY:
            return self.coordinator.currency
        return self.entity_description.native_unit_of_measurement

    @property
    def available(self) -> bool:
        """Return if the sensor has a value."""
        if (
            self.entity_description.device_class == SensorDeviceClass.MONETARY
            and self.coordinator.currency is None
        ):
            return False
        return (
            super().available
            and self.coordinator.data is not None
            and self.native_value is not None
        )
