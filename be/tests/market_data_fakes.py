"""
Test doubles of the market data sources (app/market_data/feeds.py) and
the sample files of tests/fixtures/market_data - no network in the tests.
"""
import json
from pathlib import Path

from app.market_data.http_client import MarketDataDownloadError

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "market_data"

EQUITY_LIST_URL = "https://nse.test/EQUITY_L.csv"
SME_LIST_URL = "https://nse.test/SME_EQUITY_L.csv"
ETF_LIST_URL = "https://nse.test/eq_etfseclist.csv"
SECTOR_LIST_URL = "https://nse.test/ind_nifty500list.csv"


def fixture_text(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def fixture_json(name: str):
    return json.loads(fixture_text(name))


def failure(url="https://source.test/file"):
    return MarketDataDownloadError(url, "HTTP 503")


class FakeFeeds:
    """
    Same methods as MarketDataFeeds. A value that is an Exception is
    raised; a missing one is "file not found" (None). Calls are recorded.
    """

    def __init__(
        self,
        nav_all=None,
        schemes=None,
        lists=None,
        sectors=None,
        bhavcopies=None,
    ):
        self.nav_all = nav_all
        # {amfi code: JSON (dict) / Exception}
        self.schemes = schemes or {}
        # {url: text / Exception}
        self.lists = lists if lists is not None else {}
        self.sectors = sectors if sectors is not None else {}
        # {(market, day): text / Exception}
        self.bhavcopies = bhavcopies or {}
        self.calls = []
        self.pauses = 0
        self.closed = False

    @staticmethod
    def answer(value):
        if isinstance(value, Exception):
            raise value
        return value

    def close(self):
        self.closed = True

    def pause(self):
        self.pauses += 1

    def amfi_nav_all(self):
        self.calls.append(("amfi",))
        return self.answer(self.nav_all)

    def mfapi_scheme(self, amfi_code):
        self.calls.append(("mfapi", amfi_code))
        return self.answer(self.schemes.get(amfi_code))

    def equity_list_urls(self):
        return list(self.lists)

    def sector_list_urls(self):
        return list(self.sectors)

    def download(self, url):
        self.calls.append(("download", url))
        if url in self.lists:
            return self.answer(self.lists[url])
        return self.answer(self.sectors.get(url))

    def bhavcopy(self, market, day):
        self.calls.append(("bhavcopy", market, day))
        return self.answer(self.bhavcopies.get((market, day)))


def stock_lists(**overrides):
    """The three NSE equity lists of the fixtures."""
    lists = {
        EQUITY_LIST_URL: fixture_text("nse_equity_list.csv"),
        SME_LIST_URL: fixture_text("nse_sme_list.csv"),
        ETF_LIST_URL: fixture_text("nse_etf_list.csv"),
    }
    lists.update(overrides)
    return lists


def sector_lists():
    return {SECTOR_LIST_URL: fixture_text("nifty500.csv")}
