"""
Prices of the investments (app/services/price_history_service.py):
writing day end prices (a more trusted source replaces, a less trusted
one does not), the latest price of the masters from the history of their
market, and reading prices.
"""
import uuid
from datetime import date
from decimal import Decimal

import pytest

from app.constants import market_data
from app.models.investment_master import InvestmentMaster
from app.models.market_data import InvestmentPriceHistory
from app.services.price_history_service import PriceHistoryService

D = Decimal


def add_master(db_session, investment_type="MF", code="122639", **values):
    master = InvestmentMaster(
        id=uuid.uuid4(), investment_type=investment_type, code=code, name=f"{investment_type} {code}", **values
    )
    db_session.add(master)
    db_session.commit()
    return master


def row(master, day, close, source="AMFI", market="NAV", **values):
    return PriceHistoryService.price_row(master.id, market, day, D(close), source, **values)


def stored(db_session, master, market="NAV"):
    return {
        p.price_date: (p.close, p.source)
        for p in db_session.query(InvestmentPriceHistory).filter_by(investment_id=master.id, market=market)
    }


# -----------------------------
# Market of a master
# -----------------------------
@pytest.mark.parametrize(
    "investment_type, values, market",
    [
        ("MF", {}, "NAV"),
        ("STOCK", {"exchange": "BSE", "nse_symbol": "TCS", "bse_code": "532540"}, "BSE"),
        ("STOCK", {"exchange": "NSE"}, "NSE"),
        ("STOCK", {"exchange": "XYZ", "nse_symbol": "TCS"}, "NSE"),
        ("STOCK", {"bse_code": "512345"}, "BSE"),
        ("STOCK", {}, "NSE"),
        ("GOLD", {}, None),
        ("SSY", {}, None),
    ],
)
def test_market_of(investment_type, values, market):
    master = InvestmentMaster(investment_type=investment_type, code="X", name="X", **values)
    assert PriceHistoryService.market_of(master) == market


# -----------------------------
# Writing prices
# -----------------------------
def test_prices_are_added(db_session, seed):
    fund = add_master(db_session)
    written = PriceHistoryService.upsert(db_session, [
        row(fund, date(2025, 6, 12), "84.9"),
        row(fund, date(2025, 6, 13), "85.1234"),
    ])
    db_session.commit()

    assert written == 2
    assert stored(db_session, fund) == {
        date(2025, 6, 12): (D("84.9"), "AMFI"),
        date(2025, 6, 13): (D("85.1234"), "AMFI"),
    }


def test_nothing_to_write(db_session, seed):
    assert PriceHistoryService.upsert(db_session, []) == 0


def test_more_trusted_source_replaces_the_price(db_session, seed):
    fund = add_master(db_session)
    day = date(2025, 6, 13)
    PriceHistoryService.upsert(db_session, [row(fund, day, "80", "CAS")])

    assert PriceHistoryService.upsert(db_session, [row(fund, day, "85.12", "AMFI")]) == 1
    assert stored(db_session, fund)[day] == (D("85.12"), "AMFI")

    # same trust replaces too (a corrected file)
    assert PriceHistoryService.upsert(db_session, [row(fund, day, "85.13", "AMFI")]) == 1
    assert stored(db_session, fund)[day] == (D("85.13"), "AMFI")


def test_less_trusted_source_does_not_replace(db_session, seed):
    fund = add_master(db_session)
    day = date(2025, 6, 13)
    PriceHistoryService.upsert(db_session, [row(fund, day, "85.12", "AMFI")])

    for source in ("MFAPI", "CAS", "MANUAL", "MIGRATION"):
        assert PriceHistoryService.upsert(db_session, [row(fund, day, "1", source)]) == 0
    assert stored(db_session, fund)[day] == (D("85.12"), "AMFI")


def test_exchange_values_are_replaced_together(db_session, seed):
    stock = add_master(db_session, "STOCK", "TCS", exchange="NSE")
    day = date(2025, 6, 13)
    PriceHistoryService.upsert(db_session, [row(stock, day, "3400", "CAS", "NSE")])
    PriceHistoryService.upsert(db_session, [row(
        stock, day, "3450.55", "NSE", "NSE",
        open=D("3425"), high=D("3460"), low=D("3410"), previous_close=D("3420.1"), volume=1250000,
    )])
    price = db_session.query(InvestmentPriceHistory).one()
    assert (price.close, price.open, price.high, price.low, price.previous_close, price.volume, price.source) == (
        D("3450.55"), D("3425"), D("3460"), D("3410"), D("3420.1"), 1250000, "NSE",
    )


