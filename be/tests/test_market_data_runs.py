"""
Runs of the market data jobs: the run log / lock
(app/services/market_data_run_service.py) and starting / running the
jobs (app/services/market_data_service.py) with their own sessions, as
the refresh button, the scheduler and the CLI do.
"""
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy.orm import sessionmaker

from app.constants.market_data import MAX_RUN_WARNINGS
from app.models.investment_master import InvestmentMaster
from app.models.market_data import MarketDataBackfillItem, MarketDataSyncRun
from app.services import market_data_service
from app.services.market_data_run_service import (
    JobAlreadyRunning,
    JobResult,
    MarketDataRunService,
    as_utc,
    utc_now,
)
from app.services.market_data_service import MarketDataService
from tests.market_data_fakes import FakeFeeds, fixture_text

D = Decimal


@pytest.fixture()
def sessions(engine, seed):
    return sessionmaker(bind=engine)


def add_run(db_session, job_type="MF_DAILY", status="RUNNING", started=None, **values):
    started = started or utc_now()
    run = MarketDataSyncRun(
        id=uuid.uuid4(),
        job_type=job_type,
        trigger_type=values.pop("trigger_type", "SCHEDULER"),
        status=status,
        started_at=started,
        updated_at=values.pop("updated_at", started),
        completed_at=values.pop("completed_at", None if status == "RUNNING" else started + timedelta(seconds=5)),
        **values,
    )
    db_session.add(run)
    db_session.commit()
    return run


# -----------------------------
# Result of a job
# -----------------------------
def test_warnings_are_capped_and_failures_counted():
    result = JobResult()
    for index in range(MAX_RUN_WARNINGS + 5):
        result.warn("FILE_MISSING", f"missing {index}", failed=index % 2 == 0, day="2025-06-13")
    assert len(result.warnings) == MAX_RUN_WARNINGS
    assert result.failed == (MAX_RUN_WARNINGS + 6) // 2
    assert result.warnings[0] == {"type": "FILE_MISSING", "message": "missing 0", "day": "2025-06-13"}


def test_as_utc():
    assert as_utc(None) is None
    assert as_utc(datetime(2025, 1, 1)) == datetime(2025, 1, 1, tzinfo=timezone.utc)


# -----------------------------
# Start / lock / finish
# -----------------------------
def test_start_a_run(db_session, seed):
    run = MarketDataRunService.start(db_session, "MF_DAILY", "MANUAL", user_id=1, data_date=date(2025, 6, 13))
    assert (run.status, run.trigger_type, run.triggered_by, run.data_date) == ("RUNNING", "MANUAL", 1, date(2025, 6, 13))
    assert run.started_at is not None and run.completed_at is None


def test_one_running_run_per_job(db_session, seed):
    MarketDataRunService.start(db_session, "MF_DAILY", "MANUAL")
    with pytest.raises(JobAlreadyRunning, match="MF_DAILY is already running"):
        MarketDataRunService.start(db_session, "MF_DAILY", "SCHEDULER")
    # another job may run
    MarketDataRunService.start(db_session, "STOCK_DAILY", "SCHEDULER")
    assert db_session.query(MarketDataSyncRun).count() == 2


def test_stopped_run_is_failed_and_frees_the_job(db_session, seed):
    long_ago = utc_now() - timedelta(hours=3)
    stale = add_run(db_session, started=long_ago)
    busy = add_run(db_session, "MF_BACKFILL", started=long_ago, updated_at=utc_now())

    run = MarketDataRunService.start(db_session, "MF_DAILY", "SCHEDULER")

    assert run.status == "RUNNING"
    db_session.refresh(stale)
    assert stale.status == "FAILED"
    assert "not updated for 60 minutes" in stale.error_message
    assert stale.completed_at is not None and stale.duration_ms > 0
    # a long load kept alive by its heartbeat is not stopped
    db_session.refresh(busy)
    assert busy.status == "RUNNING"


def test_heartbeat(db_session, seed):
    run = add_run(db_session, updated_at=utc_now() - timedelta(minutes=30))
    MarketDataRunService.touch(db_session, run)
    assert as_utc(run.updated_at) > utc_now() - timedelta(minutes=1)
    assert MarketDataRunService.fail_stale_runs(db_session) == 0


