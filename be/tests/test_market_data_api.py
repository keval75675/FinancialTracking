"""
Market data API (/market-data): refresh panel status, the refresh button
(runs started, then run in the background), the history loads, runs and
their warnings, admin only actions.
"""
import uuid
from datetime import date, datetime, timedelta, timezone

import pytest

from app.models.market_data import MarketDataSyncRun
from app.routes import market_data as market_data_routes
from tests.market_data_fakes import (
    FakeFeeds,
    fixture_json,
    fixture_text,
    sector_lists,
    stock_lists,
)

API = "/market-data"
FRIDAY = date(2025, 6, 13)


@pytest.fixture()
def feeds(client):
    """Sample files of every source for the jobs run in the background."""
    fake = FakeFeeds(
        nav_all=fixture_text("navall.txt"),
        schemes={"122639": fixture_json("mfapi_122639.json")},
        lists=stock_lists(),
        sectors=sector_lists(),
        bhavcopies={
            ("NSE", FRIDAY): fixture_text("nse_bhavcopy_udiff.csv"),
            ("BSE", FRIDAY): fixture_text("bse_bhavcopy_udiff.csv"),
        },
    )
    client.app.dependency_overrides[market_data_routes.get_feeds] = lambda: fake
    return fake


@pytest.fixture()
def not_admin(monkeypatch):
    monkeypatch.setenv("ADMIN_USER_IDS", "99")


def add_run(db_session, job_type="MF_DAILY", status="RUNNING", **values):
    started = values.pop("started_at", datetime.now(timezone.utc))
    run = MarketDataSyncRun(
        id=uuid.uuid4(),
        job_type=job_type,
        trigger_type="SCHEDULER",
        status=status,
        started_at=started,
        updated_at=started,
        completed_at=None if status == "RUNNING" else started + timedelta(seconds=3),
        **values,
    )
    db_session.add(run)
    db_session.commit()
    return run


def runs(db_session):
    db_session.expire_all()
    return {run.job_type: run for run in db_session.query(MarketDataSyncRun)}


# -----------------------------
# Refresh
# -----------------------------
def test_refresh_all_runs_every_daily_job(client, feeds, db_session):
    response = client.post(f"{API}/sync", json={})

    assert response.status_code == 202, response.text
    started = response.json()["runs"]
    assert [run["job_type"] for run in started] == ["STOCK_MASTER", "STOCK_DAILY", "MF_DAILY"]
    assert {run["status"] for run in started} == {"RUNNING"}
    assert {(run["trigger_type"], run["triggered_by"]) for run in started} == {("MANUAL", 1)}

    # the background task ran them one after the other
    done = runs(db_session)
    assert done["STOCK_MASTER"].status == "SUCCESS"
    assert done["MF_DAILY"].status == "SUCCESS"
    assert done["MF_DAILY"].masters_created == 7


def test_refresh_one_job(client, feeds, db_session):
    response = client.post(f"{API}/sync", json={"job_type": "MF_DAILY"})
    assert response.status_code == 202
    assert [run["job_type"] for run in response.json()["runs"]] == ["MF_DAILY"]
    assert [call[0] for call in feeds.calls] == ["amfi"]


def test_refresh_stock_prices_of_a_day(client, feeds, db_session):
    response = client.post(f"{API}/sync", json={"job_type": "STOCK_DAILY", "data_date": "2025-06-13"})
    assert response.status_code == 202, response.text
    assert response.json()["runs"][0]["data_date"] == "2025-06-13"
    assert feeds.calls == [("bhavcopy", "NSE", FRIDAY), ("bhavcopy", "BSE", FRIDAY)]
    stored = runs(db_session)["STOCK_DAILY"]
    assert (stored.status, stored.prices_upserted) == ("SUCCESS", 9)


def test_data_date_is_for_stock_prices_only(client, feeds):
    response = client.post(f"{API}/sync", json={"job_type": "MF_DAILY", "data_date": "2025-06-13"})
    assert response.status_code == 400
    assert response.json()["detail"] == "data_date is for STOCK_DAILY only."


@pytest.mark.parametrize("job_type", ["MF_BACKFILL", "GOLD_DAILY", ""])
def test_refresh_of_other_jobs_is_refused(client, feeds, job_type):
    assert client.post(f"{API}/sync", json={"job_type": job_type}).status_code == 422


def test_refresh_while_running_is_refused(client, feeds, db_session):
    add_run(db_session, "STOCK_DAILY")

    response = client.post(f"{API}/sync", json={})

    assert response.status_code == 409
    assert response.json()["detail"] == "STOCK_DAILY is already running."
    assert len(runs(db_session)) == 1
    assert feeds.calls == []


def test_refresh_is_for_admins(client, feeds, not_admin, db_session):
    response = client.post(f"{API}/sync", json={})
    assert response.status_code == 403
    assert runs(db_session) == {}


# -----------------------------
# History load
# -----------------------------
def test_history_load_of_the_funds(client, feeds, db_session):
    client.post(f"{API}/sync", json={"job_type": "MF_DAILY"})

    response = client.post(f"{API}/backfill", json={"asset": "MF", "years": 10})

    assert response.status_code == 202, response.text
    assert response.json()["runs"][0]["job_type"] == "MF_BACKFILL"
    stored = runs(db_session)["MF_BACKFILL"]
    # only 122639 has a history in the samples: 4 NAVs in 10 years, the one of
    # 13 June is the AMFI one already stored (more trusted) - 3 written
    assert (stored.status, stored.rows_read, stored.prices_upserted) == ("SUCCESS", 4, 3)
    status = client.get(f"{API}/status").json()
    mf = next(b for b in status["backfills"] if b["job_type"] == "MF_BACKFILL")
    assert (mf["total"], mf["done"], mf["skipped"], mf["pending"]) == (7, 1, 6, 0)


