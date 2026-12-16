"""
Runs database/provident_fund.sql (and its rollback) against a real
PostgreSQL database and checks the schema it creates: tables, indexes,
defaults, constraints, cascades and the official interest rates.

Skipped unless TEST_POSTGRES_URL is set, e.g.

    TEST_POSTGRES_URL=postgresql://postgres:postgres@localhost:5432/finance_test pytest

Every test works in its own temporary schema (dropped afterwards), so the
database may be shared - existing tables are never touched.

Constraints are checked with plain SQL; the ORM models and the API are
checked against the schema the script creates.
"""
import os
import uuid
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

from app.database import Base
from app.models.models import Transaction
from app.models.provident_fund import (
    ProvidentFund,
    ProvidentFundEntry,
    ProvidentFundInterestRate,
)
from app.services.investment_account_service import InvestmentAccountService

POSTGRES_URL = os.getenv("TEST_POSTGRES_URL")

pytestmark = pytest.mark.skipif(
    not POSTGRES_URL,
    reason="TEST_POSTGRES_URL not set - PostgreSQL script tests skipped",
)

DATABASE_DIR = Path(__file__).resolve().parent.parent / "database"
SCRIPT = DATABASE_DIR / "provident_fund.sql"
ROLLBACK = DATABASE_DIR / "provident_fund_rollback.sql"

NEW_TABLES = (
    "provident_fund_accounts",
    "provident_fund_entries",
    "provident_fund_interest_rates",
)
NEW_INDEXES = {
    "ix_provident_fund_accounts_user_id",
    "ix_provident_fund_accounts_investment_account_id",
    "ux_provident_fund_accounts_user_name",
    "ux_provident_fund_accounts_number",
    "ix_provident_fund_entries_fund_date",
    "ix_provident_fund_entries_user_date",
    "ux_provident_fund_entries_opening",
    "ux_provident_fund_entries_interest_fy",
    "ux_provident_fund_entries_transaction",
    "ux_provident_fund_interest_rates_period",
}
OFFICIAL_RATES = {"EPF": 13, "PPF": 10}


def run_sql_file(engine, path):
    """Runs a script as psql would - it manages its own transaction."""
    connection = engine.raw_connection()
    try:
        connection.autocommit = True
        with connection.cursor() as cursor:
            cursor.execute(path.read_text(encoding="utf-8"))
    finally:
        connection.close()


@pytest.fixture()
def engine():
    """
    Overrides the SQLite engine of conftest: a temporary PostgreSQL schema
    holding the tables that exist BEFORE this feature, then the script.
    """
    schema = f"provident_fund_test_{uuid.uuid4().hex[:12]}"
    admin = create_engine(POSTGRES_URL)
    with admin.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))

    engine = create_engine(
        POSTGRES_URL,
        connect_args={"options": f"-csearch_path={schema}"},
    )
    try:
        existing = [t for name, t in Base.metadata.tables.items() if name not in NEW_TABLES]
        Base.metadata.create_all(engine, tables=existing)
        run_sql_file(engine, SCRIPT)
        yield engine
    finally:
        engine.dispose()
        with admin.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        admin.dispose()


@pytest.fixture()
def seed(seed, db_session):
    """
    conftest seed, with its session released: it is left idle in a
    transaction, whose locks would make the rollback script (DROP TABLE of
    tables referencing users / investment_accounts / transactions) wait.
    """
    db_session.close()
    return seed


def index_names(engine):
    with engine.connect() as connection:
        return set(
            connection.execute(
                text("SELECT indexname FROM pg_indexes WHERE schemaname = current_schema()")
            ).scalars()
        )


def count(engine, sql, **params):
    with engine.connect() as connection:
        return connection.execute(text(sql), params).scalar()


# -----------------------------
# Inserts (plain SQL)
# -----------------------------
def insert_fund(engine, seed, **values):
    row = {
        "investment_account_id": seed["account_id"],
        "scheme_type": "PPF",
        "name": "SBI PPF",
        "opening_date": date(2020, 6, 10),
        "user_id": 1,
        **values,
    }
    columns = ", ".join(row)
    params = ", ".join(f":{key}" for key in row)
    with engine.begin() as connection:
        return connection.execute(
            text(f"INSERT INTO provident_fund_accounts ({columns}) VALUES ({params}) RETURNING id"),
            row,
        ).scalar()


