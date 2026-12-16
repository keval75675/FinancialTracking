"""
CAS import (InvestmentImportService.import_data): the statement
transactions (price from the NAV, account / investment of each
transaction, no duplicates), holdings missing from the statement (only
mutual funds / stocks are closed - gold, saving schemes ... are never in
a statement) and the private investments of other users (never matched).
"""
import uuid
from datetime import date, datetime
from decimal import Decimal

import pytest

from app.imports.investment_import_service import InvestmentImportService
from app.models.investment_account import InvestmentAccount
from app.models.investment_holding import InvestmentHolding
from app.models.investment_master import InvestmentMaster
from app.models.investment_transaction import InvestmentTransaction
from app.schemas.investment_import_request import InvestmentImportRequest

D = Decimal
FOLIO = "FOLIO-123"


# -----------------------------
# Helpers / fixtures
# -----------------------------
def fund_holding(**overrides):
    return {
        "statement_account_id": FOLIO,
        "isin": "INF879O01027",
        "investment_type": "MF",
        "scheme_name": "Parag Parikh Flexi Cap Fund",
        "amc_name": "PPFAS",
        "units": 100.5,
        "nav": 50,
        "current_price": 60,
        "current_value": 6030,
        "amfi_code": "122639",
        **overrides,
    }


def fund_transaction(**overrides):
    return {
        "isin": "INF879O01027",
        "investment_type": "MF",
        "scheme_name": "Parag Parikh Flexi Cap Fund",
        "transaction_date": "2024-01-10",
        "transaction_type": "SIP",
        "amount": 4999.75,
        "units": 99.995,
        "nav": 50.0,
        "balance_units": 100.5,
        **overrides,
    }


def request(mapping, holdings=None, transactions=None):
    return InvestmentImportRequest(
        source="CAMS",
        account_mappings=[mapping],
        holdings=holdings if holdings is not None else [fund_holding()],
        transactions=transactions or [],
    )


def new_account_mapping():
    return {
        "statement_account_id": FOLIO,
        "statement_account_name": "PPFAS Folio",
        "statement_account_type": "MF",
        "create_new": True,
        "new_account_name": "PPFAS Folio",
    }


def add_holding(db_session, account_id, investment_type, name, units="10", user_id=1, investment_user_id=1):
    investment = InvestmentMaster(id=uuid.uuid4(), investment_type=investment_type, code=name[:8], name=name, user_id=investment_user_id)
    db_session.add(investment)
    db_session.flush()
    holding = InvestmentHolding(
        id=uuid.uuid4(),
        investment_account_id=account_id,
        investment_id=investment.id,
        holding_type="CURRENT",
        units=D(units),
        average_price=D("100"),
        current_price=D("120"),
        invested_amount=D(units) * 100,
        current_value=D(units) * 120,
        last_updated=datetime(2025, 1, 1),
        user_id=user_id,
    )
    db_session.add(holding)
    db_session.commit()
    return holding


@pytest.fixture()
def folio_account(seed, db_session):
    account = InvestmentAccount(id=uuid.uuid4(), name="MF Folios", account_type="MF", user_id=1)
    db_session.add(account)
    db_session.commit()
    return account


# -----------------------------
# Transactions
# -----------------------------
def test_transactions_are_imported_with_the_nav_as_price(db_session, seed):
    result = InvestmentImportService.import_data(
        db_session,
        1,
        request(new_account_mapping(), transactions=[fund_transaction()]),
    )

    assert result["transactions_imported"] == 1
    row = db_session.query(InvestmentTransaction).one()
    assert (row.transaction_date, row.transaction_type) == (date(2024, 1, 10), "SIP")
    assert (row.units, row.price, row.amount, row.balance_units) == (D("99.995000"), D("50.000000"), D("4999.75"), D("100.500000"))
    # account of the holding of the same fund, investment created by the import
    holding = db_session.query(InvestmentHolding).one()
    assert (row.investment_account_id, row.investment_id) == (holding.investment_account_id, holding.investment_id)
    assert row.investment_holding_id is None


def test_transaction_with_its_statement_account(db_session, seed):
    result = InvestmentImportService.import_data(
        db_session,
        1,
        request(new_account_mapping(), transactions=[fund_transaction(statement_account_id=FOLIO, transaction_date="10-Jan-2024")]),
    )
    assert result["transactions_imported"] == 1
    assert db_session.query(InvestmentTransaction).one().transaction_date == date(2024, 1, 10)


