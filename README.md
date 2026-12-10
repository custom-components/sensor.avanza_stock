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
old attribute aliases; see the [changelog](#changelog).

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

key | type | description
:--- | :--- | :---
**platform (Required)**                    | string        | `avanza_stock`
**stock (Required)**                       | number / list | Stock id or list of stocks, see [here](#stock-configuration) and [here](#finding-stock-or-conversion-currency).
**name (Optional)**                        | string        | Name of the sensor. Default `avanza_stock_{stock}`. Redundant if stock is defined as a list.
**shares (Optional)**                      | number        | Number of shar, can be fractional. Redundant if stock is defined as a list.
**purchase_date (Optional)**                | string        | Date when stock was purchased. Redundant if stock is defined as a list. Does not get processed further.
**purchase_price (Optional)**              | number        | Price paid when stock was purchased (per share). Redundant if stock is defined as a list.
**conversion_currency (Optional)**         | number        | Index id used for currency conversion, see [here](#finding-stock-or-conversion-currency).
**monitored_conditions (Optional)**        | list          | Attributes to monitor, see [here](#monitored-conditions).
**show_trending_icon (Optional)**          | boolean       | Show trending icons (up/down/neutral) instead of cash icon, default false.
**invert_conversion_currency (Optional)** | boolean       | Wether or not to invert the conversion currency, default false.
**currency (Optional)**                    | string        | Overwrite currency given by the api.

### Stock configuration

key | type | description
:--- | :--- | :---
**id (Required)**                          | number  | Stock id, see [here](#finding-stock-or-conversion-currency).
**name (Optional)**                        | string  | Name of the sensor. Default `avanza_stock_{stock}`.
**shares (Optional)**                      | number  | Number of shares, can be fractional.
**purchase_date (Optional)**               | string  | Date when stock was purchased. Does not get processed further.
**purchase_price (Optional)**              | number  | Price paid when stock was purchased (per share).
**conversion_currency (Optional)**         | number  | Index id used for currency conversion, see [here](#finding-stock-or-conversion-currency).
**invert_conversion_currency (Optional)** | boolean | Wether or not to invert the conversion currency, default false.
**currency (Optional)**                    | string  | Overwrite currency given by the api.

### Monitored conditions

If no `monitored_conditions` is defined, change, changePercent and name will be tracked. Full list of available attributes, see [here](custom_components/avanza_stock/const.py#L19). Not every condition is available for every instrument type; unavailable values are exposed as `null`. Note that the data from the api is not realtime but lagging behind by 15 minutes.

### Finding stock or conversion currency

Go to [Avanza](https://www.avanza.se) and search for the stock you want to track. In the resulting url there is a number, this is the stock id needed for the configuration. Even though it is a Swedish bank it is possible to find stocks from the following countries: Sweden, USA, Denmark, Norway, Finland, Canada, Belgium, France, Italy, Netherlands, Portugal and Germany. To find conversion currencies search for example "USD/SEK" and look for the id in the resulting url. If you can not find your conversion try and search the reverse (NOK/SEK instead of SEK/NOK) and use the `invert_conversion_currency` to get your preffered currency.

## Example

**Configuration with default settings:**

```yaml
sensor:
  - platform: avanza_stock
    stock: 5361
```

**Configuration with custom settings:**

```yaml
sensor:
  - platform: avanza_stock
    name: Avanza Bank Holding
    stock: 5361
    monitored_conditions:
      - totalVolumeTraded
      - totalValueTraded
```

**Configuration with multiple stocks:**

```yaml
sensor:
  - platform: avanza_stock
    stock:
      - id: 5361
        name: Avanza Bank Holding
      - id: 8123
        name: Home Assistant
    monitored_conditions:
      - totalVolumeTraded
      - totalValueTraded
```

**Configuration with conversion currency:**

```yaml
sensor:
  - platform: avanza_stock
    stock:
      - id: 238449
        name: TESLA USD
        shares: 1
        purchase_price: 600
      - id: 238449
        name: TESLA SEK
        shares: 1
        conversion_currency: 19000
        purchase_price: 7000
      - id: 5361
        name: Avanza Bank Holding (NOK)
        conversion_currency: 53293
        invert_conversion_currency: true
```

**Configuration with untrackable stock, use id 0 and the purchase_price will be the current state:**

```yaml
sensor:
  - platform: avanza_stock
    stock:
      - id: 0
        name: MY STOCK
        shares: 1
        purchase_price: 600
        currency: SEK
```

**Configuration with trending icons:**

```yaml
sensor:
  - platform: avanza_stock
    stock: 5361
    show_trending_icon: true
    monitored_conditions:
      - change
      - changePercent
```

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

## Changelog

- 2.0.0  - Use the new Avanza split endpoints; attributes now follow the API payload and old aliases were removed
- 1.6.0  - Use get async session instead of create async session
- 1.5.4  - Add trend icons
- 1.5.3  - Less aggressive rounding
- 1.5.2  - Add minimum home-assistant version
- 1.5.1  - Bump pyavanza (becuase of aiohttp)
- 1.5.0  - Use latest pyavana with latest api changes
- 1.4.0  - Fix more attributes (dure to api changes)
- 1.3.0  - Support manual stock, i.e. not on avanza
- 1.2.0  - Support ETF
- 1.1.2  - Fix dividend
- 1.1.1  - Fix historical changes
- 1.1.0  - Use the new api
- 1.0.12 - Add unique id
- 1.0.11 - Rename device state attributes
- 1.0.10 - Safely remove divident attributes
- 1.0.9  - Add purchase date attribute (string manually set by user)
- 1.0.8  - Correct profit/loss when using conversion currency
- 1.0.7  - Overwrite currency given by the api
- 1.0.6  - Correct unit when using conversion currency
- 1.0.5  - Add option to invert conversion currency
- 1.0.4  - Configure conversion currency and define purchase price
- 1.0.3  - Allow to define multiple stocks
- 1.0.2  - Async update
- 1.0.1  - Allow fractional shares, add more change attributes
- 1.0.0  - Add number of shares as optional configuration
- 0.0.10 - Clean up monitored conditions
- 0.0.9  - Compare payment date with today's date, ignore time
- 0.0.8  - Ignore dividend if amount is zero, add resources.json and manfiest.json
- 0.0.7  - Changed to async setup
- 0.0.6  - Make sure dividend payment date has not passed
- 0.0.5  - Add dividends information
- 0.0.4  - Add companny information (description, marketCapital, sector, totalNumberOfShares)
- 0.0.3  - Add key ratios (directYield, priceEarningsRatio, volatility)
- 0.0.2  - Configure monitored conditions
- 0.0.1  - Initial version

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