def insert_entry(engine, fund_id, **values):
    row = {
        "provident_fund_id": fund_id,
        "entry_date": date(2025, 4, 5),
        "amount": Decimal("10000"),
        "user_id": 1,
        **values,
    }
    columns = ", ".join(row)
    params = ", ".join(f":{key}" for key in row)
    with engine.begin() as connection:
        return connection.execute(
            text(f"INSERT INTO provident_fund_entries ({columns}) VALUES ({params}) RETURNING id"),
            row,
        ).scalar()


def insert_rate(engine, **values):
    row = {
        "scheme_type": "PPF",
        "effective_from": date(2026, 4, 1),
        "interest_rate": Decimal("7.1"),
        "user_id": None,
        **values,
    }
    columns = ", ".join(row)
    params = ", ".join(f":{key}" for key in row)
    with engine.begin() as connection:
        return connection.execute(
            text(f"INSERT INTO provident_fund_interest_rates ({columns}) VALUES ({params}) RETURNING id"),
            row,
        ).scalar()


def insert_transaction(engine, amount="-5000"):
    with engine.begin() as connection:
        return connection.execute(
            text(
                "INSERT INTO transactions (txn_date, description, amount, account_id, user_id) "
                "VALUES ('2025-04-05', 'PPF DEPOSIT', :amount, 1, 1) RETURNING id"
            ),
            {"amount": Decimal(amount)},
        ).scalar()


# -----------------------------
# Script
# -----------------------------
def test_script_creates_tables_and_indexes(engine):
    assert set(NEW_TABLES) <= set(inspect(engine).get_table_names())
    assert NEW_INDEXES <= index_names(engine)


def test_script_can_run_twice(engine):
    run_sql_file(engine, SCRIPT)
    assert NEW_INDEXES <= index_names(engine)
    # official rates are not added twice
    for scheme, expected in OFFICIAL_RATES.items():
        assert count(
            engine,
            "SELECT COUNT(*) FROM provident_fund_interest_rates WHERE scheme_type = :s AND user_id IS NULL",
            s=scheme,
        ) == expected


def test_column_nullability(engine):
    inspector = inspect(engine)
    required = {
        "provident_fund_accounts": {
            "id", "investment_account_id", "scheme_type", "name", "opening_date",
            "extension_blocks", "extension_with_contribution", "status", "user_id",
        },
        "provident_fund_entries": {
            "id", "provident_fund_id", "entry_date", "entry_type", "amount", "user_id",
        },
        "provident_fund_interest_rates": {
            "id", "scheme_type", "effective_from", "interest_rate",
        },
    }
    for table, columns in required.items():
        not_null = {c["name"] for c in inspector.get_columns(table) if not c["nullable"]}
        assert not_null == columns, table


def test_database_generates_uuid_and_defaults(engine, seed):
    fund_id = insert_fund(engine, seed)
    entry_id = insert_entry(engine, fund_id)
    with engine.connect() as connection:
        fund = connection.execute(
            text(
                "SELECT status, extension_blocks, extension_with_contribution, created_at, updated_at "
                "FROM provident_fund_accounts WHERE id = :id"
            ),
            {"id": fund_id},
        ).one()
        entry = connection.execute(
            text("SELECT entry_type, created_at FROM provident_fund_entries WHERE id = :id"),
            {"id": entry_id},
        ).one()
    assert isinstance(fund_id, uuid.UUID) and isinstance(entry_id, uuid.UUID)
    assert (fund.status, fund.extension_blocks, fund.extension_with_contribution) == ("ACTIVE", 0, True)
    assert fund.created_at is not None and fund.updated_at is not None
    assert entry.entry_type == "CONTRIBUTION"
    assert entry.created_at is not None