def test_transactions_are_not_imported_twice(db_session, seed):
    InvestmentImportService.import_data(db_session, 1, request(new_account_mapping(), transactions=[fund_transaction()]))

    account = db_session.query(InvestmentAccount).filter(InvestmentAccount.name == "PPFAS Folio").one()
    mapping = {**new_account_mapping(), "create_new": False, "mapped_account_id": str(account.id)}
    result = InvestmentImportService.import_data(
        db_session,
        1,
        request(mapping, transactions=[fund_transaction(), fund_transaction(transaction_date="2024-02-10")]),
    )

    assert result["transactions_imported"] == 1
    assert db_session.query(InvestmentTransaction).count() == 2


def test_transaction_of_a_fund_outside_the_import_is_skipped(db_session, seed):
    result = InvestmentImportService.import_data(
        db_session,
        1,
        request(
            new_account_mapping(),
            transactions=[fund_transaction(isin="INF000000000", scheme_name="Some other fund")],
        ),
    )
    assert result["transactions_imported"] == 0
    assert db_session.query(InvestmentTransaction).count() == 0


# -----------------------------
# Holdings missing from the statement
# -----------------------------
def test_only_funds_and_stocks_missing_from_the_statement_are_closed(db_session, folio_account):
    sold_fund = add_holding(db_session, folio_account.id, "MF", "Sold fund")
    gold = add_holding(db_session, folio_account.id, "GOLD", "24K Coins")
    ssy = add_holding(db_session, folio_account.id, "SSY", "SSY - Aanya", units="1")
    mapping = {**new_account_mapping(), "create_new": False, "mapped_account_id": str(folio_account.id)}

    result = InvestmentImportService.import_data(db_session, 1, request(mapping))

    assert result["holdings_closed"] == 1
    db_session.expire_all()
    assert db_session.get(InvestmentHolding, sold_fund.id).units == D("0")
    # manual holdings kept as they are
    assert db_session.get(InvestmentHolding, gold.id).units == D("10")
    assert db_session.get(InvestmentHolding, ssy.id).current_value == D("120")


# -----------------------------
# Investments of other users
# -----------------------------
def test_private_investment_of_another_user_is_never_matched(db_session, seed):
    other = InvestmentMaster(
        id=uuid.uuid4(),
        investment_type="MF",
        code="122639",
        name="Parag Parikh Flexi Cap Fund",
        isin="INF879O01027",
        user_id=2,
    )
    db_session.add(other)
    db_session.commit()

    result = InvestmentImportService.import_data(db_session, 1, request(new_account_mapping()))

    assert result["investments_created"] == 1
    holding = db_session.query(InvestmentHolding).one()
    created = db_session.get(InvestmentMaster, holding.investment_id)
    # a shared investment, not the other user's one
    assert created.id != other.id
    assert created.user_id is None


def test_own_and_shared_investments_are_matched(db_session, seed):
    shared = InvestmentMaster(
        id=uuid.uuid4(),
        investment_type="MF",
        code="122639",
        name="Parag Parikh Flexi Cap Fund",
        isin="INF879O01027",
    )
    db_session.add(shared)
    db_session.commit()

    result = InvestmentImportService.import_data(db_session, 1, request(new_account_mapping()))

    assert result["investments_created"] == 0
    assert db_session.query(InvestmentHolding).one().investment_id == shared.id


# -----------------------------
# Matching / creating the investments (market data identifiers)
# -----------------------------
from app.schemas.investment_import_request import HoldingImportRequest  # noqa: E402
from app.schemas.investment_import import (  # noqa: E402
    ImportedHolding,
    ImportedInvestmentAccount,
    ImportedInvestor,
    InvestmentImportPreview,
    ImportAnalysis,
)


def stock_holding(symbol, name, isin=None, **overrides):
    return HoldingImportRequest(
        statement_account_id="1201060000123456",
        investment_type="STOCK",
        scheme_name=name,
        isin=isin,
        exchange="NSE",
        symbol=symbol,
        remarks=symbol,
        units=10,
        nav=100,
        current_price=120,
        current_value=1200,
        **overrides,
    )


def add_master(db_session, investment_type, code, name, user_id=None, **values):
    master = InvestmentMaster(id=uuid.uuid4(), investment_type=investment_type, code=code, name=name, user_id=user_id, **values)
    db_session.add(master)
    db_session.commit()
    return master


