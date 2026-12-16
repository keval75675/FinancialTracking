"""
Market data scheduler / command line (app/jobs/market_data_job.py):
settings, the daily jobs that are due, running them with their own
sessions, the background loop and the CLI commands.
"""
import asyncio
from datetime import date, datetime, time, timedelta

import pytest
from sqlalchemy.orm import sessionmaker

from app.jobs import market_data_job
from app.models.market_data import MarketDataSyncRun
from app.services.market_data_run_service import JobAlreadyRunning, utc_now
from app.utils.market_calendar import IST
from tests.market_data_fakes import FakeFeeds, fixture_text


@pytest.fixture()
def sessions(engine, seed, monkeypatch):
    factory = sessionmaker(bind=engine)
    monkeypatch.setattr(market_data_job, "SessionLocal", factory)
    return factory


def ist(day, hour, minute=0):
    return datetime(2025, 6, day, hour, minute, tzinfo=IST)


# -----------------------------
# Settings
# -----------------------------
@pytest.mark.parametrize(
    "value, enabled",
    [(None, True), ("true", True), ("1", True), ("false", False), ("0", False), ("OFF", False), ("no", False)],
)
def test_scheduler_enabled_setting(monkeypatch, value, enabled):
    if value is None:
        monkeypatch.delenv("MARKET_DATA_SCHEDULER_ENABLED", raising=False)
    else:
        monkeypatch.setenv("MARKET_DATA_SCHEDULER_ENABLED", value)
    assert market_data_job.is_scheduler_enabled() is enabled


@pytest.mark.parametrize("value, seconds", [(None, 1800), ("15", 900), ("0.5", 60), ("abc", 1800)])
def test_scheduler_interval_setting(monkeypatch, value, seconds):
    if value is None:
        monkeypatch.delenv("MARKET_DATA_SCHEDULER_INTERVAL_MINUTES", raising=False)
    else:
        monkeypatch.setenv("MARKET_DATA_SCHEDULER_INTERVAL_MINUTES", value)
    assert market_data_job.get_interval_seconds() == seconds


def test_job_times(monkeypatch):
    for env in ("MARKET_DATA_STOCK_MASTER_AT", "MARKET_DATA_STOCK_DAILY_AT", "MARKET_DATA_MF_DAILY_AT"):
        monkeypatch.delenv(env, raising=False)
    assert market_data_job.job_time("STOCK_MASTER") == time(8, 0)
    assert market_data_job.job_time("STOCK_DAILY") == time(19, 0)
    assert market_data_job.job_time("MF_DAILY") == time(23, 0)

    monkeypatch.setenv("MARKET_DATA_MF_DAILY_AT", "21:45")
    monkeypatch.setenv("MARKET_DATA_STOCK_DAILY_AT", "late")
    assert market_data_job.job_time("MF_DAILY") == time(21, 45)
    assert market_data_job.job_time("STOCK_DAILY") == time(19, 0)


# -----------------------------
# Due jobs
# -----------------------------
def test_nothing_run_yet_everything_is_due():
    assert market_data_job.due_jobs({}, ist(13, 9)) == ["STOCK_MASTER", "STOCK_DAILY", "MF_DAILY"]


def test_due_after_their_time_of_day():
    last = {
        "STOCK_MASTER": ist(13, 8, 5),
        "STOCK_DAILY": ist(12, 19, 30),
        "MF_DAILY": ist(12, 23, 10),
    }
    # morning of the 13th: everything ran since its last due time
    assert market_data_job.due_jobs(last, ist(13, 10)) == []
    # evening: the stock prices of the day are due
    assert market_data_job.due_jobs(last, ist(13, 19, 15)) == ["STOCK_DAILY"]
    # late evening: NAVs too
    assert market_data_job.due_jobs(last, ist(13, 23, 30)) == ["STOCK_DAILY", "MF_DAILY"]