def test_rollback_drops_everything_and_script_reapplies(engine, seed):
    txn_id = insert_transaction(engine)
    fund_id = insert_fund(engine, seed)
    insert_entry(engine, fund_id, transaction_id=txn_id)

    run_sql_file(engine, ROLLBACK)
    run_sql_file(engine, ROLLBACK)  # safe twice

    tables = set(inspect(engine).get_table_names())
    assert not set(NEW_TABLES) & tables
    assert not NEW_INDEXES & index_names(engine)
    # existing tables and their data are untouched
    assert {"transactions", "investment_accounts", "users"} <= tables
    assert count(engine, "SELECT COUNT(*) FROM transactions WHERE id = :id", id=txn_id) == 1

    run_sql_file(engine, SCRIPT)
    assert set(NEW_TABLES) <= set(inspect(engine).get_table_names())
    assert count(engine, "SELECT COUNT(*) FROM provident_fund_interest_rates") == sum(OFFICIAL_RATES.values())


# -----------------------------
# Accounts
# -----------------------------
@pytest.mark.parametrize(
    "values, constraint",
    [
        ({"scheme_type": "NPS"}, "ck_provident_fund_accounts_scheme"),
        ({"status": "MATURED"}, "ck_provident_fund_accounts_status"),
        ({"status": "CLOSED"}, "ck_provident_fund_accounts_closed"),
        ({"closed_date": date(2036, 4, 1)}, "ck_provident_fund_accounts_closed"),
        ({"closed_amount": Decimal("100")}, "ck_provident_fund_accounts_closed_amount"),
        (
            {"status": "CLOSED", "closed_date": date(2036, 4, 1), "closed_amount": Decimal("-1")},
            "ck_provident_fund_accounts_closed_amount",
        ),
        ({"status": "CLOSED", "closed_date": date(2020, 6, 9)}, "ck_provident_fund_accounts_dates"),
        # UAN: EPF only, 12 digits
        ({"uan": "100200300400"}, "ck_provident_fund_accounts_uan"),
        ({"scheme_type": "EPF", "uan": "12345"}, "ck_provident_fund_accounts_uan"),
        ({"scheme_type": "EPF", "uan": "10020030040A"}, "ck_provident_fund_accounts_uan"),
        # extensions: PPF only, never negative
        ({"extension_blocks": -1}, "ck_provident_fund_accounts_extension"),
        ({"scheme_type": "EPF", "extension_blocks": 1}, "ck_provident_fund_accounts_extension"),
        ({"investment_account_id": str(uuid.uuid4())}, "fk_provident_fund_accounts_investment_account"),
        ({"user_id": 999}, "fk_provident_fund_accounts_user"),
    ],
)
def test_account_constraints(engine, seed, values, constraint):
    with pytest.raises(IntegrityError, match=constraint):
        insert_fund(engine, seed, **values)


def test_valid_accounts_are_accepted(engine, seed):
    insert_fund(
        engine,
        seed,
        scheme_type="EPF",
        name="EPF - Infosys",
        uan="100200300400",
        account_number="KNBNG00123450000012345",
        institution_name="Infosys Ltd",
        opening_date=date(2018, 7, 2),
    )
    insert_fund(
        engine,
        seed,
        name="Old PPF",
        extension_blocks=2,
        extension_with_contribution=False,
        status="CLOSED",
        closed_date=date(2036, 4, 1),
        closed_amount=Decimal("4068209"),
    )
    insert_fund(engine, seed, name="Paused PPF", status="INACTIVE")


def test_account_name_unique_per_user_case_insensitive(engine, seed):
    insert_fund(engine, seed, name="SBI PPF")
    insert_fund(engine, seed, name="sbi ppf", user_id=2, investment_account_id=seed["other_account_id"])

    with pytest.raises(IntegrityError, match="ux_provident_fund_accounts_user_name"):
        insert_fund(engine, seed, name="sbi Ppf")