def test_stocks_of_the_same_exchange_are_not_mixed_up(db_session, seed):
    """
    Regression: the symbol lookup was keyed by the exchange only - the
    second stock of an exchange got the master of the first one.
    """
    result = InvestmentImportService.create_or_get_investments(
        db_session,
        [stock_holding("TCS", "Tata Consultancy Services"), stock_holding("INFY", "Infosys")],
        user_id=1,
    )

    assert result["created"] == 2
    names = {key: master.name for key, master in result["investments"].items()}
    assert names == {
        "TATA CONSULTANCY SERVICES": "Tata Consultancy Services",
        "INFOSYS": "Infosys",
    }


@pytest.mark.parametrize(
    "values",
    [
        {"nse_symbol": "INFY"},
        {"bse_code": "500209"},
    ],
)
def test_stock_is_matched_by_its_nse_symbol_or_bse_code(db_session, seed, values):
    symbol = values.get("nse_symbol") or values.get("bse_code")
    master = add_master(db_session, "STOCK", "INE009A01021", "Infosys Limited", exchange="NSE", data_source="NSE", **values)

    result = InvestmentImportService.create_or_get_investments(
        db_session,
        [stock_holding(symbol, "INFOSYS LTD")],
        user_id=1,
    )

    assert result["created"] == 0
    assert result["investments"]["INFOSYS LTD"].id == master.id


def test_stock_is_matched_by_the_symbol_stored_as_its_code(db_session, seed):
    """Stocks created by an earlier CAS import have their symbol as code."""
    master = add_master(db_session, "STOCK", "TCS", "Tata Consultancy Services", exchange="NSE", data_source="CAS")

    result = InvestmentImportService.create_or_get_investments(
        db_session,
        [stock_holding("tcs", "TCS LTD")],
        user_id=1,
    )

    assert result["created"] == 0
    assert result["investments"]["TCS LTD"].id == master.id


def test_isin_wins_over_the_symbol(db_session, seed):
    by_isin = add_master(db_session, "STOCK", "INE467B01029", "Tata Consultancy Services", isin="INE467B01029", exchange="NSE")
    add_master(db_session, "STOCK", "INFY", "Infosys", exchange="NSE", nse_symbol="INFY")

    result = InvestmentImportService.create_or_get_investments(
        db_session,
        [stock_holding("INFY", "Some name", isin="ine467b01029")],
        user_id=1,
    )

    assert result["investments"]["INE467B01029"].id == by_isin.id


def test_fund_is_matched_by_its_amfi_code_column(db_session, seed):
    """A master whose code is not the AMFI code (e.g. created by hand) is still found."""
    master = add_master(db_session, "MF", "PPFAS-FLEXI", "PPFAS Flexi Cap", amfi_code="122639", amc_name="PPFAS")

    result = InvestmentImportService.create_or_get_investments(
        db_session,
        [HoldingImportRequest(**fund_holding(isin=None, scheme_name="Other name"))],
        user_id=1,
    )

    assert result["created"] == 0
    assert result["investments"]["122639"].id == master.id


def test_created_fund_is_shared_from_cas_with_its_amfi_code(db_session, seed):
    result = InvestmentImportService.create_or_get_investments(
        db_session,
        [HoldingImportRequest(**fund_holding())],
        user_id=1,
    )

    master = result["investments"]["INF879O01027"]
    assert result["created"] == 1
    assert master.user_id is None
    assert master.data_source == "CAS"
    assert master.code == "122639"
    assert master.amfi_code == "122639"
    assert master.last_price is None


def test_amfi_code_of_a_created_fund_may_come_from_the_remarks(db_session, seed):
    """Folio schemes carry the AMFI code (or the RTA code) in the remarks."""
    result = InvestmentImportService.create_or_get_investments(
        db_session,
        [
            HoldingImportRequest(**fund_holding(amfi_code=None, remarks="118989", isin="INF200K01RJ1", scheme_name="SBI Bluechip")),
            HoldingImportRequest(**fund_holding(amfi_code=None, remarks="P8042", isin="INF109K01Z48", scheme_name="ICICI Fund")),
        ],
        user_id=1,
    )

    assert result["investments"]["INF200K01RJ1"].amfi_code == "118989"
    rta = result["investments"]["INF109K01Z48"]
    assert rta.code == "P8042"
    assert rta.amfi_code is None


def test_created_stock_has_no_amfi_code(db_session, seed):
    result = InvestmentImportService.create_or_get_investments(
        db_session,
        [stock_holding("500325", "Reliance Industries", isin="INE002A01018")],
        user_id=1,
    )

    master = result["investments"]["INE002A01018"]
    assert master.code == "500325"
    assert master.amfi_code is None
    assert master.data_source == "CAS"


