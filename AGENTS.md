# Agent notes

Custom Home Assistant integration for Avanza stock data. The integration lives in
`custom_components/avanza_stock/`; user documentation is `README.md`. Data comes
from Avanza's `stock-guide` endpoints through `pyavanza==0.9.0`.

## Layout

- `__init__.py` — config entry setup, coordinator registration, unload/reload.
- `config_flow.py` — search/manual add flow, options flow (instrument settings
  and holdings), YAML import.
- `coordinator.py` — one `DataUpdateCoordinator` per entry, configurable refresh
  (default 15 minutes), currency conversion, per-holding values.
- `data.py` — fetches and combines the split endpoints; `build_values()` is pure.
- `holdings.py` — `Holding`, storage normalization, and parsing of the extra
  holdings of one instrument.
- `sensor.py` — `SENSOR_TYPES`, `AvanzaStockSensor`, YAML import shim.
- `const.py` — config keys and historical period mapping.
- `translations/en.json` — config, options, and entity strings.
- `docs/ha-entity-model-research.md` — entity/device/unique-id rationale.

## Commands

Use the existing tooling; do not introduce a new formatter.

```sh
pre-commit run --all-files
```

On NixOS the pre-commit Ruff hooks cannot start. Run the same checks from
nixpkgs instead:

```sh
nix --extra-experimental-features 'nix-command flakes' shell nixpkgs#ruff \
  --command bash -c 'ruff format . && ruff check .'
nix --extra-experimental-features 'nix-command flakes' shell nixpkgs#pre-commit \
  --command pre-commit run pretty-format-json --all-files
```

## Testing

There is no unit-test suite. Test changes to `config_flow.py`, `coordinator.py`,
`data.py`, `sensor.py`, translations, or entity metadata in a real Home Assistant
sandbox. Load the `ha-sandbox` skill before testing; it sets up an isolated HA
install and runs `scripts/ha_sandbox.py` against the live Avanza API.

Trigger the skill for: config flow, options flow, YAML import, coordinator/data
changes, sensor descriptions, translations, or "does this load in Home
Assistant".

## Conventions

- One config entry per instrument → one instrument device → stable
  `unique_id = f"{entry.entry_id}_{description.key}"`.
- Additional holdings of the same instrument live in `options["holdings"]` as
  dicts with a stable random `key`. Each becomes its own device
  (`identifiers={(DOMAIN, f"{entry_id}_{key}")}`, `via_device` the instrument)
  with `unique_id = f"{entry.entry_id}_{key}_{description.key}"`. Never derive
  the key from the label: labels are user-editable.
- Mark descriptions that need a holding's shares or purchase price with
  `holding_scope=True`; `sensor.async_setup_entry` then adds them per holding.
  The entry-level shares and purchase details stay on the instrument device as
  the default holding so existing entity ids keep working.
- Add a value as a `SensorEntityDescription` in `sensor.py` with a
  `translation_key`; dynamic values do not go in `extra_state_attributes`.
- Default-enable only price, change, change percent, and holding-derived values.
  Set `entity_registry_enabled_default=False` for optional sensors.
- Fetch through the coordinator once per entry; never fetch per entity. Holdings
  reuse the same payload and only recompute `build_values()`, which is pure.
- `SensorDeviceClass.MONETARY` does not combine with
  `SensorStateClass.MEASUREMENT`.
- `pyavanza.InstrumentType` selects the details endpoint; quote and history use
  the generic `stock-guide` endpoints for every instrument type.
- User-facing names live in `translations/en.json`; config keys live in
  `const.py`.
- YAML is an import path only. `monitored_conditions` is accepted and ignored;
  `scan_interval` and `show_trending_icon` are imported as options. Repeated
  instruments in the YAML become holdings of the first entry. Each item is
  imported once and recorded in `data["yaml_sources"]`; never match an item by
  the entry title or a holding label, and never overwrite stored values.
- The options flow is a menu (`init`) over `instrument`, the holding steps, and
  `save`; changes only persist in `save`, which is also where removed holdings'
  devices and entities are cleaned up.
- Let release-please update `manifest.json`; do not edit its version by hand.

## Release

Conventional Commits drive release-please on `main`. Mark breaking changes with
`!` or a `BREAKING CHANGE:` footer. The release PR is the only place the version
changes; merge it only when the user asks to publish.
