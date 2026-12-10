"""Constants for the Avanza Stock integration."""

from datetime import timedelta

DOMAIN = "avanza_stock"

CONF_STOCK = "stock"
CONF_SHARES = "shares"
CONF_PURCHASE_DATE = "purchase_date"
CONF_PURCHASE_PRICE = "purchase_price"
CONF_CONVERSION_CURRENCY = "conversion_currency"
CONF_INVERT_CONVERSION_CURRENCY = "invert_conversion_currency"

# Deprecated YAML keys. They are accepted during import so existing YAML
# configurations keep loading, but they no longer control anything.
CONF_SHOW_TRENDING_ICON = "show_trending_icon"

DEFAULT_UPDATE_INTERVAL = timedelta(minutes=15)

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