def test_symbol_is_the_code_when_the_remarks_are_empty(db_session, seed):
    holding = HoldingImportRequest(
        **{**stock_holding("HDFCBANK", "HDFC Bank").model_dump(), "remarks": None}
    )
    result = InvestmentImportService.create_or_get_investments(db_session, [holding], user_id=1)

    assert result["investments"]["HDFC BANK"].code == "HDFCBANK"


def test_holding_without_any_identifier_is_refused(db_session, seed):
    """Regression: the master was inserted without a code (NOT NULL error)."""
    holding = HoldingImportRequest(
        **{**stock_holding(None, "Unknown Ltd").model_dump(), "remarks": None}
    )
    with pytest.raises(ValueError, match="Unknown Ltd: no ISIN, AMFI code or symbol to identify it."):
        InvestmentImportService.create_or_get_investments(db_session, [holding], user_id=1)


# -----------------------------
# Preview analysis - holdings already there
# -----------------------------
def preview_with(accounts, holdings):
    return InvestmentImportPreview(
        source="NSDL",
        investor=ImportedInvestor(name="Me"),
        accounts=accounts,
        holdings=holdings,
        analysis=ImportAnalysis(),
    )


@pytest.mark.parametrize("broker", ["ZERODHA BROKING LIMITED", "ICICI SECURITIES LIMITED"])
def test_existing_stock_holdings_are_counted_for_any_broker(db_session, seed, broker):
    """Regression: only a demat account named "ZERODHA BROKING LIMITED" was checked."""
    account = InvestmentAccount(id=uuid.uuid4(), name=broker, account_type="STOCK", user_id=1)
    db_session.add(account)
    db_session.commit()
    holding = add_holding(db_session, account.id, "STOCK", "Infosys Limited")
    holding.investment.isin = "INE009A01021"
    db_session.commit()

    preview = preview_with(
        [ImportedInvestmentAccount(statement_account_id="1201060000123456", account_name=broker, account_type="STOCK")],
        [ImportedHolding(statement_account_id="1201060000123456", isin="INE009A01021", investment_type="STOCK", scheme_name="INFOSYS LTD")],
    )

    analysis = InvestmentImportService.analyze(db_session, preview, 1)

    assert analysis.existing_holdings == 1
    assert analysis.new_holdings == 0


def test_holding_of_another_account_is_not_counted(db_session, seed):
    account = InvestmentAccount(id=uuid.uuid4(), name="ICICI SECURITIES LIMITED", account_type="STOCK", user_id=1)
    db_session.add(account)
    db_session.commit()
    holding = add_holding(db_session, account.id, "STOCK", "Infosys Limited")
    holding.investment.isin = "INE009A01021"
    db_session.commit()

    preview = preview_with(
        [ImportedInvestmentAccount(statement_account_id="1201", account_name="ZERODHA BROKING LIMITED", account_type="STOCK")],
        [ImportedHolding(statement_account_id="1201", isin="INE009A01021", investment_type="STOCK", scheme_name="INFOSYS LTD")],
    )

    assert InvestmentImportService.analyze(db_session, preview, 1).existing_holdings == 0


def test_existing_fund_holdings_of_the_folios_are_counted(db_session, folio_account):
    folio_account.name = "Mutual Fund Folios"
    db_session.commit()
    holding = add_holding(db_session, folio_account.id, "MF", "Parag Parikh Flexi Cap Fund")
    holding.investment.isin = "INF879O01027"
    db_session.commit()

    preview = preview_with(
        [ImportedInvestmentAccount(statement_account_id="Mutual Fund Folios", account_name="Mutual Fund Folios", account_type="MF")],
        [ImportedHolding(statement_account_id="Mutual Fund Folios", isin="INF879O01027", investment_type="MF", scheme_name="Parag Parikh Flexi Cap Fund")],
    )

    assert InvestmentImportService.analyze(db_session, preview, 1).existing_holdings == 1


# -----------------------------
# Fund / stock prices of the statement (market data)
# -----------------------------
from app.models.market_data import InvestmentPriceHistory  # noqa: E402

STATEMENT_TO = date(2025, 3, 31)


def statement(mapping=None, holdings=None, statement_to=STATEMENT_TO):
    req = request(mapping or new_account_mapping(), holdings=holdings)
    req.statement_to = statement_to
    return req


def imported_fund(db_session):
    return db_session.query(InvestmentMaster).filter_by(isin="INF879O01027").one()