def test_same_day_on_each_market(db_session, seed):
    stock = add_master(db_session, "STOCK", "TCS")
    day = date(2025, 6, 13)
    PriceHistoryService.upsert(db_session, [row(stock, day, "3450", "NSE", "NSE"), row(stock, day, "3451", "BSE", "BSE")])
    assert stored(db_session, stock, "NSE") == {day: (D("3450"), "NSE")}
    assert stored(db_session, stock, "BSE") == {day: (D("3451"), "BSE")}


def test_duplicates_in_one_write_keep_the_most_trusted(db_session, seed):
    fund = add_master(db_session)
    day = date(2025, 6, 13)
    written = PriceHistoryService.upsert(db_session, [
        row(fund, day, "80", "CAS"),
        row(fund, day, "85", "AMFI"),
        row(fund, day, "81", "MANUAL"),
        row(fund, day, "86", "AMFI"),
    ])
    assert written == 1
    assert stored(db_session, fund)[day] == (D("86"), "AMFI")


def test_deduplicate():
    master_id = uuid.uuid4()
    rows = [
        {"investment_id": master_id, "market": "NAV", "price_date": date(2025, 6, 13), "close": D("1"), "source": "MFAPI"},
        {"investment_id": master_id, "market": "NAV", "price_date": date(2025, 6, 13), "close": D("2"), "source": "CAS"},
        {"investment_id": master_id, "market": "NAV", "price_date": date(2025, 6, 12), "close": D("3"), "source": "CAS"},
    ]
    kept = PriceHistoryService.deduplicate(rows)
    assert sorted((r["price_date"], r["close"]) for r in kept) == [(date(2025, 6, 12), D("3")), (date(2025, 6, 13), D("1"))]


def test_large_writes_go_in_batches(db_session, seed, monkeypatch):
    monkeypatch.setattr("app.services.price_history_service.PRICE_BATCH_SIZE", 3)
    fund = add_master(db_session)
    rows = [row(fund, date(2025, 1, day), str(10 + day)) for day in range(1, 11)]
    assert PriceHistoryService.upsert(db_session, rows) == 10
    assert len(stored(db_session, fund)) == 10


def test_upsert_needs_a_supported_database(db_session):
    class Dialect:
        name = "mysql"

    class Bind:
        dialect = Dialect()

    class FakeSession:
        def get_bind(self):
            return Bind()

    with pytest.raises(NotImplementedError, match="mysql"):
        PriceHistoryService.insert_statement(FakeSession())


# -----------------------------
# Latest price of the masters
# -----------------------------
def test_latest_price_and_previous_close_from_the_row_before(db_session, seed):
    fund = add_master(db_session)
    PriceHistoryService.upsert(db_session, [
        row(fund, date(2025, 6, 11), "84.1"),
        row(fund, date(2025, 6, 12), "84.9", "MFAPI"),
        row(fund, date(2025, 6, 13), "85.1234"),
    ])

    assert PriceHistoryService.refresh_latest(db_session, [fund.id]) == 1
    assert (fund.last_price, fund.last_price_date, fund.previous_close, fund.price_source) == (
        D("85.1234"), date(2025, 6, 13), D("84.9"), "AMFI",
    )
    # nothing new: unchanged
    assert PriceHistoryService.refresh_latest(db_session, [fund.id]) == 0


def test_previous_close_of_the_bhavcopy_wins(db_session, seed):
    stock = add_master(db_session, "STOCK", "TCS", exchange="NSE")
    PriceHistoryService.upsert(db_session, [
        row(stock, date(2025, 6, 12), "3400", "NSE", "NSE"),
        row(stock, date(2025, 6, 13), "3450", "NSE", "NSE", previous_close=D("3420")),
    ])
    PriceHistoryService.refresh_latest(db_session, [stock.id])
    assert (stock.last_price, stock.previous_close) == (D("3450"), D("3420"))