def test_account_number_unique_per_user_and_scheme(engine, seed):
    insert_fund(engine, seed, name="A", account_number="PPF-001")
    # empty numbers never clash
    insert_fund(engine, seed, name="B")
    insert_fund(engine, seed, name="C")
    # same number under the other scheme / other user is fine
    insert_fund(engine, seed, name="D", scheme_type="EPF", account_number="PPF-001")
    insert_fund(engine, seed, name="E", account_number="PPF-001", user_id=2, investment_account_id=seed["other_account_id"])

    with pytest.raises(IntegrityError, match="ux_provident_fund_accounts_number"):
        insert_fund(engine, seed, name="F", account_number="ppf-001")


def test_investment_account_with_funds_cannot_be_deleted(engine, seed):
    insert_fund(engine, seed)
    with pytest.raises(IntegrityError, match="fk_provident_fund_accounts_investment_account"):
        with engine.begin() as connection:
            connection.execute(text("DELETE FROM investment_accounts WHERE id = :id"), {"id": seed["account_id"]})


# -----------------------------
# Entries
# -----------------------------
@pytest.mark.parametrize(
    "values, constraint",
    [
        ({"entry_type": "BONUS"}, "ck_provident_fund_entries_type"),
        ({"amount": Decimal("0")}, "ck_provident_fund_entries_amount"),
        ({"amount": Decimal("-100")}, "ck_provident_fund_entries_amount"),
        # shares must add up to the amount ...
        ({"employee_share": Decimal("5000")}, "ck_provident_fund_entries_split"),
        (
            {"employee_share": Decimal("5000"), "employer_share": Decimal("4000")},
            "ck_provident_fund_entries_split",
        ),
        # ... and never be negative
        (
            {"employee_share": Decimal("11000"), "employer_share": Decimal("-1000")},
            "ck_provident_fund_entries_split",
        ),
        ({"pension_share": Decimal("-1")}, "ck_provident_fund_entries_pension"),
        # wage month: 1st of the month, contributions only
        ({"wage_month": date(2025, 3, 15)}, "ck_provident_fund_entries_wage_month"),
        (
            {"entry_type": "WITHDRAWAL", "wage_month": date(2025, 3, 1)},
            "ck_provident_fund_entries_wage_month",
        ),
        # interest year: interest entries only, always set on them
        ({"entry_type": "INTEREST"}, "ck_provident_fund_entries_interest_fy"),
        ({"interest_fy": 2024}, "ck_provident_fund_entries_interest_fy"),
        ({"entry_type": "INTEREST", "interest_fy": 24}, "ck_provident_fund_entries_interest_fy"),
        ({"provident_fund_id": uuid.uuid4()}, "fk_provident_fund_entries_fund"),
        ({"transaction_id": 999}, "fk_provident_fund_entries_transaction"),
    ],
)
def test_entry_constraints(engine, seed, values, constraint):
    fund_id = insert_fund(engine, seed)
    with pytest.raises(IntegrityError, match=constraint):
        insert_entry(engine, fund_id, **values)


def test_valid_entries_are_accepted(engine, seed):
    fund_id = insert_fund(engine, seed, scheme_type="EPF", name="EPF - Infosys")
    insert_entry(engine, fund_id, entry_type="OPENING_BALANCE", entry_date=date(2025, 4, 1), amount=Decimal("250000"),
                 employee_share=Decimal("140000"), employer_share=Decimal("110000"))
    # EPF contribution: 1800 employee + 550 employer + 500 VPF, 1250 EPS on the side
    insert_entry(engine, fund_id, entry_date=date(2025, 5, 15), amount=Decimal("2850"),
                 employee_share=Decimal("1800"), employer_share=Decimal("550"), vpf_share=Decimal("500"),
                 pension_share=Decimal("1250"), wage_month=date(2025, 4, 1))
    # total only - the split is optional
    insert_entry(engine, fund_id, entry_date=date(2025, 6, 15), amount=Decimal("2850"))
    insert_entry(engine, fund_id, entry_type="INTEREST", entry_date=date(2025, 8, 20), amount=Decimal("21000"),
                 interest_fy=2024)
    insert_entry(engine, fund_id, entry_type="WITHDRAWAL", entry_date=date(2025, 9, 1), amount=Decimal("50000"))
    insert_entry(engine, fund_id, entry_type="TRANSFER_IN", entry_date=date(2025, 9, 2), amount=Decimal("75000"))
    assert count(engine, "SELECT COUNT(*) FROM provident_fund_entries") == 6