def test_machine_off_last_evening_catches_up_in_the_morning():
    last = {"STOCK_MASTER": ist(12, 8, 5), "STOCK_DAILY": ist(11, 19, 30), "MF_DAILY": ist(11, 23, 10)}
    assert market_data_job.due_jobs(last, ist(13, 7)) == ["STOCK_DAILY", "MF_DAILY"]


# -----------------------------
# Running the due jobs
# -----------------------------
def test_run_due_jobs(sessions, monkeypatch):
    calls = []

    def run_job(session_factory, job_type, trigger_type, user_id=None, feeds=None, **params):
        calls.append((job_type, trigger_type, session_factory is sessions))
        if job_type == "STOCK_DAILY":
            raise JobAlreadyRunning(job_type)
        return "SUCCESS"

    monkeypatch.setattr(market_data_job.MarketDataService, "run_job", run_job)

    statuses = market_data_job.run_due_jobs(now=ist(13, 23, 30))

    assert calls == [
        ("STOCK_MASTER", "SCHEDULER", True),
        ("STOCK_DAILY", "SCHEDULER", True),
        ("MF_DAILY", "SCHEDULER", True),
    ]
    # the one already running is skipped
    assert statuses == {"STOCK_MASTER": "SUCCESS", "MF_DAILY": "SUCCESS"}


def test_run_due_jobs_for_real(sessions):
    """Stock lists / prices unavailable (empty fakes), NAVs of the sample file."""
    feeds = FakeFeeds(nav_all=fixture_text("navall.txt"))

    statuses = market_data_job.run_due_jobs(now=ist(13, 23, 30), feeds=feeds)

    assert statuses == {"STOCK_MASTER": "FAILED", "STOCK_DAILY": "PARTIAL", "MF_DAILY": "SUCCESS"}
    # again: only the jobs that did not succeed
    feeds.calls.clear()
    statuses = market_data_job.run_due_jobs(now=ist(13, 23, 45), feeds=feeds)
    assert list(statuses) == ["STOCK_MASTER", "STOCK_DAILY"]


def test_run_due_jobs_fails_stopped_runs_first(sessions, monkeypatch):
    with sessions() as db:
        long_ago = utc_now() - timedelta(hours=5)
        db.add(MarketDataSyncRun(job_type="MF_DAILY", trigger_type="SCHEDULER", status="RUNNING", started_at=long_ago, updated_at=long_ago))
        db.commit()
    monkeypatch.setattr(market_data_job.MarketDataService, "run_job", lambda *args, **kwargs: "SUCCESS")

    assert "MF_DAILY" in market_data_job.run_due_jobs(now=ist(13, 23, 30))
    with sessions() as db:
        assert db.query(MarketDataSyncRun).one().status == "FAILED"


# -----------------------------
# Background loop
# -----------------------------
def test_scheduler_keeps_running_after_errors(monkeypatch):
    calls = []

    def fake_run():
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("database down")

    monkeypatch.setattr(market_data_job, "run_due_jobs", fake_run)

    async def scenario():
        task = asyncio.create_task(market_data_job.market_data_scheduler(0))
        while len(calls) < 3:
            await asyncio.sleep(0.01)
        await market_data_job.stop_market_data_scheduler(task)
        return task

    task = asyncio.run(scenario())
    assert len(calls) >= 3
    assert task.cancelled()


def test_scheduler_is_started(monkeypatch):
    monkeypatch.setenv("MARKET_DATA_SCHEDULER_ENABLED", "true")
    monkeypatch.setattr(market_data_job, "run_due_jobs", lambda: None)

    async def scenario():
        task = market_data_job.start_market_data_scheduler()
        await asyncio.sleep(0)
        await market_data_job.stop_market_data_scheduler(task)
        return task

    assert asyncio.run(scenario()).cancelled()


def test_disabled_scheduler_is_not_started(monkeypatch):
    monkeypatch.setenv("MARKET_DATA_SCHEDULER_ENABLED", "false")

    async def scenario():
        task = market_data_job.start_market_data_scheduler()
        await market_data_job.stop_market_data_scheduler(task)
        return task

    assert asyncio.run(scenario()) is None


