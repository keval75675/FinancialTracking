"""
Rows read from the market data files (app/market_data/*_parser.py) -
plain values, no database.
"""
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal


@dataclass
class AmfiScheme:
    """One scheme of AMFI NAVAll.txt."""

    amfi_code: str
    name: str
    isin_growth: str | None = None
    isin_reinvest: str | None = None
    # Section headings above the scheme
    amc_name: str | None = None
    scheme_type: str | None = None
    category: str | None = None
    # From the name (app/utils/mf_scheme.py)
    plan_type: str | None = None
    option_type: str | None = None
    # None when AMFI shows no NAV (N.A.)
    nav: Decimal | None = None
    nav_date: date | None = None

    @property
    def isins(self) -> list[str]:
        return [isin for isin in (self.isin_growth, self.isin_reinvest) if isin]


@dataclass
class NavPoint:
    nav_date: date
    nav: Decimal


@dataclass
class MfapiScheme:
    """NAV history of a scheme (api.mfapi.in/mf/{code})."""

    amfi_code: str
    name: str | None = None
    fund_house: str | None = None
    scheme_type: str | None = None
    category: str | None = None
    isin_growth: str | None = None
    isin_reinvest: str | None = None
    # oldest first
    navs: list[NavPoint] = field(default_factory=list)


@dataclass
class ListedStock:
    """One row of an NSE equity list (main board / SME / ETF)."""

    symbol: str
    name: str
    series: str | None
    isin: str
    listing_date: date | None = None


@dataclass
class ExchangePrice:
    """One row of a bhavcopy (NSE / BSE day end prices)."""

    market: str
    trade_date: date
    isin: str | None
    # NSE trading symbol / BSE scrip code
    code: str
    # NSE series / BSE group
    series: str | None
    name: str | None
    close: Decimal
    open: Decimal | None = None
    high: Decimal | None = None
    low: Decimal | None = None
    previous_close: Decimal | None = None
    volume: int | None = None
