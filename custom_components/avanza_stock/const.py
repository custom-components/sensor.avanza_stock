"""Constants for the Avanza Stock integration."""

DOMAIN = "avanza_stock"

CONF_STOCK = "stock"
CONF_SHARES = "shares"
CONF_PURCHASE_DATE = "purchase_date"
CONF_PURCHASE_PRICE = "purchase_price"
CONF_CONVERSION_CURRENCY = "conversion_currency"
CONF_INVERT_CONVERSION_CURRENCY = "invert_conversion_currency"

# Additional holdings of one instrument, stored in the config entry options as
# a list of dicts. Each holding keeps its own shares and purchase details.
CONF_HOLDINGS = "holdings"
CONF_HOLDING_KEY = "key"

# The YAML items already imported into an entry, stored in the entry data. Each
# item is imported once, so later edits in the UI are never overwritten.
CONF_YAML_SOURCES = "yaml_sources"

# Legacy YAML key, still accepted and configurable from the UI.
CONF_SHOW_TRENDING_ICON = "show_trending_icon"

# Update interval in seconds. The YAML scan_interval option used seconds too.
DEFAULT_SCAN_INTERVAL = 15 * 60

# Integration attribute names mapped to the Avanza historical closing prices.
HISTORICAL_PERIODS = {
    "one_day": "oneDay",
    "one_week": "oneWeek",
    "one_month": "oneMonth",
    "three_months": "threeMonths",
    "six_months": "sixMonths",
    "start_of_year": "startOfYear",
    "one_year": "oneYear",
    "three_years": "threeYears",
    "five_years": "fiveYears",
    "ten_years": "tenYears",
}
