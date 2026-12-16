from app.constants.financial_overview import STALE_PRICE_DAYS, NetWorthComponent


class ValuationMode:

    # units x current price: funds, stocks, gold (grams x rate per gram)
    MARKET = "MARKET"

    # Amounts entered as they are - invested amount and current value as
    # per the passbook / certificate (SSY, NSC ...). Stored on the holding
    # as units = 1, average_price = invested amount, current_price =
    # current value, so the holding maths stay the same.
    VALUE = "VALUE"

    ALL = [MARKET, VALUE]


class InvestmentType:

    MF = "MF"

    STOCK = "STOCK"

    GOLD = "GOLD"

    # National Pension System
    NPS = "NPS"

    # Sukanya Samriddhi Yojana
    SSY = "SSY"

    # National Savings Certificate
    NSC = "NSC"

    # Kisan Vikas Patra
    KVP = "KVP"

    # Senior Citizens Savings Scheme
    SCSS = "SCSS"

    # Post Office Recurring Deposit
    PO_RD = "PO_RD"

    # Life insurance (endowment / money back) - surrender / fund value
    LIC = "LIC"

    OTHER = "OTHER"

    ALL = [MF, STOCK, GOLD, NPS, SSY, NSC, KVP, SCSS, PO_RD, LIC, OTHER]

    # Holdings kept up to date by the CAS import - the import may close
    # them (0 units) when they are not in the statement any more, and they
    # take no manual payments
    IMPORTED = [MF, STOCK]

    # Priced by the market data (AMFI NAV / NSE / BSE close): the price is
    # the one of the investment master, never stored on the holding
    MARKET_DATA = [MF, STOCK]


# Holdings whose value changes rarely (passbook / certificate) are
# flagged as old after a year
VALUE_STALE_DAYS = 365

# Funds / stocks get a price every trading day from the market data -
# a price older than a week means the daily jobs are not running
MARKET_DATA_STALE_DAYS = 7

# investment_master.investment_type -> how it is valued and shown.
#   net_worth_component  NetWorthComponent of its holdings
#   unit_label / price_label  MARKET types only
#   stale_after_days  value not updated for this many days = old
#   allows_payments  DEPOSIT / WITHDRAWAL (VALUE) or BUY / SELL (MARKET)
#                    can be recorded on its holdings
#   priced_by_market_data  price of the investment master (MF / STOCK)
INVESTMENT_TYPES = {
    InvestmentType.MF: {
        "label": "Mutual Fund",
        "valuation_mode": ValuationMode.MARKET,
        "net_worth_component": NetWorthComponent.MUTUAL_FUNDS,
        "unit_label": "Units",
        "price_label": "NAV",
        "stale_after_days": MARKET_DATA_STALE_DAYS,
        "allows_payments": False,
        "priced_by_market_data": True,
    },
    InvestmentType.STOCK: {
        "label": "Stock",
        "valuation_mode": ValuationMode.MARKET,
        "net_worth_component": NetWorthComponent.STOCKS,
        "unit_label": "Qty",
        "price_label": "Price",
        "stale_after_days": MARKET_DATA_STALE_DAYS,
        "allows_payments": False,
        "priced_by_market_data": True,
    },
    InvestmentType.GOLD: {
        "label": "Gold",
        "valuation_mode": ValuationMode.MARKET,
        "net_worth_component": NetWorthComponent.GOLD,
        "unit_label": "Grams",
        "price_label": "Rate / gram",
        "stale_after_days": STALE_PRICE_DAYS,
        "allows_payments": True,
        "priced_by_market_data": False,
    },
    InvestmentType.NPS: {
        "label": "NPS",
        "valuation_mode": ValuationMode.MARKET,
        "net_worth_component": NetWorthComponent.OTHER_INVESTMENTS,
        "unit_label": "Units",
        "price_label": "NAV",
        "stale_after_days": STALE_PRICE_DAYS,
        "allows_payments": True,
        "priced_by_market_data": False,
    },
    InvestmentType.SSY: {
        "label": "Sukanya Samriddhi Yojana",
        "valuation_mode": ValuationMode.VALUE,
        "net_worth_component": NetWorthComponent.SAVING_SCHEMES,
        "unit_label": None,
        "price_label": None,
        "stale_after_days": VALUE_STALE_DAYS,
        "allows_payments": True,
        "priced_by_market_data": False,
    },
    InvestmentType.NSC: {
        "label": "National Savings Certificate",
        "valuation_mode": ValuationMode.VALUE,
        "net_worth_component": NetWorthComponent.SAVING_SCHEMES,
        "unit_label": None,
        "price_label": None,
        "stale_after_days": VALUE_STALE_DAYS,
        "allows_payments": True,
        "priced_by_market_data": False,
    },
    InvestmentType.KVP: {
        "label": "Kisan Vikas Patra",
        "valuation_mode": ValuationMode.VALUE,
        "net_worth_component": NetWorthComponent.SAVING_SCHEMES,
        "unit_label": None,
        "price_label": None,
        "stale_after_days": VALUE_STALE_DAYS,
        "allows_payments": True,
        "priced_by_market_data": False,
    },
    InvestmentType.SCSS: {
        "label": "Senior Citizens Savings Scheme",
        "valuation_mode": ValuationMode.VALUE,
        "net_worth_component": NetWorthComponent.SAVING_SCHEMES,
        "unit_label": None,
        "price_label": None,
        "stale_after_days": VALUE_STALE_DAYS,
        "allows_payments": True,
        "priced_by_market_data": False,
    },
    InvestmentType.PO_RD: {
        "label": "Post Office RD",
        "valuation_mode": ValuationMode.VALUE,
        "net_worth_component": NetWorthComponent.SAVING_SCHEMES,
        "unit_label": None,
        "price_label": None,
        "stale_after_days": VALUE_STALE_DAYS,
        "allows_payments": True,
        "priced_by_market_data": False,
    },
    InvestmentType.LIC: {
        "label": "Life Insurance",
        "valuation_mode": ValuationMode.VALUE,
        "net_worth_component": NetWorthComponent.OTHER_INVESTMENTS,
        "unit_label": None,
        "price_label": None,
        "stale_after_days": VALUE_STALE_DAYS,
        "allows_payments": True,
        "priced_by_market_data": False,
    },
    InvestmentType.OTHER: {
        "label": "Other",
        "valuation_mode": ValuationMode.VALUE,
        "net_worth_component": NetWorthComponent.OTHER_INVESTMENTS,
        "unit_label": None,
        "price_label": None,
        "stale_after_days": VALUE_STALE_DAYS,
        "allows_payments": True,
        "priced_by_market_data": False,
    },
}

# Type stored before the list existed (e.g. by an older import) - valued
# like a fund / stock, shown under "Other Investments"
UNKNOWN_TYPE = {
    "valuation_mode": ValuationMode.MARKET,
    "net_worth_component": NetWorthComponent.OTHER_INVESTMENTS,
    "unit_label": "Units",
    "price_label": "Price",
    "stale_after_days": STALE_PRICE_DAYS,
    "allows_payments": False,
    "priced_by_market_data": False,
}
