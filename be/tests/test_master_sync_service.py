"""
Masters of the market data lists (app/services/master_sync_service.py):
matching (every user's masters), the master kept and the duplicates
merged into it, merge conflicts, identifiers moving between masters,
funds (Direct + Growth only added, ETFs are stocks), stocks (one master
per ISIN on NSE and BSE, exchange of the price) and deactivation.
"""
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.market_data.records import AmfiScheme
from app.models.investment_account import InvestmentAccount
from app.models.investment_holding import InvestmentHolding
from app.models.investment_master import InvestmentMaster
from app.models.investment_transaction import InvestmentTransaction
from app.models.market_data import InvestmentPriceHistory
from app.services.market_data_run_service import JobResult, as_utc
from app.services.master_sync_service import MasterIndex, MasterSyncService

D = Decimal
NOW = datetime(2025, 6, 13, 18, 0, tzinfo=timezone.utc)
TODAY = date(2025, 6, 13)


# -----------------------------
# Helpers
# -----------------------------
def add_master(db_session, investment_type="MF", code="122639", user_id=None, created_at=None, **values):
    master = InvestmentMaster(
        id=uuid.uuid4(),
        investment_type=investment_type,
        code=code,
        name=values.pop("name", f"{investment_type} {code}"),
        user_id=user_id,
        is_active=values.pop("is_active", True),
        **values,
    )
    if created_at is not None:
        master.created_at = created_at
    db_session.add(master)
    db_session.commit()
    return master


def add_account(db_session, user_id=1, name=None):
    account = InvestmentAccount(id=uuid.uuid4(), name=name or f"Account {uuid.uuid4().hex[:6]}", account_type="MF", user_id=user_id)
    db_session.add(account)
    db_session.commit()
    return account


def add_holding(db_session, master, account, user_id=1, units="10"):
    holding = InvestmentHolding(
        id=uuid.uuid4(),
        investment_account_id=account.id,
        investment_id=master.id,
        units=D(units),
        average_price=D("50"),
        invested_amount=D(units) * 50,
        user_id=user_id,
    )
    db_session.add(holding)
    db_session.commit()
    return holding


def add_transaction(db_session, master, account, user_id=1):
    item = InvestmentTransaction(
        id=uuid.uuid4(),
        investment_account_id=account.id,
        investment_id=master.id,
        transaction_date=date(2024, 1, 10),
        transaction_type="SIP",
        units=D("10"),
        price=D("50"),
        amount=D("500"),
        import_source="CAS",
        user_id=user_id,
    )
    db_session.add(item)
    db_session.commit()
    return item


def scheme(code="122639", name="Parag Parikh Flexi Cap Fund - Direct Plan - Growth", **values):
    from app.utils.mf_scheme import option_type_of, plan_type_of

    return AmfiScheme(
        amfi_code=code,
        name=name,
        isin_growth=values.pop("isin_growth", "INF879O01027"),
        amc_name=values.pop("amc_name", "PPFAS Mutual Fund"),
        scheme_type="Open Ended Schemes",
        category=values.pop("category", "Equity Scheme - Flexi Cap Fund"),
        plan_type=plan_type_of(name),
        option_type=option_type_of(name),
        **values,
    )


def index_of(db_session):
    return MasterSyncService.load_index(db_session)


def masters(db_session, **filters):
    return db_session.query(InvestmentMaster).filter_by(**filters).all()


# -----------------------------
# Index
# -----------------------------
def test_index_finds_funds_by_amfi_code_code_and_isins(db_session, seed):
    by_amfi = add_master(db_session, "MF", "MYFUND", amfi_code="122639")
    by_code = add_master(db_session, "MF", "122639", user_id=1)
    by_isin = add_master(db_session, "MF", "P8042", isin="inf879o01027", user_id=2)
    by_reinvest = add_master(db_session, "MF", "X1", isin_reinvest="INF200K01QZ9")
    add_master(db_session, "STOCK", "122639")
    add_master(db_session, "GOLD", "122639", user_id=1)

    index = index_of(db_session)

    assert {m.id for m in index.fund_candidates(scheme())} == {by_amfi.id, by_code.id, by_isin.id}
    assert [m.id for m in index.fund_candidates(scheme("1", isin_growth=None, isin_reinvest="INF200K01QZ9"))] == [by_reinvest.id]
    assert index.fund_candidates(scheme("999999", isin_growth="INF000000000")) == []


