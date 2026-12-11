# Agent notes

Custom Home Assistant integration for Avanza stock data. The integration lives in
`custom_components/avanza_stock/`; user documentation is `README.md`. Data comes
from Avanza's `stock-guide` endpoints through `pyavanza==0.9.0`.

## Layout

- `__init__.py` — config entry setup, coordinator registration, unload/reload.
- `config_flow.py` — search/manual add flow, options flow, YAML import.
- `coordinator.py` — one `DataUpdateCoordinator` per entry, configurable refresh
  (default 15 minutes), currency conversion, manual holdings.
- `data.py` — fetches and combines the split endpoints; `build_values()` is pure.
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

- One config entry per instrument instance → one device → stable
  `unique_id = f"{entry.entry_id}_{description.key}"`.
- Add a value as a `SensorEntityDescription` in `sensor.py` with a
  `translation_key`; dynamic values do not go in `extra_state_attributes`.
- Default-enable only price, change, change percent, and holding-derived values.
  Set `entity_registry_enabled_default=False` for optional sensors.
- Fetch through the coordinator once per entry; never fetch per entity.
- `SensorDeviceClass.MONETARY` does not combine with
  `SensorStateClass.MEASUREMENT`.
- `pyavanza.InstrumentType` selects the details endpoint; quote and history use
  the generic `stock-guide` endpoints for every instrument type.
- User-facing names live in `translations/en.json`; config keys live in
  `const.py`.
- YAML is an import path only. `monitored_conditions` is accepted and ignored;
  `scan_interval` and `show_trending_icon` are imported as options.
- Let release-please update `manifest.json`; do not edit its version by hand.

## Release

Conventional Commits drive release-please on `main`. Mark breaking changes with
`!` or a `BREAKING CHANGE:` footer. The release PR is the only place the version
changes; merge it only when the user asks to publish.
