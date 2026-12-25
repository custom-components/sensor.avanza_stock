# Home Assistant entity model research

Research for `sensor.avanza_stock`, which currently exposes one sensor per
configured stock and puts many dynamic values in `extra_state_attributes`.

Scope: how a modern Home Assistant integration should represent multiple values
from one external source, and what that means for this repository's two-phase
plan. Sources are official Home Assistant developer documentation, the
developer blog, the integration quality scale, architecture decisions, and
Home Assistant core examples.

> **Project decision (2026-12-10):** Phase 1 is an intentional breaking release
> (2.0.0). The integration stops synthesizing the old attribute aliases and
> exposes the new API payload shape directly. Phase 2 adds the multi-sensor
> entity model described below.
>
> **Project decision (2026-12-13):** One config entry owns one instrument and
> can own several holdings, stored in the entry options and edited from the
> options menu. Every extra holding is its own device under the instrument
> device (`via_device`), with its own shares, purchase price, purchase date, and
> the holding-scoped sensors. The entry-level holding keeps the original entity
> ids and history. Config subentries were considered and rejected because they
> require Home Assistant 2025.2, while this integration still supports 2024.12;
> the device-per-holding model also survives the same instrument being
> configured again with a conversion currency, which a single unique id does not.

## TL;DR

- Dynamic, independently useful values belong in their own entities, not in
  `extra_state_attributes`. Attributes are for information that explains the
  current state; static device metadata belongs in `DeviceInfo`.
- A multi-sensor integration uses one `SensorEntityDescription` per value, a
  stable `unique_id` built from a stable source id plus the description key,
  `has_entity_name = True`, `translation_key`, and a shared device.
- `entity_registry_enabled_default = False` registers an entity disabled. It
  only applies the first time the entity is registered; changing the default
  later does not change existing registry entries.
- Migration should be additive: keep the old entity and its `unique_id` (or
  migrate it deliberately) while adding new entities, then remove attributes
  after a deprecation window. A package major version is appropriate for the
  removal, not for the addition.
- This is the modern standard for measurable values. Core integrations such as
  Awair and Sense create many sensors per source and disable optional ones by
  default.
- For this repo: phase 1 should build one clean data layer over pyavanza 0.9.0's
  separate endpoints and keep the current single-sensor contract. Phase 2
  should add a config entry, one device per configured instrument instance, and
  a small default-enabled sensor set with most optional sensors disabled.

## 1. Attributes or separate entities?

### What the official documentation says

The developer documentation is explicit that a value which changes on its own
should usually be its own entity:

