"""
Downloads of the market data files (httpx). Retries network errors and
server errors; a missing file (404 / 410 - e.g. no bhavcopy on a holiday,
or not published yet) is not an error: None is returned.

Zip files are opened - the first CSV / TXT inside is returned.
"""
import io
import json
import logging
import os
import time
import zipfile

import httpx

from app.constants.market_data import (
    DEFAULT_HTTP_TIMEOUT_SECONDS,
    HTTP_HEADERS,
    HTTP_RETRIES,
    HTTP_TIMEOUT_ENV,
)

logger = logging.getLogger(__name__)

# Status codes of a file that does not exist (yet)
NOT_FOUND = {404, 410}

# Worth trying again
RETRY_STATUS = {408, 425, 429, 500, 502, 503, 504}

# Start of a zip file (an empty zip only has its end record)
ZIP_MAGICS = (b"PK\x03\x04", b"PK\x05\x06")


class MarketDataDownloadError(Exception):
    """A file could not be downloaded (after the retries)."""

    def __init__(self, url: str, reason: str):
        super().__init__(f"{url}: {reason}")
        self.url = url
        self.reason = reason


def get_timeout_seconds() -> float:
    try:
        seconds = float(os.getenv(HTTP_TIMEOUT_ENV, DEFAULT_HTTP_TIMEOUT_SECONDS))
    except ValueError:
        seconds = DEFAULT_HTTP_TIMEOUT_SECONDS
    return max(seconds, 1)


def decode(content: bytes) -> str:
    """UTF-8 (with or without BOM), else Latin-1 (never fails)."""
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError:
        return content.decode("latin-1")


def unzip(content: bytes) -> bytes:
    """Content of the first data file of a zip (the content itself if not a zip)."""
    if not content.startswith(ZIP_MAGICS):
        return content
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        names = [name for name in archive.namelist() if not name.endswith("/")]
        data_files = [name for name in names if name.lower().endswith((".csv", ".txt"))]
        chosen = (data_files or names or [None])[0]
        if chosen is None:
            raise ValueError("empty zip file")
        return archive.read(chosen)


class MarketDataHttpClient:
    def __init__(
        self,
        transport: httpx.BaseTransport | None = None,
        timeout: float | None = None,
        retries: int = HTTP_RETRIES,
        backoff_seconds: float = 2.0,
        sleep=time.sleep,
    ):
        self.retries = max(retries, 1)
        self.backoff_seconds = backoff_seconds
        self.sleep = sleep
        self.client = httpx.Client(
            headers=HTTP_HEADERS,
            timeout=timeout if timeout is not None else get_timeout_seconds(),
            follow_redirects=True,
            transport=transport,
        )

    def close(self):
        self.client.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def get_bytes(self, url: str) -> bytes | None:
        """Body of the file, None when it does not exist."""
        reason = "no answer"
        for attempt in range(1, self.retries + 1):
            try:
                response = self.client.get(url)
            except httpx.HTTPError as error:
                reason = f"{type(error).__name__}: {error}"
            else:
                if response.status_code in NOT_FOUND:
                    return None
                if response.is_success:
                    return response.content
                reason = f"HTTP {response.status_code}"
                if response.status_code not in RETRY_STATUS:
                    break
            if attempt < self.retries:
                logger.info("Download of %s failed (%s) - retry %s", url, reason, attempt)
                self.sleep(self.backoff_seconds * attempt)
        raise MarketDataDownloadError(url, reason)

    def get_text(self, url: str) -> str | None:
        """Text of the file (opened when zipped), None when it does not exist."""
        content = self.get_bytes(url)
        if content is None:
            return None
        try:
            return decode(unzip(content))
        except (zipfile.BadZipFile, ValueError) as error:
            raise MarketDataDownloadError(url, f"bad zip file: {error}")

    def get_json(self, url: str):
        content = self.get_bytes(url)
        if content is None:
            return None
        try:
            return json.loads(decode(content))
        except ValueError as error:
            raise MarketDataDownloadError(url, f"not JSON: {error}")