def test_finish_statuses(db_session, seed):
    success = MarketDataRunService.start(db_session, "MF_DAILY", "CLI")
    MarketDataRunService.finish(db_session, success, JobResult(rows_read=10, prices_upserted=7, data_date=date(2025, 6, 13)))
    assert (success.status, success.rows_read, success.prices_upserted, success.data_date) == ("SUCCESS", 10, 7, date(2025, 6, 13))
    assert success.warnings is None and success.duration_ms >= 0

    partial = MarketDataRunService.start(db_session, "STOCK_DAILY", "CLI")
    result = JobResult()
    result.warn("FILE_MISSING", "No bhavcopy", failed=True)
    MarketDataRunService.finish(db_session, partial, result)
    assert (partial.status, partial.warnings[0]["message"]) == ("PARTIAL", "No bhavcopy")

    failed = MarketDataRunService.start(db_session, "STOCK_MASTER", "CLI")
    MarketDataRunService.finish(db_session, failed, JobResult(), ValueError("x" * 5000))
    assert failed.status == "FAILED"
    assert failed.error_message.startswith("ValueError: x")
    assert len(failed.error_message) == 4000


# -----------------------------
# Queries
# -----------------------------
def test_page_of_runs_newest_first(db_session, seed):
    base = utc_now() - timedelta(days=1)
    for hours in range(5):
        add_run(db_session, "MF_DAILY", "SUCCESS", started=base + timedelta(hours=hours))
    add_run(db_session, "STOCK_DAILY", "FAILED", started=base)

    page = MarketDataRunService.get_page(db_session, page=2, page_size=2)
    assert (page["total"], page["total_pages"], page["page"]) == (6, 3, 2)
    first_page = MarketDataRunService.get_page(db_session, page_size=2)["items"]
    assert as_utc(first_page[0].started_at) > as_utc(first_page[1].started_at)

    assert MarketDataRunService.get_page(db_session, job_type="STOCK_DAILY")["total"] == 1
    assert MarketDataRunService.get_page(db_session, status="SUCCESS")["total"] == 5
    assert MarketDataRunService.get_page(db_session, job_type="MF_BACKFILL") == {
        "items": [], "total": 0, "page": 1, "page_size": 20, "total_pages": 0,
    }


def test_last_success_counts_successful_runs_only(db_session, seed):
    old = utc_now() - timedelta(days=2)
    new = utc_now() - timedelta(hours=1)
    add_run(db_session, "MF_DAILY", "SUCCESS", started=old)
    add_run(db_session, "MF_DAILY", "PARTIAL", started=new)
    add_run(db_session, "STOCK_DAILY", "FAILED", started=new)

    times = MarketDataRunService.last_success_times(db_session)
    assert set(times) == {"MF_DAILY"}
    assert abs(times["MF_DAILY"] - old) < timedelta(seconds=1)


def test_job_summaries(db_session, seed):
    success = add_run(db_session, "MF_DAILY", "PARTIAL", started=utc_now() - timedelta(hours=2))
    running = add_run(db_session, "MF_DAILY", "RUNNING")

    summaries = {s["job_type"]: s for s in MarketDataRunService.job_summaries(db_session)}
    assert list(summaries) == ["MF_DAILY", "MF_BACKFILL", "STOCK_MASTER", "STOCK_DAILY", "STOCK_BACKFILL"]
    mf = summaries["MF_DAILY"]
    assert (mf["is_running"], mf["running_run_id"], mf["last_run"].id) == (True, running.id, running.id)
    assert as_utc(mf["last_success_at"]) == as_utc(success.completed_at)
    assert summaries["STOCK_DAILY"] == {
        "job_type": "STOCK_DAILY", "is_running": False, "running_run_id": None, "last_run": None, "last_success_at": None,
    }


