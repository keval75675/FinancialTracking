"""
Downloads (app/market_data/http_client.py) and the sources
(app/market_data/feeds.py) against a fake HTTP transport - retries,
missing files, zip files, encodings and the URLs asked for.
"""
import io
import json
import zipfile
from datetime import date

import httpx
import pytest

from app.constants.market_data import AMFI_NAV_URL, HTTP_HEADERS
from app.market_data.feeds import MarketDataFeeds, bhavcopy_urls, get_request_delay_seconds
from app.market_data.http_client import (
    MarketDataDownloadError,
    MarketDataHttpClient,
    decode,
    get_timeout_seconds,
    unzip,
)


def zipped(name: str, content: bytes) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(name, content)
    return buffer.getvalue()


class Server:
    """Answers in turn per URL (the last one repeats) and records the requests."""

    def __init__(self, answers: dict):
        self.answers = answers
        self.requests = []

    def __call__(self, request: httpx.Request):
        self.requests.append(request)
        url = str(request.url)
        answers = self.answers.get(url, [httpx.Response(404)])
        seen = sum(1 for r in self.requests if str(r.url) == url)
        answer = answers[min(seen, len(answers)) - 1]
        if isinstance(answer, Exception):
            raise answer
        return answer


def client_for(server, retries=3):
    sleeps = []
    client = MarketDataHttpClient(
        transport=httpx.MockTransport(server),
        timeout=5,
        retries=retries,
        backoff_seconds=1,
        sleep=sleeps.append,
    )
    return client, sleeps


URL = "https://source.test/file.csv"


# -----------------------------
# Downloads
# -----------------------------
def test_file_is_downloaded_with_browser_headers():
    server = Server({URL: [httpx.Response(200, content=b"a,b\n1,2\n")]})
    client, sleeps = client_for(server)

    assert client.get_text(URL) == "a,b\n1,2\n"
    assert server.requests[0].headers["user-agent"] == HTTP_HEADERS["User-Agent"]
    assert sleeps == []


@pytest.mark.parametrize("status", [404, 410])
def test_missing_file_is_none_without_retry(status):
    server = Server({URL: [httpx.Response(status)]})
    client, sleeps = client_for(server)

    assert client.get_text(URL) is None
    assert client.get_json(URL) is None
    assert len(server.requests) == 2
    assert sleeps == []


@pytest.mark.parametrize("status", [429, 500, 502, 503, 504])
def test_server_errors_are_retried(status):
    server = Server({URL: [httpx.Response(status), httpx.Response(status), httpx.Response(200, content=b"ok")]})
    client, sleeps = client_for(server)

    assert client.get_text(URL) == "ok"
    assert len(server.requests) == 3
    # backoff grows with the attempts
    assert sleeps == [1, 2]


def test_network_errors_are_retried():
    server = Server({URL: [httpx.ConnectError("refused"), httpx.Response(200, content=b"ok")]})
    client, _ = client_for(server)
    assert client.get_text(URL) == "ok"


def test_failure_after_the_retries():
    server = Server({URL: [httpx.Response(503)]})
    client, sleeps = client_for(server, retries=3)

    with pytest.raises(MarketDataDownloadError) as error:
        client.get_text(URL)

    assert error.value.url == URL
    assert error.value.reason == "HTTP 503"
    assert len(server.requests) == 3
    assert len(sleeps) == 2


def test_refused_request_is_not_retried():
    """403 (e.g. blocked) does not get better by asking again."""
    server = Server({URL: [httpx.Response(403)]})
    client, sleeps = client_for(server)

    with pytest.raises(MarketDataDownloadError, match="HTTP 403"):
        client.get_bytes(URL)
    assert len(server.requests) == 1


def test_zip_is_opened():
    content = zipped("BhavCopy_NSE_CM.csv", b"TckrSymb,ClsPric\nTCS,3450\n")
    server = Server({URL: [httpx.Response(200, content=content)]})
    client, _ = client_for(server)
    assert client.get_text(URL) == "TckrSymb,ClsPric\nTCS,3450\n"


def test_bad_zip_is_a_download_error():
    server = Server({URL: [httpx.Response(200, content=b"PK\x03\x04 broken")]})
    client, _ = client_for(server)
    with pytest.raises(MarketDataDownloadError, match="bad zip file"):
        client.get_text(URL)


def test_json():
    server = Server({URL: [httpx.Response(200, content=json.dumps({"status": "SUCCESS"}).encode())]})
    client, _ = client_for(server)
    assert client.get_json(URL) == {"status": "SUCCESS"}


def test_not_json():
    server = Server({URL: [httpx.Response(200, content=b"<html>")]})
    client, _ = client_for(server)
    with pytest.raises(MarketDataDownloadError, match="not JSON"):
        client.get_json(URL)


def test_client_closes():
    with MarketDataHttpClient(transport=httpx.MockTransport(Server({}))) as client:
        pass
    assert client.client.is_closed


# -----------------------------
# Helpers
# -----------------------------
def test_decode():
    assert decode("\ufeffTCS".encode("utf-8")) == "TCS"
    assert decode("Caf\xe9".encode("latin-1")) == "Caf\xe9"