def test_index_finds_stocks_by_isin_symbol_code_and_legacy_code(db_session, seed):
    by_isin = add_master(db_session, "STOCK", "INE467B01029", isin="INE467B01029")
    by_symbol = add_master(db_session, "STOCK", "X", nse_symbol="TCS", user_id=1)
    by_bse = add_master(db_session, "STOCK", "Y", bse_code="532540")
    by_code = add_master(db_session, "STOCK", "tcs", user_id=2)
    other_company = add_master(db_session, "STOCK", "TCS2", nse_symbol="OLDTCS", isin="INE000A01011")

    index = index_of(db_session)

    found = {m.id for m in index.stock_candidates("INE467B01029", nse_symbol="TCS", bse_code="532540")}
    assert found == {by_isin.id, by_symbol.id, by_bse.id, by_code.id}
    # a symbol match of another ISIN is another company
    assert index.stock_candidates("INE467B01029", nse_symbol="OLDTCS") == [by_isin]
    assert [m.id for m in index.stock_candidates(None, nse_symbol="OLDTCS")] == [other_company.id]


def test_index_etf_fund_is_a_stock_candidate(db_session, seed):
    etf = add_master(db_session, "MF", "102885", isin="INF204KB14I2")
    add_master(db_session, "MF", "122639", isin="INE467B01029")

    index = index_of(db_session)

    assert index.stock_candidates("INF204KB14I2", nse_symbol="NIFTYBEES") == [etf]
    # a fund only with a fund ISIN
    assert index.stock_candidates("INE467B01029") == []
    assert not index.is_exchange_traded(["INF204KB14I2"])


def test_index_exchange_traded_isins(db_session, seed):
    add_master(db_session, "STOCK", "NIFTYBEES", isin="INF204KB14I2")
    index = index_of(db_session)
    assert index.is_exchange_traded(["inf204kb14i2"])
    assert not index.is_exchange_traded(["INF879O01027"])


def test_index_reindex_and_remove(db_session, seed):
    master = add_master(db_session, "STOCK", "TCS", nse_symbol="TCS")
    index = index_of(db_session)
    master.nse_symbol = "TCSNEW"
    index.reindex(master)
    assert index.stock_candidates(None, nse_symbol="TCSNEW") == [master]
    assert index.stock_candidates(None, nse_symbol="TCS") == [master]  # still its code
    index.remove(master)
    assert index.stock_candidates(None, nse_symbol="TCSNEW") == []
    assert index.get([master.id]) == []


# -----------------------------
# Master kept / merges
# -----------------------------
def test_survivor_order(db_session, seed):
    old_private = add_master(db_session, "MF", "A", user_id=1, created_at=datetime(2020, 1, 1))
    shared_new = add_master(db_session, "MF", "B", created_at=datetime(2025, 1, 1), data_source="CAS")
    shared_old = add_master(db_session, "MF", "C", created_at=datetime(2024, 1, 1), data_source="MANUAL")
    feed = add_master(db_session, "MF", "D", created_at=datetime(2025, 6, 1), data_source="AMFI")

    order = sorted([old_private, shared_new, shared_old, feed], key=MasterSyncService.survivor_order)

    assert order == [feed, shared_old, shared_new, old_private]


def test_duplicates_are_merged_into_the_survivor(db_session, seed):
    survivor = add_master(db_session, "MF", "122639", data_source="CAS", created_at=datetime(2024, 1, 1))
    duplicate = add_master(db_session, "MF", "P8042", isin="INF879O01027", user_id=1, created_at=datetime(2023, 1, 1))
    account = add_account(db_session)
    other_account = add_account(db_session, user_id=2)
    holding = add_holding(db_session, duplicate, account)
    other_holding = add_holding(db_session, survivor, other_account, user_id=2)
    txn = add_transaction(db_session, duplicate, account)
    db_session.add(InvestmentPriceHistory(investment_id=duplicate.id, market="NAV", price_date=TODAY, close=D("80"), source="CAS"))
    db_session.commit()
    duplicate_id = duplicate.id

    result = JobResult()
    index = index_of(db_session)
    kept = MasterSyncService.resolve(db_session, index, index.fund_candidates(scheme()), result)
    db_session.commit()

    assert kept.id == survivor.id
    assert result.masters_merged == 1
    assert db_session.get(InvestmentMaster, duplicate_id) is None
    db_session.expire_all()
    assert db_session.get(InvestmentHolding, holding.id).investment_id == survivor.id
    assert db_session.get(InvestmentHolding, other_holding.id).investment_id == survivor.id
    assert db_session.get(InvestmentTransaction, txn.id).investment_id == survivor.id
    assert db_session.query(InvestmentPriceHistory).count() == 0
    assert index.get([duplicate_id]) == []


