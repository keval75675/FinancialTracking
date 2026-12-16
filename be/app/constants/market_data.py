"""
Market data - prices of the mutual funds and stocks, kept on the
investment master (latest price) and in investment_price_history.

Database script: database/market_data.sql. Its CHECK constraints list
the same values as the classes below (tests/test_market_data_db_script.py
checks they match).

Only MF and STOCK masters are priced from the market data; every other
type (gold, NPS, saving schemes ...) keeps its price / value on the
holding.
"""
from datetime import date



class DataSource:
    """investment_master.data_source - where the details of a master come from."""

    # Entered on the screens
    MANUAL = "MANUAL"

    # Created by the CAS statement import
    CAS = "CAS"

    # Mutual fund list of AMFI (NAVAll.txt)
    AMFI = "AMFI"

    # Equity lists of the exchanges
    NSE = "NSE"

    BSE = "BSE"

    ALL = [MANUAL, CAS, AMFI, NSE, BSE]

    # Kept up to date by the market data jobs
    FEEDS = [AMFI, NSE, BSE]


class PriceMarket:
    """
    investment_price_history.market - one price per investment, market and
    day. A stock listed on both exchanges has a price on each; the
    exchange of its master (investment_master.exchange) is the one used.
    """

    NSE = "NSE"

    BSE = "BSE"

    # Mutual fund NAV (AMFI, MFapi.in, CAS statement ...)
    NAV = "NAV"

    ALL = [NSE, BSE, NAV]

    # Markets a stock can be priced from (investment_master.exchange)
    EXCHANGES = [NSE, BSE]


class PriceSource:
    """Where a price comes from (investment_price_history.source / investment_master.price_source)."""

    # NAVAll.txt - latest NAV of every scheme
    AMFI = "AMFI"

    # api.mfapi.in - NAV history of a scheme
    MFAPI = "MFAPI"

    # Exchange bhavcopy (day end prices)
    NSE = "NSE"

    BSE = "BSE"

    # Yahoo Finance - fallback for missing stock history
    YFINANCE = "YFINANCE"

    # NAV / price of a CAS statement
    CAS = "CAS"

    # Entered by hand (investments that are not in any list)
    MANUAL = "MANUAL"

    # Copied from the holdings when the price moved to the master
    MIGRATION = "MIGRATION"

    ALL = [AMFI, MFAPI, NSE, BSE, YFINANCE, CAS, MANUAL, MIGRATION]


class PlanType:
    """Mutual fund plan (investment_master.plan_type)."""

    DIRECT = "DIRECT"

    REGULAR = "REGULAR"

    ALL = [DIRECT, REGULAR]


class OptionType:
    """Mutual fund option (investment_master.option_type)."""

    GROWTH = "GROWTH"

    # Income Distribution cum Capital Withdrawal (dividend)
    IDCW = "IDCW"

    ALL = [GROWTH, IDCW]


class SyncJobType:
    """market_data_sync_runs.job_type"""

    # AMFI NAVAll.txt: mutual fund list + latest NAV
    MF_DAILY = "MF_DAILY"

    # NAV history of the mutual funds (one-time load)
    MF_BACKFILL = "MF_BACKFILL"

    # Equity lists of NSE / BSE
    STOCK_MASTER = "STOCK_MASTER"

    # Day end prices (bhavcopy) of NSE / BSE
    STOCK_DAILY = "STOCK_DAILY"

    # Price history of the stocks (one-time load)
    STOCK_BACKFILL = "STOCK_BACKFILL"

    ALL = [MF_DAILY, MF_BACKFILL, STOCK_MASTER, STOCK_DAILY, STOCK_BACKFILL]

    # Resumable loads - their items are tracked in market_data_backfill_items
    BACKFILLS = [MF_BACKFILL, STOCK_BACKFILL]


class SyncTrigger:
    """market_data_sync_runs.trigger_type - what started the run."""

    # Background scheduler of the API
    SCHEDULER = "SCHEDULER"

    # Refresh button of the investment master page
    MANUAL = "MANUAL"

    # python -m app.jobs.market_data_job
    CLI = "CLI"

    ALL = [SCHEDULER, MANUAL, CLI]


class SyncStatus:
    """market_data_sync_runs.status"""

    RUNNING = "RUNNING"

    SUCCESS = "SUCCESS"

    # Finished with some items failed (see warnings)
    PARTIAL = "PARTIAL"

    FAILED = "FAILED"

    ALL = [RUNNING, SUCCESS, PARTIAL, FAILED]

    FINISHED = [SUCCESS, PARTIAL, FAILED]