def test_one_opening_balance_per_account(engine, seed):
    fund_id = insert_fund(engine, seed)
    other_id = insert_fund(engine, seed, name="Other PPF")
    insert_entry(engine, fund_id, entry_type="OPENING_BALANCE")
    insert_entry(engine, other_id, entry_type="OPENING_BALANCE")

    with pytest.raises(IntegrityError, match="ux_provident_fund_entries_opening"):
        insert_entry(engine, fund_id, entry_type="OPENING_BALANCE", entry_date=date(2025, 5, 1))


def test_one_interest_entry_per_account_and_year(engine, seed):
    fund_id = insert_fund(engine, seed)
    insert_entry(engine, fund_id, entry_type="INTEREST", interest_fy=2024, entry_date=date(2025, 3, 31))
    insert_entry(engine, fund_id, entry_type="INTEREST", interest_fy=2023, entry_date=date(2024, 3, 31))
    # many contributions on the same day are fine (interest_fy empty)
    insert_entry(engine, fund_id)
    insert_entry(engine, fund_id)

    with pytest.raises(IntegrityError, match="ux_provident_fund_entries_interest_fy"):
        insert_entry(engine, fund_id, entry_type="INTEREST", interest_fy=2024, entry_date=date(2025, 4, 2))


def test_transaction_links_one_entry_and_delete_clears_link(engine, seed):
    fund_id = insert_fund(engine, seed)
    txn_id = insert_transaction(engine)
    entry_id = insert_entry(engine, fund_id, transaction_id=txn_id)

    with pytest.raises(IntegrityError, match="ux_provident_fund_entries_transaction"):
        insert_entry(engine, fund_id, transaction_id=txn_id)

    with engine.begin() as connection:
        connection.execute(text("DELETE FROM transactions WHERE id = :id"), {"id": txn_id})
    with engine.connect() as connection:
        row = connection.execute(
            text("SELECT transaction_id, amount FROM provident_fund_entries WHERE id = :id"),
            {"id": entry_id},
        ).one()
    assert row.transaction_id is None
    assert row.amount == Decimal("10000")


def test_deleting_account_deletes_entries_in_database(engine, seed):
    fund_id = insert_fund(engine, seed)
    insert_entry(engine, fund_id)
    insert_entry(engine, fund_id, entry_type="INTEREST", interest_fy=2024)

    with engine.begin() as connection:
        connection.execute(text("DELETE FROM provident_fund_accounts"))
    assert count(engine, "SELECT COUNT(*) FROM provident_fund_entries") == 0


# -----------------------------
# Interest rates
# -----------------------------
@pytest.mark.parametrize(
    "values, constraint",
    [
        ({"scheme_type": "NPS"}, "ck_provident_fund_interest_rates_scheme"),
        ({"interest_rate": Decimal("-0.5")}, "ck_provident_fund_interest_rates_rate"),
        ({"interest_rate": Decimal("100.5")}, "ck_provident_fund_interest_rates_rate"),
        # EPF: 1 April only
        ({"scheme_type": "EPF", "effective_from": date(2026, 7, 1)}, "ck_provident_fund_interest_rates_period"),
        # PPF: first day of a quarter only
        ({"effective_from": date(2026, 5, 1)}, "ck_provident_fund_interest_rates_period"),
        ({"effective_from": date(2026, 4, 2)}, "ck_provident_fund_interest_rates_period"),
        ({"user_id": 999}, "fk_provident_fund_interest_rates_user"),
        # official rate of that date already seeded
        ({"effective_from": date(2020, 4, 1)}, "ux_provident_fund_interest_rates_period"),
    ],
)
def test_rate_constraints(engine, seed, values, constraint):
    with pytest.raises(IntegrityError, match=constraint):
        insert_rate(engine, **values)


