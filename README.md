# sensor.avanza_stock

[![GitHub Release][releases-shield]][releases]
[![GitHub Activity][commits-shield]][commits]
[![License][license-shield]](LICENSE)

[![Marketplace][marketplacebadge]][marketplace]
![Project Maintenance][maintenance-shield]

_Custom integration to get stock data from [Avanza](https://www.avanza.se) for
[Home Assistant](https://www.home-assistant.io/)._

## Note

Avanza changed its API. This integration uses the new split endpoints through
`pyavanza` 0.9.0 and exposes the API payload as-is. Version 2.0.0 removed the
old attribute aliases and replaced the single attribute-heavy sensor with one
entity per value; see the [release notes][releases]. Prices are delayed by about
15 minutes.

The integration requires Home Assistant 2024.12 or newer. It is in the Home
Assistant Marketplace catalog. On Home Assistant 2026.11 and newer, HACS is
built in as the Marketplace; on older versions the same repository still
installs through HACS. Both use the same catalog and the same `hacs.json`.

<!-- ha-marketplace:exclude-start -->
## Installation

**Home Assistant 2026.11 or newer (Marketplace)**

HACS is now the built-in **Marketplace**. Open **Settings > Marketplace**,
search for **Avanza Stock**, and install it. Restart Home Assistant if asked,
then add the integration from **Settings > Devices & services**.

**Home Assistant 2026.10 or older (HACS)**

Install [HACS](https://hacs.xyz/) if you don't have it yet, then find this
custom integration in the HACS store under integrations.

**Manual**

Copy the contents of `custom_components/avanza_stock` into your
`config/custom_components/avanza_stock` directory. For example, `sensor.py`
ends up at `/config/custom_components/avanza_stock/sensor.py`.
<!-- ha-marketplace:exclude-end -->

## Configuration

Add the integration from **Settings > Devices & services > Add integration >
Avanza Stock**, choose **Search for an instrument**, search by name or ticker,
select the result, then fill in:

- **Avanza id** (required): prefilled from the search result, see below.
- **Name** (optional): the device name. Defaults to the name from Avanza.
- **Shares** (optional): enables the total value and total change sensors.
- **Purchase price** (optional): enables the profit/loss sensors.
- **Purchase date** (optional): adds a diagnostic sensor.
- **Conversion currency id** and **Invert conversion currency** (optional):
  convert the price to another currency.
- **Currency override** (optional): override the currency from the API.
- **Trending icon** (optional): use an up/down icon on the price entity instead
  of the static cash icon.
- **Update interval** (optional): how often to poll Avanza, in seconds. The
  default is 900 (15 minutes).

Each configured instrument becomes its own device with separate sensor
entities. Price, change, change percent, and the total value/profit/loss sensors
enabled by your holding details are enabled by default. Historical prices, key
ratios, volume, dividends, fund/ETF details, and metadata are disabled by
default; enable them from the entity settings if you want them.

The sensors have no extra state attributes. Every value is its own entity, so
Home Assistant can track and record each value separately.

The Avanza id is fixed when the entry is created. To point an entry at another
instrument, remove it and add it again.

Set the id to `0` for a holding Avanza does not track. A purchase price and
currency are then required; the purchase price becomes the price state. Extra
holdings of such an entry are valued at their own purchase price, or at the
entry's price when they have none.

### Several holdings of one instrument

One config entry owns one instrument, so track several positions of the same
instrument as holdings of that entry. Open the entry's **Configure** dialog and
choose **Add a holding** for each person or account. A holding has its own name,
shares, purchase price, and purchase date.

Each holding becomes its own device under the instrument, named after the
instrument and the holding, for example `Test ETF (Alice)`. It carries the
per-holding sensors: total value, total change, profit/loss, profit/loss
percent, total profit/loss, and the diagnostic shares and purchase details.
Price, change, and the other market data stay on the instrument device, so the
instrument is still fetched and polled once.

The holding details on **Instrument and default holding** are the position that
belongs to the entry itself. It keeps the entity ids and the history an entry
had before holdings existed, so nothing needs to be migrated.

Removing a holding with **Remove a holding** deletes its device and entities
when you save.

The Configure dialog is a menu; edits are collected while the flow runs and only
written when you choose **Save changes**. Closing the dialog without saving
discards them. The Avanza id is not part of the menu: an entry stays pointed at
the instrument it was created for.

### Existing YAML configuration

Existing YAML configurations are imported into config entries on startup.
`scan_interval` (in seconds) and `show_trending_icon` are imported as options.
`monitored_conditions` is ignored because each value is now an entity. After the
import you can remove the YAML and manage the instrument from the UI.

Each YAML item is imported once. After that the UI owns its values: a restart
never overwrites them, and later YAML edits to an imported item are ignored.

YAML could list the same instrument more than once, once per person, with a
different `name`, `shares`, and purchase details. The first item creates the
config entry. Every further item with the same Avanza id becomes a holding of
that entry, labelled with the part of its `name` that is left when the words it
shares with the entry's instrument are stripped away: `Test ETF Alice` and
`Alice Test ETF` both become the holding `Alice`, and `Bob Test ETF`
under an entry named `Alice Test ETF` becomes `Bob`. Items without a name become
`Holding`, `Holding 2`, and so on.

Keeping the YAML is safe, also after you rename, edit, or remove a holding in the
UI. An item you add to the YAML later is imported as a new holding, and removing
an item leaves its holding in place. Items are recognized by their `name`, so do
not change the name and the numbers of an item at the same time: it would be
imported again as a new holding.

### Searching and finding the id

Search by name or ticker when adding the integration. If you already know the
id, choose **Enter the id manually** instead. A search result that is not in the
list can also be entered manually from the result step.

The id is the number in the instrument's Avanza URL. The same id works for
stocks, ETFs, funds, and indices.

For currency conversion, search for the currency pair (for example `USD/SEK`)
and use its id as the conversion currency. If only the reverse pair exists,
enable `invert_conversion_currency`.

[commits-shield]: https://img.shields.io/github/commit-activity/y/custom-components/sensor.avanza_stock.svg?style=for-the-badge
[commits]: https://github.com/custom-components/sensor.avanza_stock/commits/master
[marketplace]: https://www.home-assistant.io/integrations/marketplace/
[marketplacebadge]: https://img.shields.io/badge/Home%20Assistant-Marketplace-blue.svg?style=for-the-badge
[license-shield]: https://img.shields.io/github/license/custom-components/sensor.avanza_stock.svg?style=for-the-badge
[maintenance-shield]: https://img.shields.io/badge/maintainer-Claes%20Hallström%20%40claha-blue.svg?style=for-the-badge
[releases-shield]: https://img.shields.io/github/release/custom-components/sensor.avanza_stock.svg?style=for-the-badge
[releases]: https://github.com/custom-components/sensor.avanza_stock/releases