def test_duplicate_held_in_the_same_account_is_not_merged(db_session, seed):
    survivor = add_master(db_session, "MF", "122639", data_source="AMFI", amfi_code="122639")
    duplicate = add_master(db_session, "MF", "OLD", isin="INF879O01027", data_source="CAS")
    account = add_account(db_session)
    add_holding(db_session, survivor, account)
    kept_holding = add_holding(db_session, duplicate, account)

    result = JobResult()
    index = index_of(db_session)
    MasterSyncService.resolve(db_session, index, index.fund_candidates(scheme()), result)
    db_session.commit()

    assert (result.masters_merged, result.conflicts) == (0, 1)
    assert result.warnings[0]["type"] == "MERGE_CONFLICT"
    assert "merge the two holdings by hand" in result.warnings[0]["message"]
    assert result.warnings[0]["investment_id"] == str(duplicate.id)
    assert db_session.get(InvestmentHolding, kept_holding.id).investment_id == duplicate.id


def test_conflicting_shared_duplicate_gives_up_its_identifiers(db_session, seed):
    survivor = add_master(db_session, "STOCK", "TCS", data_source="NSE", nse_symbol="TCS", isin="INE467B01029")
    duplicate = add_master(db_session, "STOCK", "532540", data_source="CAS", bse_code="532540", isin="INE467B01029")
    account = add_account(db_session)
    add_holding(db_session, survivor, account)
    add_holding(db_session, duplicate, account)

    result = JobResult()
    index = index_of(db_session)
    MasterSyncService.save_stock(db_session, index, "BSE", result, NOW, isin="INE467B01029", symbol="532540", series="A")
    db_session.commit()

    assert result.conflicts == 1
    assert duplicate.bse_code is None
    assert survivor.bse_code == "532540"


def test_no_candidates():
    assert MasterSyncService.resolve(None, MasterIndex([]), [], JobResult()) is None


def test_identifier_moves_to_the_new_master(db_session, seed):
    """A symbol re-used after a rename goes to the company listed today."""
    old = add_master(db_session, "STOCK", "ABC", data_source="NSE", nse_symbol="ABC", isin="INE111A01011")
    private = add_master(db_session, "STOCK", "ABC", user_id=1, nse_symbol="ABC", isin="INE111A01011")

    result = JobResult()
    index = index_of(db_session)
    new = MasterSyncService.save_stock(db_session, index, "NSE", result, NOW, isin="INE222B01022", symbol="ABC", series="EQ", name="ABC New Ltd")
    db_session.commit()

    assert new.id not in (old.id, private.id)
    assert (new.nse_symbol, new.isin, new.user_id) == ("ABC", "INE222B01022", None)
    assert old.nse_symbol is None
    # private copies keep their symbol (the unique rule is for shared ones)
    assert private.nse_symbol == "ABC"


def test_assign_reports_changes_only():
    master = InvestmentMaster(name="X", last_price=D("10.5"))
    assert MasterSyncService.assign(master, {"name": "X", "last_price": D("10.50")}) is False
    assert MasterSyncService.assign(master, {"name": "Y"}) is True
    assert master.name == "Y"


# -----------------------------
# Funds
# -----------------------------
def test_new_direct_growth_fund_is_added(db_session, seed):
    result = JobResult()
    fund = MasterSyncService.save_fund(db_session, index_of(db_session), scheme(), result, NOW)
    db_session.commit()

    assert result.masters_created == 1
    assert (fund.investment_type, fund.code, fund.amfi_code, fund.isin, fund.user_id) == ("MF", "122639", "122639", "INF879O01027", None)
    assert (fund.amc_name, fund.category, fund.scheme_type) == ("PPFAS Mutual Fund", "Equity Scheme - Flexi Cap Fund", "Open Ended Schemes")
    assert (fund.plan_type, fund.option_type, fund.data_source) == ("DIRECT", "GROWTH", "AMFI")
    assert (fund.is_active, fund.currency, as_utc(fund.last_synced_at)) == (True, "INR", NOW)