def test_zero_previous_close_falls_back_to_the_row_before(db_session, seed):
    stock = add_master(db_session, "STOCK", "NEWCO", exchange="NSE")
    PriceHistoryService.upsert(db_session, [
        row(stock, date(2025, 6, 12), "100", "NSE", "NSE"),
        row(stock, date(2025, 6, 13), "122", "NSE", "NSE", previous_close=D("0")),
    ])
    PriceHistoryService.refresh_latest(db_session, [stock.id])
    assert stock.previous_close == D("100")


def test_single_price_has_no_previous_close(db_session, seed):
    fund = add_master(db_session)
    PriceHistoryService.upsert(db_session, [row(fund, date(2025, 6, 13), "85")])
    PriceHistoryService.refresh_latest(db_session, [fund.id])
    assert (fund.last_price, fund.previous_close) == (D("85"), None)


def test_stock_latest_price_is_of_its_exchange(db_session, seed):
    stock = add_master(db_session, "STOCK", "TCS", exchange="BSE", nse_symbol="TCS", bse_code="532540")
    day = date(2025, 6, 13)
    PriceHistoryService.upsert(db_session, [
        row(stock, day, "3450", "NSE", "NSE"),
        row(stock, day, "3451", "BSE", "BSE"),
        row(stock, date(2025, 6, 16), "3500", "NSE", "NSE"),
    ])
    PriceHistoryService.refresh_latest(db_session, [stock.id])
    assert (stock.last_price, stock.last_price_date, stock.price_source) == (D("3451"), day, "BSE")

    stock.exchange = "NSE"
    PriceHistoryService.refresh_latest(db_session, [stock.id])
    assert (stock.last_price, stock.last_price_date, stock.previous_close) == (D("3500"), date(2025, 6, 16), D("3450"))


def test_since_only_looks_at_recent_prices(db_session, seed):
    fund = add_master(db_session)
    old = add_master(db_session, code="100002")
    PriceHistoryService.upsert(db_session, [
        row(fund, date(2025, 5, 1), "80"),
        row(fund, date(2025, 6, 13), "85"),
        row(old, date(2020, 1, 2), "10.5"),
    ])
    PriceHistoryService.refresh_latest(db_session, [fund.id, old.id], since=date(2025, 6, 1))
    # the May price is before the window - no previous close
    assert (fund.last_price, fund.previous_close) == (D("85"), None)
    # nothing since: left as it is
    assert old.last_price is None

    PriceHistoryService.refresh_latest(db_session, [old.id])
    assert old.last_price == D("10.5")


def test_master_without_prices_loses_its_latest_price(db_session, seed):
    """E.g. a stock switched to an exchange it has no price on."""
    stock = add_master(
        db_session, "STOCK", "TCS", exchange="BSE",
        last_price=D("3450"), last_price_date=date(2025, 6, 13), price_source="NSE",
    )
    assert PriceHistoryService.refresh_latest(db_session, [stock.id]) == 1
    assert (stock.last_price, stock.last_price_date, stock.price_source) == (None, None, None)


def test_other_types_are_not_priced(db_session, seed):
    gold = add_master(db_session, "GOLD", "GOLD24K")
    assert PriceHistoryService.refresh_latest(db_session, [gold.id]) == 0


def test_refresh_in_batches(db_session, seed, monkeypatch):
    monkeypatch.setattr("app.services.price_history_service.REFRESH_BATCH_SIZE", 2)
    funds = [add_master(db_session, code=str(100000 + n)) for n in range(5)]
    PriceHistoryService.upsert(db_session, [row(fund, date(2025, 6, 13), "10") for fund in funds])
    assert PriceHistoryService.refresh_latest(db_session, [f.id for f in funds] + [funds[0].id]) == 5


# -----------------------------
# One price
# -----------------------------
def test_record_a_price(db_session, seed):
    fund = add_master(db_session)
    assert PriceHistoryService.record(db_session, fund, date(2025, 3, 31), D("70"), "CAS") is True
    assert (fund.last_price, fund.price_source) == (D("70"), "CAS")


