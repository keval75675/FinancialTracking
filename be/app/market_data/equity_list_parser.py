"""
NSE equity lists (main board EQUITY_L.csv, SME_EQUITY_L.csv, ETF list)
and index constituent lists (industry of each stock). Columns are found
by their names - the lists name them differently:

    SYMBOL,NAME OF COMPANY, SERIES, DATE OF LISTING, ..., ISIN NUMBER, FACE VALUE
    SYMBOL,NAME_OF_COMPANY,SERIES,DATE_OF_LISTING,...,ISIN_NUMBER,FACE_VALUE
    Symbol,Underlying,SecurityName,DateofListing,MarketLot,ISINNumber,FaceValue
    Company Name,Industry,Symbol,Series,ISIN Code
"""
from app.market_data.parsing import clean_text, pick, read_rows, to_date
from app.market_data.records import ListedStock

LISTING_DATE_FORMATS = ("%d-%b-%Y", "%d-%m-%Y", "%d/%m/%Y", "%Y-%m-%d")

SYMBOL = ("symbol",)
NAME = ("nameofcompany", "companyname", "securityname", "name")
SERIES = ("series",)
ISIN = ("isinnumber", "isincode", "isin")
LISTING_DATE = ("dateoflisting", "listingdate")
INDUSTRY = ("industry", "sector")

# ETF list has no series - ETFs trade in EQ
DEFAULT_SERIES = "EQ"


def parse_equity_list(text: str) -> list[ListedStock]:
    stocks = []
    for row in read_rows(text):
        symbol = clean_text(pick(row, *SYMBOL))
        isin = clean_text(pick(row, *ISIN))
        if not symbol or not isin or len(isin) != 12:
            continue
        stocks.append(
            ListedStock(
                symbol=symbol.upper(),
                name=clean_text(pick(row, *NAME)) or symbol.upper(),
                series=(clean_text(pick(row, *SERIES)) or DEFAULT_SERIES).upper(),
                isin=isin.upper(),
                listing_date=to_date(pick(row, *LISTING_DATE), LISTING_DATE_FORMATS),
            )
        )
    return stocks


def parse_sector_list(text: str) -> dict[str, str]:
    """{ISIN: industry}"""
    sectors = {}
    for row in read_rows(text):
        isin = clean_text(pick(row, *ISIN))
        industry = clean_text(pick(row, *INDUSTRY))
        if isin and industry:
            sectors[isin.upper()] = industry
    return sectors