@pytest.mark.parametrize(
    "name",
    [
        "Parag Parikh Flexi Cap Fund - Regular Plan - Growth",
        "SBI Blue Chip Fund - Direct Plan - IDCW",
        "Nippon India ETF Nifty 50 BeES",
    ],
)
def test_other_plans_are_not_added(db_session, seed, name):
    assert MasterSyncService.save_fund(db_session, index_of(db_session), scheme(name=name), JobResult(), NOW) is None
    assert masters(db_session) == []


def test_existing_fund_of_any_plan_is_kept_up_to_date(db_session, seed):
    """A regular / IDCW fund already held (CAS import) keeps getting its NAV."""
    regular = add_master(db_session, "MF", "122640", name="PPFAS Regular", data_source="CAS")
    result = JobResult()
    fund = MasterSyncService.save_fund(
        db_session, index_of(db_session),
        scheme("122640", "Parag Parikh Flexi Cap Fund - Regular Plan - Growth", isin_growth="INF879O01019"),
        result, NOW,
    )
    assert fund.id == regular.id
    assert (fund.name, fund.plan_type, fund.data_source) == ("Parag Parikh Flexi Cap Fund - Regular Plan - Growth", "REGULAR", "AMFI")
    assert (result.masters_created, result.masters_updated) == (0, 1)


def test_private_fund_becomes_the_shared_one(db_session, seed):
    private = add_master(db_session, "MF", "MYPPFAS", user_id=1, name="My PPFAS", isin="INF879O01027")
    fund = MasterSyncService.save_fund(db_session, index_of(db_session), scheme(), JobResult(), NOW)
    assert fund.id == private.id
    assert (fund.user_id, fund.code, fund.name) == (None, "122639", "Parag Parikh Flexi Cap Fund - Direct Plan - Growth")


def test_unchanged_fund_is_not_counted(db_session, seed):
    index = index_of(db_session)
    MasterSyncService.save_fund(db_session, index, scheme(), JobResult(), NOW)
    result = JobResult()
    MasterSyncService.save_fund(db_session, index, scheme(), result, NOW)
    assert (result.masters_created, result.masters_updated) == (0, 0)


def test_etf_traded_on_an_exchange_is_not_added_as_a_fund(db_session, seed):
    add_master(db_session, "STOCK", "NIFTYBEES", isin="INF204KB14I2")
    etf_scheme = scheme("102885", "Nippon India ETF Nifty 50 - Direct Plan - Growth", isin_growth="INF204KB14I2")
    assert MasterSyncService.save_fund(db_session, index_of(db_session), etf_scheme, JobResult(), NOW) is None


def test_long_values_are_cut_to_their_columns():
    values = MasterSyncService.fund_values(scheme(name="F" * 300 + " - Direct Plan - Growth", amc_name="A" * 200, category="C" * 150))
    assert (len(values["name"]), len(values["amc_name"]), len(values["category"])) == (250, 150, 100)


# -----------------------------
# Stocks
# -----------------------------
def save_stock(db_session, index, source, result=None, **values):
    return MasterSyncService.save_stock(db_session, index, source, result or JobResult(), NOW, **values)


def test_stock_of_the_nse_list(db_session, seed):
    index = index_of(db_session)
    stock = save_stock(
        db_session, index, "NSE", isin="ine467b01029", symbol="tcs", series="eq",
        name="Tata Consultancy Services Limited", official_name=True, sector="Information Technology",
    )
    assert (stock.investment_type, stock.code, stock.name, stock.isin) == ("STOCK", "TCS", "Tata Consultancy Services Limited", "INE467B01029")
    assert (stock.nse_symbol, stock.nse_series, stock.bse_code, stock.exchange) == ("TCS", "EQ", None, "NSE")
    assert (stock.data_source, stock.sector, stock.user_id) == ("NSE", "Information Technology", None)


def test_stock_on_both_exchanges_is_one_master(db_session, seed):
    index = index_of(db_session)
    nse = save_stock(db_session, index, "NSE", isin="INE467B01029", symbol="TCS", series="EQ", name="Tata Consultancy Services Limited", official_name=True)
    bse = save_stock(db_session, index, "BSE", isin="INE467B01029", symbol="532540", series="A", name="TATA CONSULTANCY SERVICES LTD.")

    assert bse.id == nse.id
    # NSE keeps the code, name, source and exchange
    assert (bse.code, bse.name, bse.data_source, bse.exchange) == ("TCS", "Tata Consultancy Services Limited", "NSE", "NSE")
    assert (bse.bse_code, bse.bse_group) == ("532540", "A")