def test_record_keeps_a_more_trusted_price(db_session, seed):
    fund = add_master(db_session)
    PriceHistoryService.record(db_session, fund, date(2025, 3, 31), D("71"), "AMFI")
    assert PriceHistoryService.record(db_session, fund, date(2025, 3, 31), D("70"), "CAS") is False
    assert (fund.last_price, fund.price_source) == (D("71"), "AMFI")


def test_older_statement_price_does_not_move_the_latest_price(db_session, seed):
    fund = add_master(db_session)
    PriceHistoryService.record(db_session, fund, date(2025, 6, 13), D("85"), "AMFI")
    assert PriceHistoryService.record(db_session, fund, date(2025, 3, 31), D("70"), "CAS") is True
    assert (fund.last_price, fund.last_price_date, fund.previous_close) == (D("85"), date(2025, 6, 13), D("70"))


@pytest.mark.parametrize("price, day", [(None, date(2025, 1, 1)), (D("0"), date(2025, 1, 1)), (D("10"), None)])
def test_record_nothing(db_session, seed, price, day):
    fund = add_master(db_session)
    assert PriceHistoryService.record(db_session, fund, day, price, "CAS") is False


def test_record_nothing_for_other_types(db_session, seed):
    gold = add_master(db_session, "GOLD", "GOLD24K")
    assert PriceHistoryService.record(db_session, gold, date(2025, 1, 1), D("7000"), "MANUAL") is False


# -----------------------------
# Reading
# -----------------------------
def test_prices_between_two_days(db_session, seed):
    stock = add_master(db_session, "STOCK", "TCS")
    PriceHistoryService.upsert(db_session, [
        row(stock, date(2025, 6, day), str(3400 + day), "NSE", "NSE", volume=day) for day in (10, 11, 12, 13)
    ] + [row(stock, date(2025, 6, 11), "1", "BSE", "BSE")])

    prices = PriceHistoryService.get_prices(db_session, stock.id, "NSE", date(2025, 6, 11), date(2025, 6, 12))
    assert [(p["price_date"], p["close"], p["volume"], p["source"]) for p in prices] == [
        (date(2025, 6, 11), D("3411"), 11, "NSE"),
        (date(2025, 6, 12), D("3412"), 12, "NSE"),
    ]
    assert PriceHistoryService.markets_of(db_session, stock.id) == ["BSE", "NSE"]


def test_latest_days_per_market(db_session, seed):
    fund = add_master(db_session)
    stock = add_master(db_session, "STOCK", "TCS")
    PriceHistoryService.upsert(db_session, [
        row(fund, date(2025, 6, 13), "85"),
        row(stock, date(2025, 6, 12), "3400", "NSE", "NSE"),
        row(stock, date(2025, 6, 13), "3450", "CAS", "NSE"),
    ])
    assert PriceHistoryService.latest_dates(db_session) == {"NAV": date(2025, 6, 13), "NSE": date(2025, 6, 13)}
    assert PriceHistoryService.latest_date(db_session, "NSE") == date(2025, 6, 13)
    # loaded from the bhavcopy (source NSE) - the CAS price does not count
    assert PriceHistoryService.latest_date(db_session, "NSE", source="NSE") == date(2025, 6, 12)
    assert PriceHistoryService.latest_date(db_session, "BSE") is None


def test_history_from(db_session, seed):
    fund = add_master(db_session)
    other = add_master(db_session, code="118989")
    PriceHistoryService.upsert(db_session, [
        row(fund, date(2020, 6, 15), "25"),
        row(fund, date(2025, 6, 13), "85"),
        row(other, date(2024, 1, 1), "50"),
    ])
    assert PriceHistoryService.update_history_from(db_session, [fund.id]) == 1
    assert (fund.history_from, other.history_from) == (date(2020, 6, 15), None)
    assert PriceHistoryService.update_history_from(db_session) == 1
    assert other.history_from == date(2024, 1, 1)
    assert PriceHistoryService.update_history_from(db_session, []) == 0
    assert PriceHistoryService.update_history_from(db_session, [uuid.uuid4()]) == 0


def test_batch_size_constant_is_sane():
    # PostgreSQL accepts at most 65535 parameters per statement (10 per price)
    assert market_data.PRICE_BATCH_SIZE * 10 < 65535