def test_history_load_limit(client, feeds, db_session):
    client.post(f"{API}/sync", json={"job_type": "MF_DAILY"})
    client.post(f"{API}/backfill", json={"asset": "MF", "limit": 2})
    status = client.get(f"{API}/status").json()
    mf = next(b for b in status["backfills"] if b["job_type"] == "MF_BACKFILL")
    assert (mf["total"], mf["pending"]) == (7, 5)


def test_history_load_of_the_stocks(client, feeds, db_session):
    response = client.post(f"{API}/backfill", json={"asset": "STOCK", "years": 1, "limit": 2})
    assert response.status_code == 202
    assert runs(db_session)["STOCK_BACKFILL"].status == "SUCCESS"


@pytest.mark.parametrize(
    "body",
    [{}, {"asset": "GOLD"}, {"asset": "MF", "years": 0}, {"asset": "MF", "years": 11}, {"asset": "MF", "limit": 0}],
)
def test_history_load_checks(client, feeds, body):
    assert client.post(f"{API}/backfill", json=body).status_code == 422


def test_history_load_while_running_and_for_admins(client, feeds, db_session, monkeypatch):
    add_run(db_session, "MF_BACKFILL")
    assert client.post(f"{API}/backfill", json={"asset": "MF"}).status_code == 409
    monkeypatch.setenv("ADMIN_USER_IDS", "99")
    assert client.post(f"{API}/backfill", json={"asset": "STOCK"}).status_code == 403


# -----------------------------
# Status
# -----------------------------
def test_status_after_a_refresh(client, feeds):
    client.post(f"{API}/sync", json={})
    # the sample bhavcopies are of Friday 13 June (not of today)
    client.post(f"{API}/sync", json={"job_type": "STOCK_DAILY", "data_date": "2025-06-13"})

    status = client.get(f"{API}/status").json()

    jobs = {job["job_type"]: job for job in status["jobs"]}
    assert jobs["MF_DAILY"]["last_run"]["status"] == "SUCCESS"
    assert jobs["MF_DAILY"]["last_success_at"] is not None
    assert jobs["MF_DAILY"]["is_running"] is False
    assert jobs["MF_BACKFILL"]["last_run"] is None
    assert {m["market"]: m["latest_price_date"] for m in status["markets"]} == {
        "BSE": "2025-06-13", "NAV": "2025-06-13", "NSE": "2025-06-13",
    }
    assert status["masters"]["mutual_funds"] == 7
    assert status["masters"]["stocks"] == 7
    assert status["masters"]["without_price"] == 1


def test_status_tells_who_can_start_the_jobs(client, monkeypatch):
    assert client.get(f"{API}/status").json()["can_manage"] is True
    monkeypatch.setenv("ADMIN_USER_IDS", "1")
    assert client.get(f"{API}/status").json()["can_manage"] is True


def test_status_is_for_every_user(client, not_admin, db_session):
    add_run(db_session, "MF_DAILY")
    body = client.get(f"{API}/status").json()
    assert body["can_manage"] is False
    mf = next(job for job in body["jobs"] if job["job_type"] == "MF_DAILY")
    assert mf["is_running"] is True
    assert mf["running_run_id"] == mf["last_run"]["id"]


# -----------------------------
# Runs
# -----------------------------
def test_runs_newest_first_with_filters(client, db_session):
    base = datetime.now(timezone.utc) - timedelta(days=1)
    for hours in range(3):
        add_run(db_session, "MF_DAILY", "SUCCESS", started_at=base + timedelta(hours=hours))
    add_run(
        db_session, "STOCK_DAILY", "PARTIAL", started_at=base,
        warnings=[{"type": "FILE_MISSING", "message": "No NSE bhavcopy"}],
    )

    body = client.get(f"{API}/sync-runs", params={"page_size": 2}).json()
    assert (body["total"], body["total_pages"], len(body["items"])) == (4, 2, 2)
    assert body["items"][0]["started_at"] > body["items"][1]["started_at"]

    partial = client.get(f"{API}/sync-runs", params={"job_type": "STOCK_DAILY", "status": "PARTIAL"}).json()
    assert partial["total"] == 1
    assert partial["items"][0]["warnings_count"] == 1
    # the list has no warnings - the run detail has them
    assert "warnings" not in partial["items"][0]


@pytest.mark.parametrize("params", [{"job_type": "GOLD"}, {"status": "DONE"}, {"page": 0}, {"page_size": 101}])
def test_runs_filter_checks(client, params):
    assert client.get(f"{API}/sync-runs", params=params).status_code == 422


def test_run_detail_with_warnings(client, db_session):
    run = add_run(
        db_session, "STOCK_DAILY", "PARTIAL",
        warnings=[{"type": "FILE_MISSING", "message": "No NSE bhavcopy for 2025-06-16", "day": "2025-06-16"}],
        rows_read=9, prices_upserted=9,
    )
    body = client.get(f"{API}/sync-runs/{run.id}").json()
    assert (body["status"], body["rows_read"], body["warnings_count"]) == ("PARTIAL", 9, 1)
    assert body["warnings"][0]["day"] == "2025-06-16"


def test_unknown_run(client):
    assert client.get(f"{API}/sync-runs/{uuid.uuid4()}").status_code == 404


def test_default_dependencies():
    from app.database import SessionLocal

    assert market_data_routes.get_session_factory() is SessionLocal
    assert market_data_routes.get_feeds() is None
    db = next(market_data_routes.get_db())
    db.close()
