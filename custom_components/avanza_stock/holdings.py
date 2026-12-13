"""Holdings of one Avanza instrument.

A config entry owns one instrument and its market data. Extra holdings, such as
the positions of different family members, are stored in the entry options as a
list of dicts. Every holding carries its own stable key so its device, entities,
and history survive edits of its label or numbers.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from homeassistant.const import CONF_NAME

from .const import (
    CONF_HOLDING_KEY,
    CONF_HOLDINGS,
    CONF_PURCHASE_DATE,
    CONF_PURCHASE_PRICE,
    CONF_SHARES,
)

_LOGGER = logging.getLogger(__name__)


def new_holding_key() -> str:
    """Return a new stable key for a holding."""
    return uuid.uuid4().hex[:8]


def as_float(value: Any) -> float | None:
    """Return a number as a float, or None."""
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def as_date_string(value: Any) -> str | None:
    """Return a date as an ISO date string, or None."""
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def normalize_holding(item: dict[str, Any], key: str | None = None) -> dict[str, Any]:
    """Return one holding in the shape stored in the config entry options."""
    stored_key = key or str(item.get(CONF_HOLDING_KEY) or "").strip()
    return {
        CONF_HOLDING_KEY: stored_key or new_holding_key(),
        CONF_NAME: str(item.get(CONF_NAME) or "").strip() or None,
        CONF_SHARES: as_float(item.get(CONF_SHARES)),
        CONF_PURCHASE_PRICE: as_float(item.get(CONF_PURCHASE_PRICE)),
        CONF_PURCHASE_DATE: as_date_string(item.get(CONF_PURCHASE_DATE)),
    }


@dataclass(frozen=True, kw_only=True)
class Holding:
    """One holding of an instrument."""

    key: str
    label: str | None = None
    shares: float | None = None
    purchase_price: float | None = None
    purchase_date: str | None = None

    def device_name(self, instrument_name: str) -> str:
        """Return the device name of this holding."""
        return f"{instrument_name} ({self.label or 'Holding'})"


def parse_holdings(config: dict[str, Any]) -> tuple[Holding, ...]:
    """Return the extra holdings configured for one instrument."""
    holdings: list[Holding] = []
    for item in config.get(CONF_HOLDINGS) or ():
        if not isinstance(item, dict):
            continue
        key = str(item.get(CONF_HOLDING_KEY) or "").strip()
        if not key:
            _LOGGER.warning("Skipping a holding without a key: %s", item)
            continue
        holdings.append(
            Holding(
                key=key,
                label=str(item.get(CONF_NAME) or "").strip() or None,
                shares=as_float(item.get(CONF_SHARES)),
                purchase_price=as_float(item.get(CONF_PURCHASE_PRICE)),
                purchase_date=as_date_string(item.get(CONF_PURCHASE_DATE)),
            )
        )
    return tuple(holdings)