# -----------------------------
# Command line
# -----------------------------
@pytest.fixture()
def recorded(monkeypatch):
    calls = []

    def run_job(session_factory, job_type, trigger_type, user_id=None, feeds=None, **params):
        calls.append((job_type, trigger_type, params))
        return "SUCCESS"

    monkeypatch.setattr(market_data_job.MarketDataService, "run_job", run_job)
    return calls


def test_cli_single_jobs(sessions, recorded):
    assert market_data_job.main(["mf-daily"]) == {"MF_DAILY": "SUCCESS"}
    market_data_job.main(["stock-master"])
    market_data_job.main(["stock-daily", "--date", "2025-06-13"])
    market_data_job.main(["stock-daily"])
    assert recorded == [
        ("MF_DAILY", "CLI", {}),
        ("STOCK_MASTER", "CLI", {}),
        ("STOCK_DAILY", "CLI", {"day": date(2025, 6, 13)}),
        ("STOCK_DAILY", "CLI", {}),
    ]


def test_cli_all_daily_jobs_stocks_first(sessions, recorded):
    assert list(market_data_job.main(["all"])) == ["STOCK_MASTER", "STOCK_DAILY", "MF_DAILY"]


def test_cli_history_loads(sessions, recorded):
    market_data_job.main(["backfill-mf"])
    market_data_job.main(["backfill-stocks", "--years", "3", "--limit", "50"])
    assert recorded == [
        ("MF_BACKFILL", "CLI", {"years": 5, "limit": None}),
        ("STOCK_BACKFILL", "CLI", {"years": 3, "limit": 50}),
    ]


def test_cli_due(sessions, monkeypatch):
    monkeypatch.setattr(market_data_job, "run_due_jobs", lambda feeds=None: {"MF_DAILY": "SUCCESS"})
    assert market_data_job.main(["due"]) == {"MF_DAILY": "SUCCESS"}


def test_cli_job_already_running(sessions, monkeypatch):
    def run_job(*args, **kwargs):
        raise JobAlreadyRunning("MF_DAILY")

    monkeypatch.setattr(market_data_job.MarketDataService, "run_job", run_job)
    assert market_data_job.main(["mf-daily"]) == {"MF_DAILY": "SKIPPED (MF_DAILY is already running.)"}


@pytest.mark.parametrize(
    "argv",
    [[], ["gold-daily"], ["backfill-mf", "--years", "0"], ["backfill-mf", "--years", "11"], ["backfill-mf", "--limit", "0"], ["stock-daily", "--date", "13-06-2025"]],
)
def test_cli_refuses_bad_arguments(argv):
    with pytest.raises(SystemExit):
        market_data_job.parse_args(argv)


def test_cli_runs_for_real(sessions):
    feeds = FakeFeeds(nav_all=fixture_text("navall.txt"))
    assert market_data_job.main(["mf-daily"], feeds=feeds) == {"MF_DAILY": "SUCCESS"}
    with sessions() as db:
        run = db.query(MarketDataSyncRun).one()
        assert (run.trigger_type, run.masters_created) == ("CLI", 7)


def test_nothing_due_nothing_run(sessions, monkeypatch):
    with sessions() as db:
        for job_type in ("STOCK_MASTER", "STOCK_DAILY", "MF_DAILY"):
            db.add(MarketDataSyncRun(
                job_type=job_type, trigger_type="SCHEDULER", status="SUCCESS",
                started_at=ist(13, 23, 50), updated_at=ist(13, 23, 50), completed_at=ist(13, 23, 55),
            ))
        db.commit()

    def run_job(*args, **kwargs):
        raise AssertionError("nothing is due")

    monkeypatch.setattr(market_data_job.MarketDataService, "run_job", run_job)
    assert market_data_job.run_due_jobs(now=ist(14, 7)) == {}