def test_bse_only_stock(db_session, seed):
    stock = save_stock(db_session, index_of(db_session), "BSE", isin="INE123X01010", symbol="512345", series="X", name="BSE ONLY LTD.")
    assert (stock.code, stock.name, stock.data_source, stock.exchange) == ("512345", "BSE ONLY LTD.", "BSE", "BSE")


def test_bse_stock_listed_on_nse_later(db_session, seed):
    index = index_of(db_session)
    stock = save_stock(db_session, index, "BSE", isin="INE123X01010", symbol="512345", series="X", name="BSE ONLY LTD.")
    later = save_stock(db_session, index, "NSE", isin="INE123X01010", symbol="NOWNSE", series="EQ", name="NOW ON NSE LTD")
    assert later.id == stock.id
    # the exchange chosen stays while the stock is listed there
    assert (later.code, later.data_source, later.name, later.exchange) == ("NOWNSE", "NSE", "NOW ON NSE LTD", "BSE")


def test_exchange_of_the_price_is_kept_when_listed_there(db_session, seed):
    stock = add_master(db_session, "STOCK", "TCS", data_source="NSE", nse_symbol="TCS", bse_code="532540", isin="INE467B01029", exchange="BSE")
    save_stock(db_session, index_of(db_session), "NSE", isin="INE467B01029", symbol="TCS", series="EQ")
    assert stock.exchange == "BSE"


def test_exchange_not_listed_on_is_corrected(db_session, seed):
    stock = add_master(db_session, "STOCK", "TCS", data_source="CAS", isin="INE467B01029", exchange="BSE")
    save_stock(db_session, index_of(db_session), "NSE", isin="INE467B01029", symbol="TCS", series="EQ")
    assert stock.exchange == "NSE"


def test_bhavcopy_name_only_the_first_time(db_session, seed):
    index = index_of(db_session)
    stock = save_stock(db_session, index, "NSE", isin="INE467B01029", symbol="TCS", series="EQ", name="Tata Consultancy Services Limited", official_name=True)
    save_stock(db_session, index, "NSE", isin="INE467B01029", symbol="TCS", series="EQ", name="TATA CONSULTANCY SERV LT")
    assert stock.name == "Tata Consultancy Services Limited"


def test_cas_stock_takes_the_list_details(db_session, seed):
    cas = add_master(db_session, "STOCK", "INE467B01029", name="TCS LTD", isin="INE467B01029", data_source="CAS")
    stock = save_stock(db_session, index_of(db_session), "NSE", isin="INE467B01029", symbol="TCS", series="EQ", name="TATA CONSULTANCY SERV LT")
    assert stock.id == cas.id
    assert (stock.code, stock.name, stock.data_source) == ("TCS", "TATA CONSULTANCY SERV LT", "NSE")


def test_stock_without_a_name_is_named_after_its_code(db_session, seed):
    stock = save_stock(db_session, index_of(db_session), "NSE", isin="INE555N01011", symbol="NEWCO", series="EQ")
    assert stock.name == "NEWCO"


def test_etf_fund_becomes_a_stock(db_session, seed):
    """Traded on an exchange: priced from the exchange (the fund master is converted)."""
    etf = add_master(db_session, "MF", "102885", isin="INF204KB14I2", data_source="CAS", amc_name="Nippon")
    stock = save_stock(db_session, index_of(db_session), "NSE", isin="INF204KB14I2", symbol="NIFTYBEES", series="EQ", name="Nippon India ETF Nifty 50 BeES", official_name=True)
    assert stock.id == etf.id
    assert (stock.investment_type, stock.code, stock.category, stock.exchange) == ("STOCK", "NIFTYBEES", "ETF", "NSE")


def test_new_etf_gets_the_etf_category(db_session, seed):
    stock = save_stock(db_session, index_of(db_session), "NSE", isin="INF204KB14I2", symbol="NIFTYBEES", series="EQ")
    assert stock.category == "ETF"