def test_user_rate_replaces_official_rate_of_the_same_date(engine, seed):
    # own rate next to the official one is fine - once per user
    insert_rate(engine, scheme_type="EPF", effective_from=date(2024, 4, 1), interest_rate=Decimal("8.3"), user_id=1)
    insert_rate(engine, scheme_type="EPF", effective_from=date(2024, 4, 1), interest_rate=Decimal("8.2"), user_id=2)
    with pytest.raises(IntegrityError, match="ux_provident_fund_interest_rates_period"):
        insert_rate(engine, scheme_type="EPF", effective_from=date(2024, 4, 1), interest_rate=Decimal("8.4"), user_id=1)

    # the lookup the calculator will use: latest rate on or before the
    # date, the user's own rate first
    lookup = (
        "SELECT interest_rate FROM provident_fund_interest_rates "
        "WHERE scheme_type = :scheme AND effective_from <= :on "
        "AND (user_id IS NULL OR user_id = :user_id) "
        "ORDER BY effective_from DESC, user_id IS NULL LIMIT 1"
    )
    on = date(2024, 11, 30)
    assert count(engine, lookup, scheme="EPF", on=on, user_id=1) == Decimal("8.300")
    assert count(engine, lookup, scheme="EPF", on=on, user_id=2) == Decimal("8.200")
    assert count(engine, lookup, scheme="EPF", on=on, user_id=3) == Decimal("8.250")


@pytest.mark.parametrize(
    "scheme, on, rate",
    [
        ("EPF", date(2023, 3, 31), Decimal("8.150")),
        ("EPF", date(2025, 1, 1), Decimal("8.250")),
        ("EPF", date(2021, 12, 1), Decimal("8.100")),
        ("PPF", date(2016, 12, 15), Decimal("8.000")),
        ("PPF", date(2018, 3, 1), Decimal("7.600")),
        ("PPF", date(2019, 8, 1), Decimal("7.900")),
        ("PPF", date(2025, 6, 1), Decimal("7.100")),
    ],
)
def test_official_rates_are_seeded(engine, scheme, on, rate):
    assert count(
        engine,
        "SELECT interest_rate FROM provident_fund_interest_rates "
        "WHERE scheme_type = :scheme AND effective_from <= :on AND user_id IS NULL "
        "ORDER BY effective_from DESC LIMIT 1",
        scheme=scheme,
        on=on,
    ) == rate


# -----------------------------
# ORM models
# -----------------------------
MODELS = (ProvidentFund, ProvidentFundEntry, ProvidentFundInterestRate)


def test_columns_match_the_orm_model(engine):
    inspector = inspect(engine)
    for model in MODELS:
        db_columns = {
            column["name"]: column["nullable"]
            for column in inspector.get_columns(model.__tablename__)
        }
        model_columns = {
            column.name: column.nullable
            for column in model.__table__.columns
        }
        assert db_columns == model_columns, model.__tablename__


def test_indexes_match_the_orm_model(engine):
    model_indexes = {index.name for model in MODELS for index in model.__table__.indexes}
    assert model_indexes == NEW_INDEXES
    assert model_indexes <= index_names(engine)


def test_orm_reads_the_seeded_official_rates(db_session):
    rates = db_session.query(ProvidentFundInterestRate).filter(ProvidentFundInterestRate.user_id.is_(None)).all()
    assert len(rates) == sum(OFFICIAL_RATES.values())


# -----------------------------
# API on PostgreSQL
# -----------------------------
PF_API = "/provident-funds"