def test_fund_holding_keeps_no_price(db_session, seed):
    InvestmentImportService.import_data(db_session, 1, statement())

    holding = db_session.query(InvestmentHolding).one()
    assert (holding.units, holding.average_price, holding.invested_amount) == (D("100.500000"), D("50.0000"), D("5025.00"))
    assert (holding.current_price, holding.current_value, holding.profit_loss, holding.profit_percentage) == (None, None, None, None)


def test_statement_nav_is_the_price_of_the_master(db_session, seed):
    InvestmentImportService.import_data(db_session, 1, statement())

    fund = imported_fund(db_session)
    assert (fund.last_price, fund.last_price_date, fund.price_source) == (D("60"), STATEMENT_TO, "CAS")
    price = db_session.query(InvestmentPriceHistory).one()
    assert (price.market, price.price_date, price.close, price.source) == ("NAV", STATEMENT_TO, D("60"), "CAS")


def test_market_data_nav_of_the_day_is_kept(db_session, seed):
    fund = InvestmentMaster(
        id=uuid.uuid4(), investment_type="MF", code="122639", amfi_code="122639", name="PPFAS",
        isin="INF879O01027", data_source="AMFI",
        last_price=D("61.5"), last_price_date=STATEMENT_TO, price_source="AMFI",
    )
    db_session.add(fund)
    db_session.add(InvestmentPriceHistory(investment_id=fund.id, market="NAV", price_date=STATEMENT_TO, close=D("61.5"), source="AMFI"))
    db_session.commit()

    InvestmentImportService.import_data(db_session, 1, statement())

    db_session.expire_all()
    assert (fund.last_price, fund.price_source) == (D("61.5"), "AMFI")
    assert db_session.query(InvestmentPriceHistory).one().source == "AMFI"


def test_older_statement_does_not_move_the_latest_price(db_session, seed):
    fund = InvestmentMaster(
        id=uuid.uuid4(), investment_type="MF", code="122639", name="PPFAS", isin="INF879O01027",
        last_price=D("85"), last_price_date=date(2025, 6, 13), price_source="AMFI",
    )
    db_session.add(fund)
    db_session.add(InvestmentPriceHistory(investment_id=fund.id, market="NAV", price_date=date(2025, 6, 13), close=D("85"), source="AMFI"))
    db_session.commit()

    InvestmentImportService.import_data(db_session, 1, statement())

    db_session.expire_all()
    assert (fund.last_price, fund.last_price_date) == (D("85"), date(2025, 6, 13))
    # its NAV is kept in the history
    assert db_session.query(InvestmentPriceHistory).filter_by(price_date=STATEMENT_TO).one().source == "CAS"


def test_statement_without_its_date_records_no_price(db_session, seed):
    InvestmentImportService.import_data(db_session, 1, statement(statement_to=None))
    assert db_session.query(InvestmentPriceHistory).count() == 0
    assert imported_fund(db_session).last_price is None


def test_stock_price_of_the_statement_on_its_exchange(db_session, seed):
    account_mapping = {
        "statement_account_id": "1201060000123456",
        "statement_account_name": "ZERODHA BROKING LIMITED",
        "statement_account_type": "STOCK",
        "create_new": True,
        "new_account_name": "Zerodha",
    }
    holding = {**stock_holding("TCS", "Tata Consultancy Services", isin="INE467B01029").model_dump(), "current_price": 3400}

    InvestmentImportService.import_data(db_session, 1, statement(account_mapping, holdings=[holding]))

    stock = db_session.query(InvestmentMaster).filter_by(isin="INE467B01029").one()
    assert (stock.last_price, stock.price_source) == (D("3400"), "CAS")
    assert db_session.query(InvestmentPriceHistory).one().market == "NSE"


def test_closed_fund_holding_has_nothing_invested(db_session, folio_account):
    sold_fund = add_holding(db_session, folio_account.id, "MF", "Sold fund")
    mapping = {**new_account_mapping(), "create_new": False, "mapped_account_id": str(folio_account.id)}

    InvestmentImportService.import_data(db_session, 1, statement(mapping))

    db_session.expire_all()
    closed = db_session.get(InvestmentHolding, sold_fund.id)
    assert (closed.units, closed.invested_amount) == (D("0"), D("0"))
    assert (closed.current_price, closed.current_value, closed.profit_loss) == (None, None, None)


@pytest.mark.parametrize("price", [None, 0])
def test_no_statement_price_recorded_without_a_price(db_session, seed, price):
    master = InvestmentMaster(id=uuid.uuid4(), investment_type="MF", code="X", name="X")
    db_session.add(master)
    db_session.commit()
    assert InvestmentImportService.record_statement_price(db_session, master, STATEMENT_TO, price) is False