def test_row_without_isin_updates_a_known_stock_only(db_session, seed):
    index = index_of(db_session)
    assert save_stock(db_session, index, "NSE", symbol="UNKNOWN", series="EQ", create=False) is None
    known = add_master(db_session, "STOCK", "TCS", nse_symbol="TCS", data_source="NSE", isin="INE467B01029")
    index = index_of(db_session)
    assert save_stock(db_session, index, "NSE", symbol="TCS", series="EQ", create=False).id == known.id


# -----------------------------
# Seen / deactivation
# -----------------------------
def test_seen_again_after_deactivation_by_the_sync(db_session, seed):
    master = add_master(db_session, "MF", "122639", is_active=False, missing_since=date(2025, 5, 1))
    MasterSyncService.mark_seen(master, NOW)
    assert (master.is_active, master.missing_since, master.last_synced_at) == (True, None, NOW)


def test_deactivated_by_an_admin_stays_inactive(db_session, seed):
    master = add_master(db_session, "MF", "122639", is_active=False)
    MasterSyncService.mark_seen(master, NOW)
    assert master.is_active is False


def amfi_fund(db_session, code, **values):
    return add_master(db_session, "MF", code, data_source="AMFI", amfi_code=code, **values)


def test_missing_funds_are_set_inactive_after_a_week(db_session, seed):
    seen = amfi_fund(db_session, "1")
    new_missing = amfi_fund(db_session, "2")
    long_missing = amfi_fund(db_session, "3", missing_since=TODAY - timedelta(days=7))
    recent_missing = amfi_fund(db_session, "4", missing_since=TODAY - timedelta(days=6))
    cas = add_master(db_session, "MF", "5", data_source="CAS")
    private = add_master(db_session, "MF", "6", data_source="AMFI", user_id=1)

    result = JobResult()
    MasterSyncService.deactivate_missing_funds(db_session, {seen.id}, TODAY, 5000, result)

    assert result.masters_deactivated == 1
    assert (seen.missing_since, seen.is_active) == (None, True)
    assert (new_missing.missing_since, new_missing.is_active) == (TODAY, True)
    assert long_missing.is_active is False
    assert recent_missing.is_active is True
    assert (cas.missing_since, private.missing_since) == (None, None)


def test_funds_are_not_deactivated_from_a_cut_list(db_session, seed):
    fund = amfi_fund(db_session, "1", missing_since=TODAY - timedelta(days=30))
    result = JobResult()
    MasterSyncService.deactivate_missing_funds(db_session, set(), TODAY, 999, result)
    assert fund.is_active is True
    assert result.warnings[0]["type"] == "DEACTIVATION_SKIPPED"
    assert result.failed == 0


def test_stocks_not_seen_for_a_month_are_set_inactive(db_session, seed):
    recent = add_master(db_session, "STOCK", "A", data_source="NSE", last_synced_at=datetime(2025, 6, 1, tzinfo=timezone.utc))
    old = add_master(db_session, "STOCK", "B", data_source="BSE", last_synced_at=datetime(2025, 5, 1, tzinfo=timezone.utc))
    never = add_master(db_session, "STOCK", "C", data_source="NSE")
    cas = add_master(db_session, "STOCK", "D", data_source="CAS")

    result = JobResult()
    MasterSyncService.deactivate_missing_stocks(db_session, TODAY, result)

    assert result.masters_deactivated == 2
    assert recent.is_active is True
    assert (old.is_active, old.missing_since) == (False, date(2025, 5, 2))
    assert (never.is_active, never.missing_since) == (False, TODAY - timedelta(days=30))
    assert cas.is_active is True


def test_conflicting_private_duplicate_keeps_its_identifiers(db_session, seed):
    """Only shared masters clash on the identifiers - a private copy keeps them."""
    survivor = add_master(db_session, "STOCK", "TCS", data_source="NSE", nse_symbol="TCS", isin="INE467B01029")
    private = add_master(db_session, "STOCK", "TCS", user_id=1, nse_symbol="TCS", bse_code="532540", isin="INE467B01029")
    account = add_account(db_session)
    add_holding(db_session, survivor, account)
    add_holding(db_session, private, account)

    result = JobResult()
    save_stock(db_session, index_of(db_session), "NSE", result, isin="INE467B01029", symbol="TCS", series="EQ")
    db_session.commit()

    assert result.conflicts == 1
    assert (private.nse_symbol, private.bse_code, private.user_id) == ("TCS", "532540", 1)