def test_backfill_progress(db_session, seed):
    now = utc_now()
    db_session.add_all([
        MarketDataBackfillItem(job_type="MF_BACKFILL", item_key="1", status="DONE", done_at=now),
        MarketDataBackfillItem(job_type="MF_BACKFILL", item_key="2", status="PENDING"),
        MarketDataBackfillItem(job_type="MF_BACKFILL", item_key="3", status="FAILED"),
        MarketDataBackfillItem(job_type="STOCK_BACKFILL", item_key="NSE:2025-06-13", status="SKIPPED", done_at=now),
    ])
    db_session.commit()
    assert MarketDataRunService.backfill_progress(db_session) == [
        {"job_type": "MF_BACKFILL", "total": 3, "pending": 1, "done": 1, "skipped": 0, "failed": 1},
        {"job_type": "STOCK_BACKFILL", "total": 1, "pending": 0, "done": 0, "skipped": 1, "failed": 0},
    ]


# -----------------------------
# Starting / running jobs
# -----------------------------
def test_start_runs_all_or_none(db_session, seed):
    add_run(db_session, "MF_DAILY")
    with pytest.raises(JobAlreadyRunning):
        MarketDataService.start_runs(db_session, ["STOCK_MASTER", "STOCK_DAILY", "MF_DAILY"], "MANUAL", 1)
    assert db_session.query(MarketDataSyncRun).count() == 1

    runs = MarketDataService.start_runs(db_session, ["STOCK_MASTER", "STOCK_DAILY"], "MANUAL", 1)
    assert [run.job_type for run in runs] == ["STOCK_MASTER", "STOCK_DAILY"]


def test_start_runs_race_undoes_the_started_ones(db_session, seed, monkeypatch):
    real_start = MarketDataRunService.start
    calls = []

    def start(db, job_type, *args, **kwargs):
        calls.append(job_type)
        if len(calls) == 2:
            raise JobAlreadyRunning(job_type)
        return real_start(db, job_type, *args, **kwargs)

    monkeypatch.setattr(MarketDataRunService, "start", start)
    with pytest.raises(JobAlreadyRunning):
        MarketDataService.start_runs(db_session, ["STOCK_MASTER", "STOCK_DAILY"], "MANUAL", 1)
    first = db_session.query(MarketDataSyncRun).one()
    assert (first.job_type, first.status, first.error_message) == ("STOCK_MASTER", "FAILED", "RuntimeError: Not run - another run started.")


def test_execute_a_run(sessions, db_session):
    run = MarketDataRunService.start(db_session, "MF_DAILY", "MANUAL", 1)
    feeds = FakeFeeds(nav_all=fixture_text("navall.txt"))

    status = MarketDataService.execute(sessions, run.id, feeds=feeds)

    assert status == "SUCCESS"
    db_session.expire_all()
    stored = db_session.get(MarketDataSyncRun, run.id)
    assert (stored.status, stored.masters_created, stored.prices_upserted) == ("SUCCESS", 7, 6)
    assert stored.warnings[0]["type"] == "DEACTIVATION_SKIPPED"
    assert db_session.query(InvestmentMaster).count() == 7
    # feeds given by the caller are the caller's to close
    assert feeds.closed is False


def test_failed_job_changes_nothing(sessions, db_session, monkeypatch):
    def broken_after_writing(db, feeds, result, run, params):
        db.add(InvestmentMaster(investment_type="MF", code="X", name="X"))
        db.flush()
        raise RuntimeError("AMFI is down")

    monkeypatch.setitem(market_data_service.JOB_RUNNERS, "MF_DAILY", broken_after_writing)
    run = MarketDataRunService.start(db_session, "MF_DAILY", "SCHEDULER")

    assert MarketDataService.execute(sessions, run.id, feeds=FakeFeeds()) == "FAILED"

    db_session.expire_all()
    stored = db_session.get(MarketDataSyncRun, run.id)
    assert (stored.status, stored.error_message) == ("FAILED", "RuntimeError: AMFI is down")
    assert db_session.query(InvestmentMaster).count() == 0


def test_execute_only_running_runs(sessions, db_session):
    done = add_run(db_session, "MF_DAILY", "SUCCESS")
    assert MarketDataService.execute(sessions, done.id, feeds=FakeFeeds()) == "SUCCESS"
    assert MarketDataService.execute(sessions, uuid.uuid4(), feeds=FakeFeeds()) is None


