# sensor.avanza_stock

[![GitHub Release][releases-shield]][releases]
[![GitHub Activity][commits-shield]][commits]
[![License][license-shield]](LICENSE)

[![Marketplace][marketplacebadge]][marketplace]
![Project Maintenance][maintenance-shield]
[![BuyMeCoffee][buymecoffeebadge]][buymecoffee]

_Custom integration to get stock data from [Avanza](https://www.avanza.se) for
[Home Assistant](https://www.home-assistant.io/)._

## Note

Avanza changed its API. This integration uses the new split endpoints through
`pyavanza` 0.9.0 and exposes the API payload as-is. Version 2.0.0 removed the
old attribute aliases; see the [release notes][releases]. Prices are delayed by
about 15 minutes.

The integration is in the Home Assistant Marketplace catalog. On Home Assistant
2026.11 and newer, HACS is built in as the Marketplace; on older versions the
same repository still installs through HACS. Both use the same catalog and the
same `hacs.json`.

<!-- ha-marketplace:exclude-start -->
## Installation

**Home Assistant 2026.11 or newer (Marketplace)**

HACS is now the built-in **Marketplace**. Open **Settings > Marketplace**,
search for **Avanza Stock**, and install it. This integration is configured in
YAML, so restart Home Assistant after installing, add the configuration below,
and restart again.

**Home Assistant 2026.10 or older (HACS)**

Install [HACS](https://hacs.xyz/) if you don't have it yet, then find this
custom integration in the HACS store under integrations.

**Manual**

Copy the contents of `custom_components/avanza_stock` into your
`config/custom_components/avanza_stock` directory. For example, `sensor.py`
ends up at `/config/custom_components/avanza_stock/sensor.py`.
<!-- ha-marketplace:exclude-end -->

## Configuration

This integration is configured in YAML. There is no UI setup flow yet.

The simplest setup is a single stock id:

```yaml
sensor:
  - platform: avanza_stock
    stock: 5361
```

To configure several stocks, use the list form. It also shows every optional
setting; only `id` is required:

```yaml
sensor:
  - platform: avanza_stock
    # Optional, applies to every stock in the list.
    # Default: change, changePercent, name.
    monitored_conditions:
      - change
      - changePercent
      - name
    show_trending_icon: true

    stock:
      - id: 5361
        # Default: avanza_stock_<id>.
        name: Avanza Bank Holding
        # Optional holding details. Shares may be fractional.
        shares: 10.5
        purchase_date: "2024-01-01"
        purchase_price: 250
        # Optional currency conversion, see below.
        conversion_currency: 19000
        invert_conversion_currency: false
        # Optional, overrides the currency from the API.
        currency: SEK
```

With a single stock id, the optional settings can be set at the top level
instead of under `stock`. A top-level `name`, `shares`, `purchase_price`,
`purchase_date`, `conversion_currency`, `invert_conversion_currency`, and
`currency` are only used when `stock` is a single id.

Set `id: 0` for a holding Avanza does not track; `purchase_price` then becomes
the state.

### Finding the id

Search for the instrument on [Avanza](https://www.avanza.se) and copy the number
from its URL. That number is the `id`, and the same id works for stocks, ETFs,
funds, and indices.

For currency conversion, search for the currency pair (for example `USD/SEK`)
and use its id as `conversion_currency`. If only the reverse pair exists, set
`invert_conversion_currency: true`.

## Usage

**Automation to send summary at 18:00 using telegram:**

```yaml
# Telegram Stock Summary
- alias: 'Telegram Stock Summary'
  initial_state: true

  trigger:
    - platform: time
      at: '18:00:00'

  action:
    - service: notify.telegram
      data:
        message: '
<b>Stock Summary </b>
<code>
{{ states.sensor.avanza_stock_5361.attributes.name }} : {{ states.sensor.avanza_stock_5361.attributes.changePercent }}
</code>
'
```

[buymecoffee]: https://www.buymeacoffee.com/claha
[buymecoffeebadge]: https://img.shields.io/badge/buy%20me%20a%20coffee-donate-yellow.svg?style=for-the-badge
[commits-shield]: https://img.shields.io/github/commit-activity/y/custom-components/sensor.avanza_stock.svg?style=for-the-badge
[commits]: https://github.com/custom-components/sensor.avanza_stock/commits/master
[marketplace]: https://www.home-assistant.io/integrations/marketplace/
[marketplacebadge]: https://img.shields.io/badge/Home%20Assistant-Marketplace-blue.svg?style=for-the-badge
[license-shield]: https://img.shields.io/github/license/custom-components/sensor.avanza_stock.svg?style=for-the-badge
[maintenance-shield]: https://img.shields.io/badge/maintainer-Claes%20Hallström%20%40claha-blue.svg?style=for-the-badge
[releases-shield]: https://img.shields.io/github/release/custom-components/sensor.avanza_stock.svg?style=for-the-badge
[releases]: https://github.com/custom-components/sensor.avanza_stock/releases