class BackfillStatus:
    """market_data_backfill_items.status"""

    PENDING = "PENDING"

    DONE = "DONE"

    FAILED = "FAILED"

    # Nothing to load (e.g. no bhavcopy for a holiday)
    SKIPPED = "SKIPPED"

    ALL = [PENDING, DONE, FAILED, SKIPPED]

    # done_at is set
    FINISHED = [DONE, SKIPPED]


# AMFI scheme code - 5 / 6 digits (same rule as database/market_data.sql)
AMFI_CODE_PATTERN = r"^[0-9]{5,6}$"


class PriceRank:
    """
    Trust of a price source - lower wins. A stored price of a day is only
    replaced by a price from a source as trusted or more
    (app/services/price_history_service.py).
    """

    RANK = {
        PriceSource.AMFI: 1,
        PriceSource.NSE: 1,
        PriceSource.BSE: 1,
        PriceSource.MFAPI: 2,
        PriceSource.YFINANCE: 2,
        PriceSource.CAS: 3,
        PriceSource.MANUAL: 4,
        PriceSource.MIGRATION: 5,
    }


class AssetClass:
    """What a history load / refresh is for (POST /market-data/backfill)."""

    MF = "MF"

    STOCK = "STOCK"

    ALL = [MF, STOCK]


# Refresh button / CLI: every daily job, stocks first - an ETF traded on an
# exchange becomes a STOCK before the mutual fund list is read
SYNC_ALL = "ALL"
DAILY_JOBS = [
    SyncJobType.STOCK_MASTER,
    SyncJobType.STOCK_DAILY,
    SyncJobType.MF_DAILY,
]


# -----------------------------
# Sources (day end files - no API key)
# -----------------------------
# Mutual funds: every scheme with its latest NAV
AMFI_NAV_URL = "https://www.amfiindia.com/spages/NAVAll.txt"

# NAV history of one scheme (since launch)
MFAPI_SCHEME_URL = "https://api.mfapi.in/mf/{code}"

# NSE equity lists: main board + SME (EMERGE) + ETFs
NSE_EQUITY_LIST_URLS = [
    "https://archives.nseindia.com/content/equities/EQUITY_L.csv",
    "https://archives.nseindia.com/emerge/corporates/content/SME_EQUITY_L.csv",
    "https://archives.nseindia.com/content/equities/eq_etfseclist.csv",
]

# Index constituent lists with the industry of each stock (sector)
NSE_SECTOR_LIST_URLS = [
    "https://archives.nseindia.com/content/indices/ind_nifty500list.csv",
]

# Bhavcopy (day end prices). UDiFF format from UDIFF_FROM on, the older
# format before it. {date:...} is the trading day.
UDIFF_FROM = date(2024, 7, 8)
NSE_BHAVCOPY_URL = (
    "https://nsearchives.nseindia.com/content/cm/"
    "BhavCopy_NSE_CM_0_0_0_{date:%Y%m%d}_F_0000.csv.zip"
)
NSE_LEGACY_BHAVCOPY_URL = (
    "https://archives.nseindia.com/content/historical/EQUITIES/"
    "{date:%Y}/{month}/cm{date:%d}{month}{date:%Y}bhav.csv.zip"
)
BSE_BHAVCOPY_URL = (
    "https://www.bseindia.com/download/BhavCopy/Equity/"
    "BhavCopy_BSE_CM_0_0_0_{date:%Y%m%d}_F_0000.CSV"
)
BSE_LEGACY_BHAVCOPY_URL = (
    "https://www.bseindia.com/download/BhavCopy/Equity/"
    "EQ_ISINCODE_{date:%d%m%y}.zip"
)

