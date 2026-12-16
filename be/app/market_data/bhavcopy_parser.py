"""
Bhavcopy - day end prices of an exchange. Three layouts, found from the
header:

  UDiFF (NSE and BSE, from 8 July 2024)
    TradDt,BizDt,Sgmt,Src,FinInstrmTp,FinInstrmId,ISIN,TckrSymb,SctySrs,...,
    FinInstrmNm,OpnPric,HghPric,LwPric,ClsPric,LastPric,PrvsClsgPric,...,
    TtlTradgVol,...
    NSE: TckrSymb = trading symbol. BSE: FinInstrmId = scrip code,
    SctySrs = group.

  NSE before UDiFF (cmDDMONYYYYbhav.csv)
    SYMBOL,SERIES,OPEN,HIGH,LOW,CLOSE,LAST,PREVCLOSE,TOTTRDQTY,TOTTRDVAL,
    TIMESTAMP,TOTALTRADES,ISIN

  BSE before UDiFF (EQ_ISINCODE_DDMMYY.CSV)
    SC_CODE,SC_NAME,SC_GROUP,SC_TYPE,OPEN,HIGH,LOW,CLOSE,LAST,PREVCLOSE,
    NO_TRADES,NO_OF_SHRS,NET_TURNOV,TDCLOINDI,ISIN_CODE,TRADING_DATE,...

Only shares / units are kept: NSE series of NSE_STOCK_SERIES, BSE groups
not in BSE_EXCLUDED_GROUPS (app/constants/market_data.py).
"""
from datetime import date

from app.constants.market_data import (
    BSE_EXCLUDED_GROUPS,
    NSE_STOCK_SERIES,
    PriceMarket,
)
from app.market_data.parsing import (
    clean_text,
    has_columns,
    read_rows,
    to_date,
    to_decimal,
    to_int,
)
from app.market_data.records import ExchangePrice

DATE_FORMATS = ("%Y-%m-%d", "%d-%b-%Y", "%d-%b-%y", "%d-%m-%Y", "%d/%m/%Y", "%Y%m%d")


class BhavcopyFormatError(ValueError):
    """The file is not a bhavcopy (unknown columns)."""


def parse_bhavcopy(text: str, market: str, day: date) -> list[ExchangePrice]:
    """
    Share prices of the file. `day` is the trading day asked for - used
    when a row has no readable date.
    """
    rows = read_rows(text)
    if not rows:
        return []

    if has_columns(rows, "isin", "clspric"):
        parse_row = udiff_row
    elif market == PriceMarket.NSE and has_columns(rows, "symbol", "close", "isin"):
        parse_row = nse_legacy_row
    elif market == PriceMarket.BSE and has_columns(rows, "sccode", "close"):
        parse_row = bse_legacy_row
    else:
        raise BhavcopyFormatError(f"Unknown {market} bhavcopy columns: {', '.join(rows[0])}")

    prices = []
    for row in rows:
        price = parse_row(row, market, day)
        if price is None or not is_share(price):
            continue
        prices.append(price)
    return prices


def is_share(price: ExchangePrice) -> bool:
    if price.market == PriceMarket.NSE:
        return (price.series or "") in NSE_STOCK_SERIES
    return (price.series or "") not in BSE_EXCLUDED_GROUPS


def build(market, day, isin, code, series, name, close, **values) -> ExchangePrice | None:
    code = clean_text(code)
    close = to_decimal(close)
    if not code or close is None or close <= 0:
        return None
    isin = clean_text(isin)
    return ExchangePrice(
        market=market,
        trade_date=day,
        isin=isin.upper() if isin and len(isin) == 12 else None,
        code=code.upper(),
        series=(clean_text(series) or "").upper() or None,
        name=clean_text(name),
        close=close,
        **values,
    )


def udiff_row(row: dict, market: str, day: date) -> ExchangePrice | None:
    code = row.get("tckrsymb") if market == PriceMarket.NSE else row.get("fininstrmid")
    return build(
        market,
        to_date(row.get("traddt"), DATE_FORMATS) or day,
        row.get("isin"),
        code,
        row.get("sctysrs"),
        row.get("fininstrmnm"),
        row.get("clspric"),
        open=to_decimal(row.get("opnpric")),
        high=to_decimal(row.get("hghpric")),
        low=to_decimal(row.get("lwpric")),
        previous_close=to_decimal(row.get("prvsclsgpric")),
        volume=to_int(row.get("ttltradgvol")),
    )


def nse_legacy_row(row: dict, market: str, day: date) -> ExchangePrice | None:
    return build(
        market,
        to_date(row.get("timestamp"), DATE_FORMATS) or day,
        row.get("isin"),
        row.get("symbol"),
        row.get("series"),
        None,
        row.get("close"),
        open=to_decimal(row.get("open")),
        high=to_decimal(row.get("high")),
        low=to_decimal(row.get("low")),
        previous_close=to_decimal(row.get("prevclose")),
        volume=to_int(row.get("tottrdqty")),
    )


def bse_legacy_row(row: dict, market: str, day: date) -> ExchangePrice | None:
    return build(
        market,
        to_date(row.get("tradingdate"), DATE_FORMATS) or day,
        row.get("isincode"),
        row.get("sccode"),
        row.get("scgroup"),
        row.get("scname"),
        row.get("close"),
        open=to_decimal(row.get("open")),
        high=to_decimal(row.get("high")),
        low=to_decimal(row.get("low")),
        previous_close=to_decimal(row.get("prevclose")),
        volume=to_int(row.get("noofshrs")),
    )
