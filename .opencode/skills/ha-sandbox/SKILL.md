---
name: Home Assistant sandbox testing
description: Run this Avanza Home Assistant integration in an isolated HA sandbox and verify config flow, options flow, YAML import, coordinator data, sensor entities, unique IDs, disabled defaults, and attributes. Use for changes to config_flow.py, coordinator.py, data.py, sensor.py, translations, or any "does this load in Home Assistant" question.
---

# Home Assistant sandbox testing

Test against a real Home Assistant runtime and the live Avanza API. The harness
is `scripts/ha_sandbox.py` at the repository root. It creates its own config
directory under `/tmp`; do not add sandbox files to the repository.

## 1. Create the sandbox environment

Skip this step if `/tmp/ha-avanza-venv` already has Home Assistant installed.

```sh
nix --extra-experimental-features 'nix-command flakes' shell \
  nixpkgs#python313 nixpkgs#gcc nixpkgs#pkg-config --command bash -c '
    python -m venv /tmp/ha-avanza-venv
    /tmp/ha-avanza-venv/bin/pip install --upgrade pip
    /tmp/ha-avanza-venv/bin/pip install -r scripts/requirements-ha-sandbox.txt
  '
```

`gcc` is required because `lru-dict` has no wheel on this platform. Done when
`/tmp/ha-avanza-venv/bin/python -c "import homeassistant, pyavanza"` exits 0.

### Oldest supported release

For changes that depend on the Home Assistant version, also test the minimum in
`hacs.json` in a second environment:

```sh
nix --extra-experimental-features 'nix-command flakes' shell \
  nixpkgs#python313 nixpkgs#gcc nixpkgs#pkg-config --command bash -c '
    python -m venv /tmp/ha-avanza-venv-oldest
    /tmp/ha-avanza-venv-oldest/bin/pip install homeassistant==2024.12.0 \
      "pycares<5" pyavanza==0.9.0 voluptuous-serialize
  '
```

`pycares<5` is required because the `aiodns` that 2024.12 pins fails every
request with newer versions.

## 2. Run the scenarios

From the repository root:

```sh
/tmp/ha-avanza-venv/bin/python scripts/ha_sandbox.py --scenario all
```

For the oldest supported release, use its own environment and config directory:

```sh
/tmp/ha-avanza-venv-oldest/bin/python scripts/ha_sandbox.py --scenario all \
  --config-dir /tmp/ha-avanza-config-oldest
```

Use `--scenario search`, `manual`, or `yaml` for a single path. The harness
removes `/tmp/ha-avanza-config/.storage` at the start of a run, links
`custom_components/avanza_stock` into the config directory, drives the real
config flow, and asserts the resulting entries, devices, entities, and values.

Done when the command prints `PASS` for every check and exits 0.

## 3. What the harness covers

- **search** — menu → search `"Avanza Bank"` → select `5361` → details with
  shares and purchase price → entry/device → live values → options-flow reload
  → scan interval update → duplicate abort.
- **manual** — menu → manual → `id: 0` with purchase price and currency →
  price/total value → missing-price validation.
- **yaml** — YAML import with `monitored_conditions`, `show_trending_icon`, and
  `scan_interval` → ETF `12251` entry → live values and deprecated-key warning.

Every form schema is serialized with `voluptuous_serialize` to catch validators
that the frontend cannot render. The assertions also check the entity registry
against `SENSOR_TYPES`, the enabled default set, the absence of custom state
attributes, the expected units, and the coordinator update interval.

## 4. Update coverage when behavior changes

- Adding or removing a `SensorEntityDescription` updates the expected registry
  count automatically from `SENSOR_TYPES`; update the enabled-default set in
  `scripts/ha_sandbox.py` only when that set changes intentionally.
- Adding a translation key requires `translations/en.json`; the harness fails if
  description keys and sensor translations diverge.
- The live API and stable IDs can change. Prefer stable instruments:
  `5361` (Avanza stock), `12251` (XACT Bear ETF), `325406` (Spiltan fund),
  `19000` (index).

## 5. Clean up

```sh
rm -rf /tmp/ha-avanza-config
```

Keep `/tmp/ha-avanza-venv` for later runs unless it is stale.

## Harness notes

- The script patches `async_get_clientsession` in `config_flow` and `coordinator`
  to a plain `aiohttp` session because a minimal HA instance does not load the
  `network` component. The real integration still uses HA's session.
- It initializes `ConfigEntries` and the entity/device registries directly; this
  is a test harness, not an integration pattern.
- Search results must be filtered to supported types; `hits[].orderBookId` is a
  string.
- Do not run this against a production Home Assistant config.