# NSE / BSE refuse requests without a browser user agent
HTTP_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept": "*/*",
    "Accept-Language": "en-US,en;q=0.9",
}

# NSE series that are shares / units (not bonds, G-secs, T-bills ...):
#   EQ / BE / BZ / BL  main board (rolling / trade for trade / block)
#   SM / ST / SZ       SME (EMERGE)
#   RR / IV            REITs / InvITs
# ETFs trade in EQ.
NSE_STOCK_SERIES = ["EQ", "BE", "BZ", "BL", "SM", "ST", "SZ", "RR", "IV"]

# BSE groups that are not shares (F: debt, G: government securities)
BSE_EXCLUDED_GROUPS = ["F", "G"]

# ISIN prefix of the units of a mutual fund (ETFs traded on an exchange)
FUND_ISIN_PREFIX = "INF"


# -----------------------------
# Rules of the jobs
# -----------------------------
# A fund missing from NAVAll.txt for this many days is set inactive
MF_MISSING_DAYS = 7

# A stock not in any list / bhavcopy for this many days is set inactive
STOCK_MISSING_DAYS = 30

# Funds are only set inactive when NAVAll.txt had at least this many
# schemes - a broken / cut file never deactivates the whole list
MIN_SCHEMES_FOR_DEACTIVATION = 1000

# STOCK_DAILY catches up at most this many days (older: history load)
STOCK_CATCH_UP_DAYS = 10

# History loads
DEFAULT_HISTORY_YEARS = 5
MAX_HISTORY_YEARS = 10
BACKFILL_MAX_ATTEMPTS = 3

# A RUNNING run not touched for this long is taken as stopped (API
# restarted in the middle) and marked FAILED
RUN_STALE_MINUTES = 60

# Prices written per statement
PRICE_BATCH_SIZE = 2000


# -----------------------------
# API
# -----------------------------
DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100

# Search as you type (holding form)
DEFAULT_LOOKUP_LIMIT = 20
MAX_LOOKUP_LIMIT = 50
MIN_LOOKUP_LENGTH = 2

# Price chart: last year by default
DEFAULT_PRICE_RANGE_DAYS = 365


class PriceInterval:
    """Points of the price chart - the last price of each period."""

    DAY = "DAY"

    # Monday - Sunday
    WEEK = "WEEK"

    MONTH = "MONTH"

    ALL = [DAY, WEEK, MONTH]


# -----------------------------
# Scheduler (app/jobs/market_data_job.py)
# -----------------------------
MARKET_TIMEZONE = "Asia/Kolkata"

SCHEDULER_ENABLED_ENV = "MARKET_DATA_SCHEDULER_ENABLED"
SCHEDULER_INTERVAL_ENV = "MARKET_DATA_SCHEDULER_INTERVAL_MINUTES"
DEFAULT_SCHEDULER_INTERVAL_MINUTES = 30

# Time of day (IST, HH:MM) from which each daily job is due - a job is
# run when it has not succeeded since its last due time (so a machine
# switched off at that time catches up when it starts)
JOB_TIME_ENV = {
    SyncJobType.STOCK_MASTER: "MARKET_DATA_STOCK_MASTER_AT",
    SyncJobType.STOCK_DAILY: "MARKET_DATA_STOCK_DAILY_AT",
    SyncJobType.MF_DAILY: "MARKET_DATA_MF_DAILY_AT",
}
DEFAULT_JOB_TIMES = {
    # lists are published before the market opens
    SyncJobType.STOCK_MASTER: "08:00",
    # bhavcopies: evening after the close
    SyncJobType.STOCK_DAILY: "19:00",
    # NAVs of the day: late evening
    SyncJobType.MF_DAILY: "23:00",
}

# Pause between two downloads of a history load (be polite to the sites)
REQUEST_DELAY_ENV = "MARKET_DATA_REQUEST_DELAY_SECONDS"
DEFAULT_REQUEST_DELAY_SECONDS = 0.5

HTTP_TIMEOUT_ENV = "MARKET_DATA_HTTP_TIMEOUT_SECONDS"
DEFAULT_HTTP_TIMEOUT_SECONDS = 60

HTTP_RETRIES = 3


class SyncWarning:
    """market_data_sync_runs.warnings[].type"""

    # A file could not be downloaded (after the retries)
    DOWNLOAD_FAILED = "DOWNLOAD_FAILED"

    # No file for the day (holiday / not published yet)
    FILE_MISSING = "FILE_MISSING"

    # The file could not be read
    FILE_UNREADABLE = "FILE_UNREADABLE"

    # A duplicate master was not merged: a user holds both in one account
    MERGE_CONFLICT = "MERGE_CONFLICT"

    # One item of a history load failed (retried by the next load)
    ITEM_FAILED = "ITEM_FAILED"

    # Funds not set inactive - the list looked incomplete
    DEACTIVATION_SKIPPED = "DEACTIVATION_SKIPPED"


# Warnings kept per run (the counts are always complete)
MAX_RUN_WARNINGS = 200