def test_execute_opens_and_closes_the_real_sources(sessions, db_session, monkeypatch):
    opened = []

    class Sources(FakeFeeds):
        def __init__(self):
            super().__init__(nav_all=fixture_text("navall.txt"))
            opened.append(self)

    monkeypatch.setattr(market_data_service, "MarketDataFeeds", Sources)
    run = MarketDataRunService.start(db_session, "MF_DAILY", "SCHEDULER")

    assert MarketDataService.execute(sessions, run.id) == "SUCCESS"
    assert len(opened) == 1 and opened[0].closed


def test_execute_all_one_after_the_other(sessions, db_session):
    runs = MarketDataService.start_runs(db_session, ["STOCK_DAILY", "MF_DAILY"], "MANUAL", 1)
    feeds = FakeFeeds(nav_all=fixture_text("navall.txt"))

    statuses = MarketDataService.execute_all(sessions, [run.id for run in runs], feeds=feeds, day=date(2025, 6, 13))

    # no bhavcopy for the day asked: nothing loaded, not a failure
    assert statuses == ["SUCCESS", "SUCCESS"]
    assert [call[0] for call in feeds.calls] == ["bhavcopy", "bhavcopy", "amfi"]


def test_run_job_now(sessions, db_session):
    feeds = FakeFeeds(nav_all=fixture_text("navall.txt"))
    assert MarketDataService.run_job(sessions, "MF_DAILY", "CLI", feeds=feeds) == "SUCCESS"
    assert db_session.query(MarketDataSyncRun).one().trigger_type == "CLI"

    add_run(db_session, "MF_DAILY")
    with pytest.raises(JobAlreadyRunning):
        MarketDataService.run_job(sessions, "MF_DAILY", "CLI", feeds=feeds)


@pytest.mark.parametrize(
    "job_type, feeds, params, calls",
    [
        ("STOCK_MASTER", FakeFeeds(lists={"u": fixture_text("nse_equity_list.csv")}), {}, [("download", "u")]),
        ("STOCK_DAILY", FakeFeeds(), {"day": date(2025, 6, 13)}, [("bhavcopy", "NSE", date(2025, 6, 13)), ("bhavcopy", "BSE", date(2025, 6, 13))]),
        ("MF_BACKFILL", FakeFeeds(), {"years": 1, "limit": 5}, []),
        ("STOCK_BACKFILL", FakeFeeds(), {"years": 1, "limit": 1}, None),
    ],
)
def test_each_job_type_runs_its_job(sessions, db_session, job_type, feeds, params, calls):
    assert MarketDataService.run_job(sessions, job_type, "CLI", feeds=feeds, **params) == "SUCCESS"
    if calls is not None:
        assert feeds.calls == calls
    else:
        assert len(feeds.calls) == 1


def test_status(db_session, seed):
    db_session.add_all([
        InvestmentMaster(investment_type="MF", code="1", name="A", is_active=True, last_price=D("10"), last_price_date=date(2025, 6, 13), price_source="AMFI"),
        InvestmentMaster(investment_type="MF", code="2", name="B", is_active=True),
        InvestmentMaster(investment_type="MF", code="3", name="C", is_active=False),
        InvestmentMaster(investment_type="STOCK", code="TCS", name="TCS", is_active=True),
        InvestmentMaster(investment_type="GOLD", code="G", name="G", is_active=True),
    ])
    db_session.commit()

    status = MarketDataService.status(db_session)

    assert status["masters"] == {"mutual_funds": 2, "stocks": 1, "with_price": 1, "without_price": 2}
    assert status["markets"] == []
    assert len(status["jobs"]) == 5
    assert [b["job_type"] for b in status["backfills"]] == ["MF_BACKFILL", "STOCK_BACKFILL"]
    assert status["as_of"] is not None


def test_running_runs_of_any_job(db_session, seed):
    add_run(db_session, "MF_DAILY")
    add_run(db_session, "STOCK_DAILY")
    add_run(db_session, "STOCK_MASTER", "SUCCESS")
    assert sorted(run.job_type for run in MarketDataRunService.running(db_session)) == ["MF_DAILY", "STOCK_DAILY"]
    assert [run.job_type for run in MarketDataRunService.running(db_session, ["STOCK_DAILY"])] == ["STOCK_DAILY"]