def test_unzip_picks_the_data_file():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("readme.pdf", b"pdf")
        archive.writestr("folder/", b"")
        archive.writestr("EQ_ISINCODE_010724.CSV", b"data")
    assert unzip(buffer.getvalue()) == b"data"
    # not a zip: as it is
    assert unzip(b"plain") == b"plain"


def test_unzip_without_data_file_takes_the_first():
    assert unzip(zipped("notes.md", b"text")) == b"text"


def test_empty_zip():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w"):
        pass
    with pytest.raises(ValueError, match="empty zip"):
        unzip(buffer.getvalue())


@pytest.mark.parametrize("value, seconds", [(None, 60), ("15", 15), ("abc", 60), ("0", 1)])
def test_timeout_setting(monkeypatch, value, seconds):
    if value is None:
        monkeypatch.delenv("MARKET_DATA_HTTP_TIMEOUT_SECONDS", raising=False)
    else:
        monkeypatch.setenv("MARKET_DATA_HTTP_TIMEOUT_SECONDS", value)
    assert get_timeout_seconds() == seconds


@pytest.mark.parametrize("value, seconds", [(None, 0.5), ("2", 2), ("x", 0.5), ("-1", 0)])
def test_request_delay_setting(monkeypatch, value, seconds):
    if value is None:
        monkeypatch.delenv("MARKET_DATA_REQUEST_DELAY_SECONDS", raising=False)
    else:
        monkeypatch.setenv("MARKET_DATA_REQUEST_DELAY_SECONDS", value)
    assert get_request_delay_seconds() == seconds


# -----------------------------
# Sources
# -----------------------------
def test_bhavcopy_urls_udiff_first_from_july_2024():
    assert bhavcopy_urls("NSE", date(2025, 6, 13)) == [
        "https://nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_20250613_F_0000.csv.zip",
        "https://archives.nseindia.com/content/historical/EQUITIES/2025/JUN/cm13JUN2025bhav.csv.zip",
    ]
    assert bhavcopy_urls("BSE", date(2024, 7, 8))[0].endswith("BhavCopy_BSE_CM_0_0_0_20240708_F_0000.CSV")


def test_bhavcopy_urls_legacy_first_before_july_2024():
    assert bhavcopy_urls("NSE", date(2024, 7, 5))[0] == (
        "https://archives.nseindia.com/content/historical/EQUITIES/2024/JUL/cm05JUL2024bhav.csv.zip"
    )
    assert bhavcopy_urls("BSE", date(2024, 7, 5)) == [
        "https://www.bseindia.com/download/BhavCopy/Equity/EQ_ISINCODE_050724.zip",
        "https://www.bseindia.com/download/BhavCopy/Equity/BhavCopy_BSE_CM_0_0_0_20240705_F_0000.CSV",
    ]


def test_no_bhavcopy_for_nav():
    with pytest.raises(ValueError, match="No bhavcopy for market NAV"):
        bhavcopy_urls("NAV", date(2025, 6, 13))


def feeds_for(server):
    client, _ = client_for(server)
    pauses = []
    return MarketDataFeeds(http=client, request_delay=0.25, sleep=pauses.append), pauses


def test_bhavcopy_falls_back_to_the_other_format():
    udiff, legacy = bhavcopy_urls("NSE", date(2025, 6, 13))
    server = Server({legacy: [httpx.Response(200, content=zipped("cm.csv", b"legacy"))]})
    feeds, _ = feeds_for(server)

    assert feeds.bhavcopy("NSE", date(2025, 6, 13)) == "legacy"
    assert [str(r.url) for r in server.requests] == [udiff, legacy]


def test_no_bhavcopy_on_a_holiday():
    feeds, _ = feeds_for(Server({}))
    assert feeds.bhavcopy("BSE", date(2025, 8, 15)) is None


def test_amfi_and_mfapi():
    server = Server({
        AMFI_NAV_URL: [httpx.Response(200, content=b"Scheme Code;...")],
        "https://api.mfapi.in/mf/122639": [httpx.Response(200, content=b'{"meta": {}}')],
    })
    feeds, _ = feeds_for(server)
    assert feeds.amfi_nav_all() == "Scheme Code;..."
    assert feeds.mfapi_scheme("122639") == {"meta": {}}
    assert feeds.mfapi_scheme("1") is None


def test_list_urls_and_download():
    server = Server({"https://x.test/list.csv": [httpx.Response(200, content=b"SYMBOL")]})
    feeds, _ = feeds_for(server)
    assert len(feeds.equity_list_urls()) == 3
    assert all(url.startswith("https://") for url in feeds.equity_list_urls() + feeds.sector_list_urls())
    assert feeds.download("https://x.test/list.csv") == "SYMBOL"


def test_pause_between_downloads():
    feeds, pauses = feeds_for(Server({}))
    feeds.pause()
    assert pauses == [0.25]

    client, _ = client_for(Server({}))
    no_delay = MarketDataFeeds(http=client, request_delay=0, sleep=pauses.append)
    no_delay.pause()
    assert pauses == [0.25]


def test_feeds_close_their_client():
    feeds, _ = feeds_for(Server({}))
    with feeds:
        pass
    assert feeds.http.client.is_closed