def test_api_end_to_end(client, seed, db_session):
    ppf_body = {
        "investment_account_id": seed["account_id"],
        "scheme_type": "PPF",
        "name": "SBI PPF",
        "account_number": "PPF-0001",
        "opening_date": "2023-04-01",
    }
    response = client.post(PF_API, json=ppf_body)
    assert response.status_code == 200, response.text
    ppf = response.json()
    # official rate seeded by the script
    assert Decimal(ppf["current_interest_rate"]) == Decimal("7.1")

    entries = f"{PF_API}/{ppf['id']}/entries"
    assert client.post(entries, json={"entry_date": "2023-04-05", "amount": "100000"}).status_code == 200
    assert client.post(entries, json={"entry_date": "2024-04-04", "amount": "50000"}).status_code == 200

    statement = client.get(f"{PF_API}/{ppf['id']}/statement").json()
    years = {x["financial_year"]: x for x in statement["years"]}
    assert Decimal(years[2023]["interest"]) == Decimal("7100.00")
    assert Decimal(years[2024]["closing_balance"]) == Decimal("168254.10")

    # duplicates are refused by the service (400, not a database error)
    assert client.post(PF_API, json={**ppf_body, "name": "sbi ppf"}).status_code == 400
    assert client.post(PF_API, json={**ppf_body, "name": "Other", "account_number": "ppf-0001"}).status_code == 400

    # interest of a year: edit, edit again (same entry), back to calculated
    url = f"{PF_API}/{ppf['id']}/interest/2023"
    first = client.put(url, json={"amount": "7000"})
    assert first.status_code == 200, first.text
    assert client.put(url, json={"amount": "7050"}).json()["id"] == first.json()["id"]
    duplicate = client.post(entries, json={"entry_type": "INTEREST", "interest_fy": 2023, "entry_date": "2024-03-31", "amount": "1"})
    assert duplicate.status_code == 400
    assert client.delete(url).status_code == 200

    # own rate next to the official one
    rate = client.post(f"{PF_API}/interest-rates", json={"scheme_type": "PPF", "effective_from": "2020-04-01", "interest_rate": "7.2"})
    assert rate.status_code == 200, rate.text
    assert client.post(f"{PF_API}/interest-rates", json={"scheme_type": "PPF", "effective_from": "2020-04-01", "interest_rate": "7.3"}).status_code == 400
    assert client.delete(f"{PF_API}/interest-rates/{rate.json()['id']}").status_code == 200

    # an investment account with a fund cannot be deleted - a clear 400
    with pytest.raises(Exception) as error:
        InvestmentAccountService.delete(db_session, uuid.UUID(seed["account_id"]), 1)
    assert error.value.status_code == 400
    db_session.rollback()

    # net worth / investments
    overview = client.get("/financial-overview").json()
    component = next(x for x in overview["net_worth"]["components"] if x["component"] == "PROVIDENT_FUNDS")
    assert Decimal(component["amount"]) == Decimal(client.get(f"{PF_API}/{ppf['id']}").json()["current_value"])
    assert client.get("/financial-overview/investments").json()["provident_funds"]["count"] == 1

    # closed, deleted - entries go with it
    closed = client.put(f"{PF_API}/{ppf['id']}/status", json={"status": "CLOSED", "closed_date": "2025-03-31"})
    assert closed.status_code == 200, closed.text
    assert Decimal(closed.json()["closed_amount"]) == Decimal("168254.10")
    assert client.delete(f"{PF_API}/{ppf['id']}").status_code == 200
    assert count(engine_of(db_session), "SELECT COUNT(*) FROM provident_fund_entries") == 0


def engine_of(db_session):
    return db_session.get_bind()


def test_deleting_linked_transaction_keeps_the_entry(client, seed, db_session):
    txn = Transaction(txn_date=date(2024, 6, 1), description="PPF DEPOSIT", amount=Decimal("-5000"), account_id=1, user_id=1)
    db_session.add(txn)
    db_session.commit()
    txn_id = txn.id
    db_session.close()

    ppf = client.post(PF_API, json={
        "investment_account_id": seed["account_id"],
        "scheme_type": "PPF",
        "name": "SBI PPF",
        "opening_date": "2023-04-01",
    }).json()
    entries = f"{PF_API}/{ppf['id']}/entries"
    response = client.post(entries, json={"entry_date": "2024-06-01", "amount": "5000", "transaction_id": txn_id})
    assert response.status_code == 200, response.text

    # deleted through the transactions API
    assert client.delete(f"/transactions/{txn_id}").status_code == 200

    [entry] = client.get(entries).json()
    assert entry["transaction_id"] is None
    assert Decimal(entry["amount"]) == Decimal("5000")