> Before adding an attribute, ask whether it should be an entity of its own.
> Attributes can't be used in the energy dashboard, don't have long term
> statistics, and can't be translated as easily. A value that changes on its
> own, like a battery level or a signal strength, almost always works better as
> its own sensor. Static information about the device, like its firmware version
> or serial number, belongs in the device info, not in an attribute.
>
> — [State and attributes](https://contributors.home-assistant.io/core/entities/state-attributes/)

The sensor page repeats the rule in stronger terms:

> Do not add `extra_state_attributes` to a sensor for values that change often.
> Every state change with changed attributes is written to the database. Create
> another sensor instead.
>
> — [Sensor entity](https://contributors.home-assistant.io/core/entities/sensor/)

The architecture repository records the same direction. In the RFC "Measurable
attributes should be sensors", a Home Assistant maintainer wrote:

> We actually enforce this original request in PRs nowadays. We prefer having
> actual entities over attributes.
>
> — [home-assistant/architecture#8](https://github.com/home-assistant/architecture/issues/8)

The developer blog applies the same rule to a concrete deprecation: the vacuum
`battery_level` and `battery_icon` properties "should be replaced by a separate
sensor with the `battery` sensor device class" ([Vacuum battery properties are
deprecated](https://contributors.home-assistant.io/blog/2025/07/02/vacuum-battery-properties-deprecated/)).

### The nuance: "static metadata" does not mean "put it in an attribute"

The common shorthand "attributes are for static metadata" is not quite what the
docs say. The actual model is:

- Attributes explain the current state, such as the source of a reading, the
  next scheduled run, or a capability detail ([State and
  attributes](https://contributors.home-assistant.io/core/entities/state-attributes/)).
- Dynamic values that users may want to graph, automate on, or expose to voice
  assistants should be entities.
- Static device metadata such as firmware version and serial number belongs in
  `DeviceInfo`, not in a state attribute ([State and
  attributes](https://contributors.home-assistant.io/core/entities/state-attributes/),
  [The entity registry](https://contributors.home-assistant.io/core/entities/registry/)).

Attributes are still legitimate for domain state and capability details: a
light's brightness or a climate entity's setpoint are attributes because they
describe the state of that entity, not because they are static. The rule is
about independent, measurable values, not about banning attributes entirely.

### What this means for stock data

Price, change, change percent, volume, market cap, key ratios, dividends, and
timestamps are independent values. They change on their own and users will want
to graph and automate on them. They are the textbook case for separate sensors.
The current design also has practical costs: attributes have no long-term
statistics, cannot be used in the energy dashboard, and every changing attribute
writes another recorder row ([State and
attributes](https://contributors.home-assistant.io/core/entities/state-attributes/)).
The recorder drops all attributes of a state when together they exceed 16 KiB,
with a warning in the log ([State and
attributes](https://contributors.home-assistant.io/core/entities/state-attributes/)).

One more rule matters if attributes stay for a transition period: expected
attributes do not come and go. An attribute the entity supports is always in the
dictionary, with `None` when there is no value right now; only unsupported
attributes are absent ([State and
attributes](https://contributors.home-assistant.io/core/entities/state-attributes/),
[Standardize the handling of entity attributes
(#680)](https://github.com/home-assistant/architecture/discussions/680)). The
current code writes the string `"unknown"` for some missing values, which is a
value rather than `None` and is harder to distinguish from a real state.

## 2. How to create multiple sensors for one source

### One entity description per value

The documented pattern is a frozen `SensorEntityDescription` per kind of
sensor, declared in a tuple, and a loop during platform setup ([The entity
class](https://contributors.home-assistant.io/core/entities/entity-class/)):

```python
from dataclasses import dataclass
from collections.abc import Callable

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.helpers.typing import StateType


@dataclass(frozen=True, kw_only=True)
class AvanzaSensorDescription(SensorEntityDescription):
    """Describes one Avanza sensor."""

    value_fn: Callable[[AvanzaData], StateType]


SENSORS: tuple[AvanzaSensorDescription, ...] = (
    AvanzaSensorDescription(
        key="price",
        translation_key="price",
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
        value_fn=lambda data: data.quote.last,
    ),
    AvanzaSensorDescription(
        key="change_percent",
        translation_key="change_percent",
        native_unit_of_measurement="%",
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
        value_fn=lambda data: data.quote.change_percent,
    ),
)
```

The description holds the static properties: `key`, `translation_key`,
`device_class`, `state_class`, `entity_category`, and
`entity_registry_enabled_default`. The entity class reads them from
`self.entity_description`; an `_attr_` value on the entity still wins, which is
useful when the unit depends on the instrument ([The entity
class](https://contributors.home-assistant.io/core/entities/entity-class/)).

### Identity: `unique_id`

Every entity must have a unique ID, and it must be stable across restarts,
reloads, and firmware or API changes ([Give entities a unique
ID](https://contributors.home-assistant.io/core/quality-scale/entity-unique-id/)).
The registry finds an entity by the combination of domain, integration, and
unique ID, so the ID only has to be unique within the integration and platform.
Do not put either domain in it ([The entity
registry](https://contributors.home-assistant.io/core/entities/registry/)).

The documented construction is a stable source identifier plus a key that tells
the entities apart:

```python
self._attr_unique_id = f"{instrument_key}_{description.key}"
```

A serial number, MAC address, or another identifier from the source is a good
base. Never use the IP address, hostname, URL, user-changeable name, email, or
username; they change and take the user's customizations with them ([The entity
registry](https://contributors.home-assistant.io/core/entities/registry/)).
When one device has several entities, combine the device's unique ID with the
entity description key ([The entity
registry](https://contributors.home-assistant.io/core/entities/registry/)).

For this repo, the current `f"{stock}_{name}_stock"` includes the
user-configurable sensor name. That makes the ID change when the configured
`name` changes (for example, a YAML edit and restart), which creates a new
entity and loses history and registry settings. A UI rename does not change the
integration's unique ID, but the config name is still an unstable base.

There is a second identity trap: a stock id is not unique per entity set. The
README documents configuring the same id twice (for example TESLA in USD and in
SEK with different conversion currencies). A bare `orderbook_id` is therefore
not a sufficient device identifier or unique ID prefix. Include a stable
per-instance discriminator, such as the config entry ID (one entry per
configured instance) or a config subentry ID.

### Naming and translations

New integrations must set `has_entity_name = True`; the entity name then
describes only the entity, and Home Assistant adds the device name in front of
it ([Use has_entity_name](https://contributors.home-assistant.io/core/quality-scale/has-entity-name/),
[Naming entities](https://contributors.home-assistant.io/core/entities/naming/)).

Use a `translation_key` and put the English name in `strings.json` under
`entity.<platform>.<key>.name` ([Translate entity
names](https://contributors.home-assistant.io/core/quality-scale/entity-translations/)).
Translated names only work for entities with `has_entity_name = True` and a
`unique_id` ([Translating the name and attributes of
entities](https://contributors.home-assistant.io/blog/2023/03/27/entity_name_translations/)).
A sensor with a device class and no name is named after the device class; that
name is already translated, so it needs no translation key. This does not work
for the `enum` device class ([Naming
entities](https://contributors.home-assistant.io/core/entities/naming/)).

`name = None` means "this entity is the main feature and takes the device
name". That is appropriate for a light on a smart bulb, but for a stock device
with many sensors an explicit `Price` name is clearer. Use
`translation_placeholders` when a name contains a variant, such as a currency
([Naming entities](https://contributors.home-assistant.io/core/entities/naming/)).

Never build or depend on an entity ID. It is generated when the entity is first
registered, users can change it, and integrations should look entities up by
unique ID in the registry ([Naming
entities](https://contributors.home-assistant.io/core/entities/naming/), [The
entity registry](https://contributors.home-assistant.io/core/entities/registry/)).

### Device grouping

A device represents one physical device or one service, and entities are grouped
on its device page ([Create devices](https://contributors.home-assistant.io/core/quality-scale/devices/)).
Set `_attr_device_info` to a `DeviceInfo` with `identifiers`, `name`,
`manufacturer`, `model`, and optionally `configuration_url`. Entities with the
same identifiers end up on the same device ([Create
devices](https://contributors.home-assistant.io/core/quality-scale/devices/)).

A stock quote service is not a physical device. Register it as a service device
with `entry_type=DeviceEntryType.SERVICE` ([The entity
registry](https://contributors.home-assistant.io/core/entities/registry/)).
A reasonable shape is one device per configured instrument instance, with the
instrument name from the API as the device name and `Avanza` as manufacturer.

Critical constraint: only entities that have a unique ID and belong to a config
entry can link to a device. Other entities that try get a warning, and the link
stops working in Home Assistant 2027.8 ([The entity
registry](https://contributors.home-assistant.io/core/entities/registry/)).
This means device grouping is a reason to migrate from the current YAML
platform to a config entry in phase 2.

### Entity category, device class, state class, and units

Sensors can never use `EntityCategory.CONFIG`; Home Assistant refuses to add
them. Use `EntityCategory.DIAGNOSTIC` for information about the source itself,
such as timestamps, currency, market place, or identifiers ([Sensor
entity](https://contributors.home-assistant.io/core/entities/sensor/), [Assign
entity categories](https://contributors.home-assistant.io/core/quality-scale/entity-category/)).
Categorized entities are left out of auto-generated dashboards and are not
exposed to voice assistants by default ([The entity
registry](https://contributors.home-assistant.io/core/entities/registry/)).

Use a device class wherever one fits ([Use device
classes](https://contributors.home-assistant.io/core/quality-scale/entity-device-class/)).
The sensor page lists the allowed units and state classes per device class
([Sensor entity](https://contributors.home-assistant.io/core/entities/sensor/)).
Two rules matter here:

- `MONETARY` allows only `SensorStateClass.TOTAL`. Do not pair it with
  `MEASUREMENT`.
- `DATE` and `TIMESTAMP` are non-numeric: no unit and no state class. `DATE`
  requires a `datetime.date`; `TIMESTAMP` requires a timezone-aware `datetime`.

For a stock price, a valid choice is `device_class=None` with
`state_class=MEASUREMENT` and the ISO 4217 currency as the unit. That gives
long-term statistics and avoids the `MONETARY` state-class restriction. The
alternative, `device_class=MONETARY` with no state class, gives monetary
formatting but no long-term statistics. Pick one deliberately and use it
consistently.

Never set `state` or `unit_of_measurement` directly. Set `native_value` and
`native_unit_of_measurement`; the base class owns conversion and validation
([Sensor entity](https://contributors.home-assistant.io/core/entities/sensor/)).
Use `suggested_display_precision` for display rounding instead of rounding the
value in code; the state itself is not rounded ([Sensor
entity](https://contributors.home-assistant.io/core/entities/sensor/)). Use the
unit constants from `homeassistant.const` rather than string lookalikes, because
`KWh` and `kWh` count as different units ([Sensor
entity](https://contributors.home-assistant.io/core/entities/sensor/)).

A practical mapping for this integration:

| Value | `device_class` | `state_class` | Unit | Category | Default |
| --- | --- | --- | --- | --- | --- |
| Price | `None` | `MEASUREMENT` | ISO 4217 currency | none | enabled |
| Change | `None` | `MEASUREMENT` | ISO 4217 currency | none | enabled |
| Change percent | `None` | `MEASUREMENT` | `%` | none | enabled |
| Total value (shares set) | `None` | `MEASUREMENT` | ISO 4217 currency | none | enabled |
| Profit/loss (purchase price set) | `None` | `MEASUREMENT` | ISO 4217 currency | none | enabled |
| High / low | `None` | `MEASUREMENT` | ISO 4217 currency | none | disabled |
| Volume | `None` | `MEASUREMENT` | shares | none | disabled |
| Turnover | `None` | `MEASUREMENT` | ISO 4217 currency | none | disabled |
| Market cap | `MONETARY` | `None` | ISO 4217 currency | none | disabled |
| P/E, volatility | `None` | `MEASUREMENT` | none | none | disabled |
| Dividend yield | `None` | `MEASUREMENT` | `%` | none | disabled |
| Last updated | `TIMESTAMP` | `None` | none | diagnostic | disabled |
| ISIN, country, sector, market place | `None` | `None` | none | diagnostic | disabled |
| Dividend ex-date / payment date | `DATE` | `None` | none | none | disabled |

Static values that fit a `DeviceInfo` field, such as the instrument name or
manufacturer, should go there. Fields such as ISIN and sector have no dedicated
`DeviceInfo` field, so a disabled diagnostic sensor is the practical place for
them if users need the value in templates ([The entity
registry](https://contributors.home-assistant.io/core/entities/registry/)).

### Polling, updates, and availability

Use a coordinator so one refresh fetches each endpoint once and every entity
reads the same data. The polling interval is the integration author's choice
and should fit the data; it is not a config-flow field ([Poll at an appropriate
interval](https://contributors.home-assistant.io/core/quality-scale/appropriate-polling/)).
Avanza quotes are delayed by about 15 minutes according to this repo's README,
so a 60-minute interval is coarse; something in the 5-15 minute range during
market hours is easier to defend. Do not fetch per entity.

For a read-only sensor platform fed by a coordinator, set
`PARALLEL_UPDATES = 0`; the coordinator already serializes the data fetch ([Set
the number of parallel updates](https://contributors.home-assistant.io/core/quality-scale/parallel-updates/)).

Make entities unavailable when the source cannot be reached instead of writing
a fake `0`. `available = False` makes the state `unavailable`; a `None` value
becomes `unknown` ([Sensor entity](https://contributors.home-assistant.io/core/entities/sensor/),
[The entity class](https://contributors.home-assistant.io/core/entities/entity-class/)).

### Config entry setup

The modern setup is `async_setup_entry` in `__init__.py`, storing the
coordinator in `entry.runtime_data`, then forwarding to platforms with
`async_forward_entry_setups` ([Config
entries](https://contributors.home-assistant.io/core/integrations/config-entries/)).
Each platform gets its own `async_setup_entry` and adds entities from the
descriptions ([Config
entries](https://contributors.home-assistant.io/core/integrations/config-entries/)):

```python
async def async_setup_entry(
    hass: HomeAssistant,
    entry: AvanzaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the Avanza sensors."""
    coordinator = entry.runtime_data
    async_add_entities(
        AvanzaSensor(coordinator, description)
        for description in SENSORS
    )
```

`AddConfigEntryEntitiesCallback` is the newer name for the entities callback,
introduced in Home Assistant 2025.3. The integration keeps using the older
`AddEntitiesCallback` so it remains compatible with the 2024.12 minimum. The
important architectural point is the same: one config entry owns the data, and
platforms only create entities.

## 3. `entity_registry_enabled_default` and `disabled_by`

### Semantics

`entity_registry_enabled_default` defaults to `True`. Setting it to `False`
registers the entity disabled: it does not run, does not write states, and does
not fill the database until a user enables it ([The entity
registry](https://contributors.home-assistant.io/core/entities/registry/)).
`entity_registry_visible_default = False` is different: the entity still runs,
but is hidden from auto-generated dashboards and is not exposed to voice
assistants by default ([The entity
registry](https://contributors.home-assistant.io/core/entities/registry/)).

`disabled_by` explains why an entry is disabled ([The entity
registry](https://contributors.home-assistant.io/core/entities/registry/)):

| Value | Meaning |
| --- | --- |
| `user` | The user disabled it in the interface. |
| `integration` | The integration registered it disabled, or the user turned off "Enable newly added entities" for the config entry. |
| `config_entry` | The config entry is disabled. |
| `device` | The device of the entity is disabled. |
| `hass` | Home Assistant disabled it. |

A disabled entity is not added when the integration passes it to
`async_add_entities` ([The entity
registry](https://contributors.home-assistant.io/core/entities/registry/)).

### When to disable by default

The quality scale rule is deliberately about judgment, not a fixed list:
entities that most users do not need, or that change state very often, are
disabled by default. The same signal-strength sensor can be noise on a
temperature device and the main feature on a device that exists to measure
signal strength ([Disable noisy or less popular
entities](https://contributors.home-assistant.io/core/quality-scale/entity-disabled-by-default/)).
For this repo, that means: keep the primary price and its immediate change
values enabled, and disable the long tail of fundamentals, historical prices,
timestamps, and metadata.

### What happens when defaults change

The setting only applies when the entity is added to the registry for the first
time. Changing it later does not disable entities that users already have
([Disable noisy or less popular
entities](https://contributors.home-assistant.io/core/quality-scale/entity-disabled-by-default/)).
The registry page puts it more broadly: both enabled and visible defaults "only
apply when the entity is registered for the first time. After that, the user
decides" ([The entity
registry](https://contributors.home-assistant.io/core/entities/registry/)).

So flipping `entity_registry_enabled_default` from `True` to `False` in a later
release will not turn off the sensor for existing users. Flipping it from
`False` to `True` will not turn it on for users who already have it registered
disabled, either. To change behavior for existing users you need a registry
migration or a user-facing repair/options flow, and user intent (`disabled_by =
user`) must be respected.

### Operational consequences

- Write the integration so it works when an entity is never added. Do not keep
  strong references to entity objects created before registration; put setup
  that needs a live entity in `async_added_to_hass` ([The entity
  registry](https://contributors.home-assistant.io/core/entities/registry/)).
- When a user enables a disabled entity of a config entry, Home Assistant
  reloads the config entry, waiting 30 seconds after the last enable so several
  enables cause one reload. The integration must support unloading for this to
  work without a restart ([The entity
  registry](https://contributors.home-assistant.io/core/entities/registry/),
  [Config entries](https://contributors.home-assistant.io/core/integrations/config-entries/)).
- Do not use `disabled_by` to model a user's selection in an options flow. If
  users choose which entities to create, do not create the ones they
  deselected, and remove them from the registries ([The entity
  registry](https://contributors.home-assistant.io/core/entities/registry/)).
- A single config entry can have at most 10,000 enabled entities; beyond that
  Home Assistant refuses new ones and logs a warning ([The entity
  registry](https://contributors.home-assistant.io/core/entities/registry/)).
  With many stocks times many sensors this is unlikely, but it is a reason not
  to create hundreds of always-enabled entities.

## 4. Migrating from one sensor with many attributes to many sensors

### Prefer additive migration

The safest sequence is:

1. Keep the existing sensor, its `unique_id`, and its entity ID.
2. Add the new per-value sensors alongside it.
3. Mark the old attributes as deprecated in the README and release notes.
4. Remove the attributes in a later major release, after users have had time to
   move automations and templates.
5. Only then consider changing the old sensor's role.

This mirrors Home Assistant's own practice. The vacuum battery properties were
deprecated in 2025.8 with a one-year period before they stop working in 2026.8
([Vacuum battery properties are
deprecated](https://contributors.home-assistant.io/blog/2025/07/02/vacuum-battery-properties-deprecated/)).

### Keep `unique_id` stable

The unique ID must never change. When it changes, Home Assistant sees a brand
new entity, and everything the user set up for the old one is gone ([The entity
registry](https://contributors.home-assistant.io/core/entities/registry/)).
If the ID must change, migrate the registry entries so users keep their entity
IDs, names, and automations ([Migrate unique
IDs](https://contributors.home-assistant.io/core/integrations/entity-registry/)).

For a config-entry integration, do the migration in `async_migrate_entry` with a
config entry version bump and `er.async_migrate_entries` ([Migrate unique
IDs](https://contributors.home-assistant.io/core/integrations/entity-registry/),
[Migrate a config entry](https://contributors.home-assistant.io/core/integrations/config-entries/)):

```python
from homeassistant.core import callback
from homeassistant.helpers import entity_registry as er


async def async_migrate_entry(hass, entry):
    """Migrate an old Avanza config entry."""
    if entry.version == 1:

        @callback
        def _migrate(entity_entry: er.RegistryEntry):
            if not entity_entry.unique_id.endswith("_stock"):
                return None
            orderbook_id = entity_entry.unique_id.split("_", 1)[0]
            return {
                "new_unique_id": f"{orderbook_id}_price",
            }

        await er.async_migrate_entries(hass, entry.entry_id, _migrate)
        hass.config_entries.async_update_entry(entry, version=2, minor_version=1)
```

Notes:

- The example uses the orderbook id as the `instrument_key`. If phase 2 uses the
  config entry ID or a subentry ID instead, substitute that same key in the
  migration so the old entry lands on the new price entity.
- `async_migrate_entries` only works for entries that belong to a config entry.
  The current YAML platform has no config entry ID, so a YAML-to-config-entry
  migration needs either an import flow or a one-time registry scan that calls
  `entity_registry.async_update_entity(entity_id, new_unique_id=...)`.
- If the same orderbook id is configured more than once, the migration must
  include the variant discriminator. A bare `<orderbook_id>_price` will collide.
- Do not reuse an old `unique_id` for a different meaning. A price sensor that
  becomes a total-value sensor under the same ID corrupts history and
  statistics.

### Entity IDs

The entity ID is generated when the entity is first registered, and users can
change it. Integrations should never build or depend on one; look entities up by
unique ID in the registry ([Naming
entities](https://contributors.home-assistant.io/core/entities/naming/), [The
entity registry](https://contributors.home-assistant.io/core/entities/registry/)).
If the unique ID is kept and only the name changes, the existing entity ID
stays. If the unique ID changes without a migration, the old entity is orphaned
and the replacement gets a new entity ID, which breaks automations. This is why
the migration step matters more than the naming choice.

When adding new entities, their generated entity IDs can collide with existing
template sensors or with the old entity. If the old entity is removed, remove
its registry entry too, or the new entity may get a `_2` suffix. Integrations
rarely need `async_remove`; use it for cleanup of entities a feature no longer
offers, and never overwrite user-owned settings such as names, areas, or the
disabled flag ([Update or remove
entries](https://contributors.home-assistant.io/core/integrations/entity-registry/)).

### Is a major version break appropriate?

Distinguish three different "versions":

- **Package version** (this repo follows semantic versioning via release-please).
  Adding sensors is additive and belongs in a minor release. Removing YAML
  options or attributes is a breaking change and belongs in a major release.
- **Config entry `VERSION`** is about the stored config shape. A major bump
  means older code cannot read the entry; a minor bump is backward compatible
  ([Migrate a config entry](https://contributors.home-assistant.io/core/integrations/config-entries/)).
- **Home Assistant core deprecation periods** are a project policy (for example
  one year for the vacuum properties), not something a HACS custom integration
  is forced to follow. Following a similar window is still good practice.

So: do not make a major release just to add entities. Do make one when you
remove attributes or change configuration in a way that breaks existing YAML or
templates, and document the migration in the release notes.

## 5. Is "multiple sensors instead of attributes" actually the modern standard?

Yes, for measurable and independently useful values. The developer docs say
dynamic values almost always work better as their own sensor ([State and
attributes](https://contributors.home-assistant.io/core/entities/state-attributes/)),
the sensor docs say to create another sensor instead of frequently changing
attributes ([Sensor entity](https://contributors.home-assistant.io/core/entities/sensor/)),
and the architecture repo records that maintainers prefer entities over
attributes ([home-assistant/architecture#8](https://github.com/home-assistant/architecture/issues/8)).
The vacuum battery deprecation is a concrete recent example of the same rule
([blog](https://contributors.home-assistant.io/blog/2025/07/02/vacuum-battery-properties-deprecated/)).

It is not an absolute ban. Attributes remain appropriate for state that
explains the entity, such as a light's brightness or a climate setpoint, and for
capability details ([State and
attributes](https://contributors.home-assistant.io/core/entities/state-attributes/)).
The standard is "do not hide independent measurements in attributes", not "every
value must be an entity".

### Core examples

- **Awair** creates one sensor per air-quality measurement from one device,
  using a tuple of `SensorEntityDescription` objects, a shared `DeviceInfo`, and
  `entity_registry_enabled_default=False` for dew point and absolute humidity
  ([awair/sensor.py](https://github.com/home-assistant/core/blob/dev/homeassistant/components/awair/sensor.py)).
- **Sense** creates many power, voltage, energy, and trend sensors for one
  energy monitor, and disables the less useful percentage variants by default
  ([sense/sensor.py](https://github.com/home-assistant/core/blob/dev/homeassistant/components/sense/sensor.py)).
- **Alpha Vantage** is a legacy counterexample: it still puts close, high, and
  low in `extra_state_attributes` of a single stock sensor
  ([alpha_vantage/sensor.py](https://github.com/home-assistant/core/blob/dev/homeassistant/components/alpha_vantage/sensor.py)).
  It is a YAML platform from an older generation and not the model to copy for a
  new design.

## 6. Recommendations for this repository

### Phase 1: clean data layer over pyavanza 0.9.0

Goal: stop treating the split endpoints as a monolithic payload, without
changing the entity model yet.

- Build one coordinator/data object per configured instrument. Fetch the base
  instrument, quote, details, historical closing prices, and order depth once
  per refresh, concurrently, and let every consumer read the same object. The
  pyavanza 0.9.0 methods are `get_stock_async`, `get_stock_details_async`,
  `get_stock_quote_async`, `get_stock_historical_closing_prices_async`,
  `get_stock_order_depth_async`, `get_stock_marketplace_async`, `get_etf_async`,
  `get_etf_details_async`, `get_etf_marketplace_async`,
  `get_fund_orderbook_async`, and `get_index_async`
  ([pyavanza](https://github.com/claha/pyavanza)).
- Do not rebuild the old combined attribute surface. Keep the current sensor
  contract where it is free, but do not add compatibility shims for values the
  new endpoints no longer return. Document the removed attributes. Handle
  stocks, ETFs, funds, and indices explicitly; their payloads differ.
- Cache the conversion-currency instrument instead of calling the full fetch
  path for it on every update.
- Fix the invalid sensor metadata now if the change is low risk:
  `SensorDeviceClass.MONETARY` with `SensorStateClass.MEASUREMENT` is not
  allowed ([Sensor entity](https://contributors.home-assistant.io/core/entities/sensor/)).
  Either use `device_class=None` with `MEASUREMENT`, or `MONETARY` with no state
  class. Set `native_value` and `native_unit_of_measurement` instead of
  overriding `state` and `unit_of_measurement`, and return `None` or mark the
  entity unavailable when the quote is missing instead of writing `0`.
- If the large historical/dividend/company attributes stay for now, exclude
  them from recorder with `_unrecorded_attributes` ([State and
  attributes](https://contributors.home-assistant.io/core/entities/state-attributes/)).
- Review the poll interval against the 15-minute data delay documented in the
  README ([Poll at an appropriate
  interval](https://contributors.home-assistant.io/core/quality-scale/appropriate-polling/)).

### Phase 2: multiple sensor entities behind a config entry

Goal: one device per configured instrument instance, a small useful default set,
and most optional values disabled.

- Add a config flow (or a YAML import flow) so entities belong to a config
  entry. This is required for device grouping from 2027.8 onward, and it makes
  enabling disabled entities work without a restart ([The entity
  registry](https://contributors.home-assistant.io/core/entities/registry/)).
- Create one device per configured instrument instance with
  `DeviceInfo(identifiers={(DOMAIN, instance_key)}, name=instrument_name,
  manufacturer="Avanza", model=instrument_type,
  entry_type=DeviceEntryType.SERVICE)`. The `instance_key` must distinguish
  repeated configurations of the same orderbook id and stay stable for the life
  of the entity. Prefer the config entry ID (one entry per instrument instance)
  or a subentry ID; do not derive it from user-changeable settings such as the
  conversion currency ([Create
  devices](https://contributors.home-assistant.io/core/quality-scale/devices/)).
- Build `SENSORS` as a tuple of descriptions, as in the Awair and Sense
  examples, and use `has_entity_name = True`, a `translation_key` per value, and
  `strings.json` `entity.sensor.<key>.name` entries ([Translate entity
  names](https://contributors.home-assistant.io/core/quality-scale/entity-translations/)).
- Keep the default-enabled set small: price, change, change percent, and the
  conditional derived values total value (when shares are configured) and
  profit/loss (when a purchase price is configured). Disable high/low, volume,
  turnover, market cap, key ratios, dividends, historical prices, and metadata
  by default ([Disable noisy or less popular
  entities](https://contributors.home-assistant.io/core/quality-scale/entity-disabled-by-default/)).
  Put timestamps, currency, market place, ISIN, country, and sector in
  `EntityCategory.DIAGNOSTIC` ([Assign entity
  categories](https://contributors.home-assistant.io/core/quality-scale/entity-category/)).
- Migrate the old `_stock` registry entry to the new price entity's unique ID,
  so users keep their entity ID and history. Add the other sensors as new
  entities. Keep the old attributes through a deprecation window, then remove
  them in a major release ([Migrate unique
  IDs](https://contributors.home-assistant.io/core/integrations/entity-registry/)).

### Phase 3: several holdings of one instrument

Implemented 2026-12-13. One config entry keeps owning one instrument, so the
positions of several people or accounts are holdings of that entry rather than
separate entries:

- Holdings live in `entry.options["holdings"]` as dicts with a random, stable
  `key`. Labels are user-editable and never feed the key, so a rename keeps the
  device, entities, and history.
- The entry-level `shares`, `purchase_price`, and `purchase_date` stay the
  default holding on the instrument device and keep `{entry_id}_{key}` unique
  IDs, so entries created before holdings existed keep their entity IDs.
- Every extra holding is its own device,
  `identifiers={(DOMAIN, f"{entry_id}_{key}")}` with `via_device` pointing at
  the instrument device, and `unique_id = f"{entry_id}_{key}_{description.key}"`.
- Descriptions that depend on a holding's shares or purchase price carry
  `holding_scope=True`. They are created on the default holding device and on
  every extra holding device; the rest of the values stay on the instrument.
- The options flow is a menu over `instrument`, `add_holding`, `edit_holding`,
  `remove_holding`, and `save`. Pending edits only persist in `save`, which also
  deletes the entities and the device of a removed holding.
- Repeated YAML instruments with the same id merge into the entry as holdings,
  labelled by their `name` minus the instrument name. Each item is imported once
  and recorded in `entry.data["yaml_sources"]` by its YAML name, so renames in
  the UI cannot duplicate a position and the YAML never overwrites UI edits.

### Pitfalls to watch

- **Name-based `unique_id`.** The current ID changes when the configured name
  changes. Replace it with a stable source key plus description key, and migrate
  ([The entity registry](https://contributors.home-assistant.io/core/entities/registry/)).
- **Same orderbook id configured twice.** USD and SEK variants of the same
  stock collide if the unique ID or device identifier is just the orderbook id.
  Include a stable instance discriminator, such as a config entry or subentry ID
  ([The entity
  registry](https://contributors.home-assistant.io/core/entities/registry/)).
  Holding several positions of one instrument is now handled inside the entry:
  each holding has its own random key, so neither the device identifier nor the
  entity unique IDs collide.
- **`MONETARY` plus `MEASUREMENT`.** Invalid per the sensor docs. Choose
  `None` + `MEASUREMENT` or `MONETARY` + no state class ([Sensor
  entity](https://contributors.home-assistant.io/core/entities/sensor/)).
- **One API call per entity.** Use a coordinator; otherwise ten sensors means
  ten times the requests and rate limiting. Do not mutate the shared coordinator
  payload for currency conversion ([Poll at an appropriate
  interval](https://contributors.home-assistant.io/core/quality-scale/appropriate-polling/)).
- **Device linking without a config entry.** It warns today and stops working
  in 2027.8 ([The entity
  registry](https://contributors.home-assistant.io/core/entities/registry/)).
- **Changing defaults for existing users.** `entity_registry_enabled_default`
  only applies at first registration, so flipping it later does not help or
  hurt existing entries ([Disable noisy or less popular
  entities](https://contributors.home-assistant.io/core/quality-scale/entity-disabled-by-default/)).
- **Using `disabled_by` as an options model.** Do not create deselected
  entities and disable them; do not create them at all ([The entity
  registry](https://contributors.home-assistant.io/core/entities/registry/)).
- **Removing attributes without warning.** Templates and automations break.
  Add entities first, deprecate, then remove in a major release ([Vacuum battery
  properties are
  deprecated](https://contributors.home-assistant.io/blog/2025/07/02/vacuum-battery-properties-deprecated/)).
- **Recorder bloat.** Historical price arrays, dividends, and company
  descriptions in attributes are written on every state change and can exceed
  the 16 KiB attribute limit ([State and
  attributes](https://contributors.home-assistant.io/core/entities/state-attributes/)).

## Sources

Official documentation and blog:

- [State and attributes](https://contributors.home-assistant.io/core/entities/state-attributes/)
- [Sensor entity](https://contributors.home-assistant.io/core/entities/sensor/)
- [The entity class](https://contributors.home-assistant.io/core/entities/entity-class/)
- [The entity registry](https://contributors.home-assistant.io/core/entities/registry/)
- [Naming entities](https://contributors.home-assistant.io/core/entities/naming/)
- [Config entries](https://contributors.home-assistant.io/core/integrations/config-entries/)
- [Entity registry (integration side)](https://contributors.home-assistant.io/core/integrations/entity-registry/)
- [Integration quality scale](https://contributors.home-assistant.io/core/quality-scale/)
- [All quality scale rules](https://contributors.home-assistant.io/core/quality-scale/rules/)
- [has-entity-name](https://contributors.home-assistant.io/core/quality-scale/has-entity-name/)
- [entity-unique-id](https://contributors.home-assistant.io/core/quality-scale/entity-unique-id/)
- [entity-translations](https://contributors.home-assistant.io/core/quality-scale/entity-translations/)
- [entity-category](https://contributors.home-assistant.io/core/quality-scale/entity-category/)
- [entity-device-class](https://contributors.home-assistant.io/core/quality-scale/entity-device-class/)
- [entity-disabled-by-default](https://contributors.home-assistant.io/core/quality-scale/entity-disabled-by-default/)
- [devices](https://contributors.home-assistant.io/core/quality-scale/devices/)
- [appropriate-polling](https://contributors.home-assistant.io/core/quality-scale/appropriate-polling/)
- [parallel-updates](https://contributors.home-assistant.io/core/quality-scale/parallel-updates/)
- [Translating the name and attributes of entities](https://contributors.home-assistant.io/blog/2023/03/27/entity_name_translations/)
- [Vacuum battery properties are deprecated](https://contributors.home-assistant.io/blog/2025/07/02/vacuum-battery-properties-deprecated/)

Architecture decisions:

- [RFC: Measurable attributes should be sensors (#8)](https://github.com/home-assistant/architecture/issues/8)
- [Standardize the handling of entity attributes (#680)](https://github.com/home-assistant/architecture/discussions/680)

Core examples:

- [Awair sensor platform](https://github.com/home-assistant/core/blob/dev/homeassistant/components/awair/sensor.py)
- [Sense sensor platform](https://github.com/home-assistant/core/blob/dev/homeassistant/components/sense/sensor.py)
- [Alpha Vantage sensor platform (legacy counterexample)](https://github.com/home-assistant/core/blob/dev/homeassistant/components/alpha_vantage/sensor.py)

Dependency:

- [pyavanza](https://github.com/claha/pyavanza) (local checkout at 0.9.0; see
  `pyavanza/__init__.py` and `CHANGELOG.md`)
