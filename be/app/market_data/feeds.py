"""
The market data sources (app/constants/market_data.py): which file to
download for what, and downloading it. The jobs only use this class - the
tests give them a fake one.

Every method returns the text of the file, or None when the file does
not exist (not published yet / holiday). A failed download raises
MarketDataDownloadError.
"""
import os
import time
from datetime import date

from app.constants.market_data import (
    AMFI_NAV_URL,
    BSE_BHAVCOPY_URL,
    BSE_LEGACY_BHAVCOPY_URL,
    DEFAULT_REQUEST_DELAY_SECONDS,
    MFAPI_SCHEME_URL,
    NSE_BHAVCOPY_URL,
    NSE_EQUITY_LIST_URLS,
    NSE_LEGACY_BHAVCOPY_URL,
    NSE_SECTOR_LIST_URLS,
    REQUEST_DELAY_ENV,
    UDIFF_FROM,
    PriceMarket,
)
from app.market_data.http_client import MarketDataHttpClient


def get_request_delay_seconds() -> float:
    try:
        seconds = float(os.getenv(REQUEST_DELAY_ENV, DEFAULT_REQUEST_DELAY_SECONDS))
    except ValueError:
        seconds = DEFAULT_REQUEST_DELAY_SECONDS
    return max(seconds, 0)


def bhavcopy_urls(market: str, day: date) -> list[str]:
    """
    URLs of the bhavcopy of a day, the expected format first (UDiFF from
    UDIFF_FROM on) - the other one is tried when it is missing.
    """
    month = day.strftime("%b").upper()
    if market == PriceMarket.NSE:
        udiff = NSE_BHAVCOPY_URL.format(date=day)
        legacy = NSE_LEGACY_BHAVCOPY_URL.format(date=day, month=month)
    elif market == PriceMarket.BSE:
        udiff = BSE_BHAVCOPY_URL.format(date=day)
        legacy = BSE_LEGACY_BHAVCOPY_URL.format(date=day)
    else:
        raise ValueError(f"No bhavcopy for market {market}")
    return [udiff, legacy] if day >= UDIFF_FROM else [legacy, udiff]


class MarketDataFeeds:
    def __init__(self, http: MarketDataHttpClient | None = None, request_delay: float | None = None, sleep=time.sleep):
        self.http = http or MarketDataHttpClient()
        self.request_delay = get_request_delay_seconds() if request_delay is None else request_delay
        self.sleep = sleep

    def close(self):
        self.http.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def pause(self):
        """Between the downloads of a history load."""
        if self.request_delay > 0:
            self.sleep(self.request_delay)

    # -----------------------------
    # Mutual funds
    # -----------------------------
    def amfi_nav_all(self) -> str | None:
        return self.http.get_text(AMFI_NAV_URL)

    def mfapi_scheme(self, amfi_code: str):
        """JSON of the NAV history of a scheme, None when unknown."""
        return self.http.get_json(MFAPI_SCHEME_URL.format(code=amfi_code))

    # -----------------------------
    # Stocks
    # -----------------------------
    def equity_list_urls(self) -> list[str]:
        return list(NSE_EQUITY_LIST_URLS)

    def sector_list_urls(self) -> list[str]:
        return list(NSE_SECTOR_LIST_URLS)

    def download(self, url: str) -> str | None:
        return self.http.get_text(url)

    def bhavcopy(self, market: str, day: date) -> str | None:
        for url in bhavcopy_urls(market, day):
            text = self.http.get_text(url)
            if text is not None:
                return text
        return None
