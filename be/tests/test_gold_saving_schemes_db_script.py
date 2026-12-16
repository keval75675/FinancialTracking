"""
Runs database/gold_saving_schemes.sql (and its rollback) against a real
PostgreSQL database and checks what it changes: the payment link of
investment_transactions (column, foreign key, index, rules), the
investment_master user index and the price column fix.

Skipped unless TEST_POSTGRES_URL is set, e.g.

    TEST_POSTGRES_URL=postgresql://postgres:postgres@localhost:5432/finance_test pytest

Every test works in its own temporary schema (dropped afterwards), so the
database may be shared - existing tables are never touched.
"""
import os
import uuid
from contextlib import contextmanager
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models.investment_holding import InvestmentHolding
from app.models.investment_master import InvestmentMaster
from app.models.investment_transaction import InvestmentTransaction

POSTGRES_URL = os.getenv("TEST_POSTGRES_URL")

pytestmark = pytest.mark.skipif(
    not POSTGRES_URL,
    reason="TEST_POSTGRES_URL not set - PostgreSQL script tests skipped",
)

DATABASE_DIR = Path(__file__).resolve().parent.parent / "database"
SCRIPT = DATABASE_DIR / "gold_saving_schemes.sql"
ROLLBACK = DATABASE_DIR / "gold_saving_schemes_rollback.sql"

FK_NAME = "fk_investment_transactions_holding"
CHECK_NAME = "ck_investment_transactions_payment"
HOLDING_INDEX = "ix_investment_transactions_holding_date"
MASTER_INDEX = "ix_investment_master_user_id"

# The database as it is BEFORE this feature (the ORM models already have
# the new objects - they are taken out again)
BEFORE_FEATURE = f"""
    ALTER TABLE investment_transactions DROP CONSTRAINT {CHECK_NAME};
    DROP INDEX {HOLDING_INDEX};
    ALTER TABLE investment_transactions DROP CONSTRAINT {FK_NAME};
    ALTER TABLE investment_transactions DROP COLUMN investment_holding_id;
    ALTER TABLE investment_transactions DROP COLUMN cost_amount;
    DROP INDEX {MASTER_INDEX};
"""


def run_sql(engine, sql):
    """
    Runs SQL as psql would (autocommit - a script manages its own
    transaction). autocommit is set on the driver connection: set on the
    pool proxy it is ignored and SQL without its own COMMIT is rolled back.
    """
    connection = engine.raw_connection()
    try:
        connection.driver_connection.autocommit = True
        with connection.cursor() as cursor:
            cursor.execute(sql)
    finally:
        connection.close()


def run_sql_file(engine, path):
    run_sql(engine, path.read_text(encoding="utf-8"))


@contextmanager
def temp_schema(before_sql=""):
    """
    Temporary schema with the tables of the application as they are
    before this feature (+ `before_sql`). The script is NOT run.
    """
    schema = f"gold_schemes_test_{uuid.uuid4().hex[:12]}"
    admin = create_engine(POSTGRES_URL)
    with admin.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))

    engine = create_engine(
        POSTGRES_URL,
        connect_args={"options": f"-csearch_path={schema}"},
    )
    try:
        Base.metadata.create_all(engine)
        run_sql(engine, BEFORE_FEATURE + before_sql)
        assert not column_exists(engine, "investment_transactions", "investment_holding_id")
        yield engine
    finally:
        engine.dispose()
        with admin.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        admin.dispose()


@pytest.fixture()
def engine():
    """Overrides the SQLite engine of conftest: PostgreSQL + the script."""
    with temp_schema() as engine:
        run_sql_file(engine, SCRIPT)
        yield engine


# -----------------------------
# Helpers (plain SQL)
# -----------------------------
def scalar(engine, sql, **params):
    with engine.connect() as connection:
        return connection.execute(text(sql), params).scalar()


def execute(engine, sql, **params):
    with engine.begin() as connection:
        connection.execute(text(sql), params)


def column_exists(engine, table, column):
    return bool(scalar(
        engine,
        """
        SELECT COUNT(*) FROM information_schema.columns
         WHERE table_schema = current_schema()
           AND table_name = :table AND column_name = :column
        """,
        table=table,
        column=column,
    ))


def constraint_exists(engine, name):
    return bool(scalar(
        engine,
        """
        SELECT COUNT(*) FROM pg_constraint c
          JOIN pg_namespace n ON n.oid = c.connamespace
         WHERE n.nspname = current_schema() AND c.conname = :name
        """,
        name=name,
    ))


def index_exists(engine, name):
    return bool(scalar(
        engine,
        "SELECT COUNT(*) FROM pg_indexes WHERE schemaname = current_schema() AND indexname = :name",
        name=name,
    ))


def add_base_rows(engine, with_price=True):
    """User, investment account, gold master and holding - returns their ids."""
    ids = {
        "account_id": str(uuid.uuid4()),
        "master_id": str(uuid.uuid4()),
        "holding_id": str(uuid.uuid4()),
    }
    execute(engine, "INSERT INTO users (id, email, password_hash) VALUES (1, 'me@test.com', 'x')")
    execute(
        engine,
        """
        INSERT INTO investment_accounts (id, name, account_type, user_id)
        VALUES (:account_id, 'Home Locker', 'GOLD', 1)
        """,
        account_id=ids["account_id"],
    )
    execute(
        engine,
        """
        INSERT INTO investment_master (id, investment_type, code, name, user_id)
        VALUES (:master_id, 'GOLD', 'GOLD24K', '24K Coins', 1)
        """,
        master_id=ids["master_id"],
    )
    execute(
        engine,
        """
        INSERT INTO investment_holdings
            (id, investment_account_id, investment_id, holding_type, units,
             average_price, current_price, invested_amount, current_value, user_id)
        VALUES
            (:holding_id, :account_id, :master_id, 'CURRENT', 10,
             6000, 8500, 60000, 85000, 1)
        """,
        **ids,
    )
    return ids


def insert_transaction(engine, ids, holding=True, **values):
    row = {
        "id": str(uuid.uuid4()),
        "investment_account_id": ids["account_id"],
        "investment_id": ids["master_id"],
        "investment_holding_id": ids["holding_id"] if holding else None,
        "transaction_date": date(2025, 4, 5),
        "transaction_type": "DEPOSIT",
        "units": Decimal("0"),
        "price": Decimal("0"),
        "amount": Decimal("1000"),
        "cost_amount": Decimal("1000") if holding else None,
        "import_source": "MANUAL" if holding else "CAS",
        "user_id": 1,
        **values,
    }
    execute(
        engine,
        """
        INSERT INTO investment_transactions
            (id, investment_account_id, investment_id, investment_holding_id,
             transaction_date, transaction_type, units, price, amount,
             cost_amount, import_source, user_id)
        VALUES
            (:id, :investment_account_id, :investment_id, :investment_holding_id,
             :transaction_date, :transaction_type, :units, :price, :amount,
             :cost_amount, :import_source, :user_id)
        """,
        **row,
    )
    return row["id"]


def count_transactions(engine, where="TRUE"):
    return scalar(engine, f"SELECT COUNT(*) FROM investment_transactions WHERE {where}")


# -----------------------------
# Schema
# -----------------------------
def test_database_before_the_script_has_no_payment_link():
    """The starting point of the other tests really is the old schema."""
    with temp_schema() as engine:
        assert not column_exists(engine, "investment_transactions", "investment_holding_id")
        assert not column_exists(engine, "investment_transactions", "cost_amount")
        assert not constraint_exists(engine, FK_NAME)
        assert not constraint_exists(engine, CHECK_NAME)
        assert not index_exists(engine, HOLDING_INDEX)
        assert not index_exists(engine, MASTER_INDEX)


def test_script_adds_the_payment_link(engine):
    assert column_exists(engine, "investment_transactions", "investment_holding_id")
    assert column_exists(engine, "investment_transactions", "cost_amount")
    assert constraint_exists(engine, FK_NAME)
    assert constraint_exists(engine, CHECK_NAME)
    assert index_exists(engine, HOLDING_INDEX)
    assert index_exists(engine, MASTER_INDEX)

    column = dict(zip(
        ("data_type", "is_nullable"),
        next(iter(
            engine.connect().execute(text(
                """
                SELECT data_type, is_nullable FROM information_schema.columns
                 WHERE table_schema = current_schema()
                   AND table_name = 'investment_transactions'
                   AND column_name = 'investment_holding_id'
                """
            ))
        )),
    ))
    assert column == {"data_type": "uuid", "is_nullable": "YES"}


def test_foreign_key_cascades_on_delete(engine):
    rule = scalar(
        engine,
        """
        SELECT confdeltype FROM pg_constraint c
          JOIN pg_namespace n ON n.oid = c.connamespace
         WHERE n.nspname = current_schema() AND c.conname = :name
        """,
        name=FK_NAME,
    )
    # c = CASCADE
    assert rule == "c"


def test_holding_index_is_partial(engine):
    definition = scalar(
        engine,
        "SELECT indexdef FROM pg_indexes WHERE schemaname = current_schema() AND indexname = :name",
        name=HOLDING_INDEX,
    )
    assert "(investment_holding_id, transaction_date)" in definition
    assert "WHERE (investment_holding_id IS NOT NULL)" in definition


def test_comments_are_added(engine):
    comment = scalar(
        engine,
        "SELECT col_description('investment_transactions'::regclass, "
        "(SELECT attnum FROM pg_attribute WHERE attrelid = 'investment_transactions'::regclass "
        "AND attname = 'investment_holding_id'))",
    )
    assert comment.startswith("Manual payment")


def test_script_can_run_again(engine):
    ids = add_base_rows(engine)
    insert_transaction(engine, ids)

    run_sql_file(engine, SCRIPT)

    assert count_transactions(engine) == 1
    assert constraint_exists(engine, FK_NAME)
    assert constraint_exists(engine, CHECK_NAME)


def test_script_upgrades_a_database_with_its_first_version():
    """
    First version of the script: link column + its rule, no cost_amount.
    Running the current script adds the column and replaces the rule.
    """
    first_version = f"""
        ALTER TABLE investment_transactions ADD COLUMN investment_holding_id UUID
            CONSTRAINT {FK_NAME} REFERENCES investment_holdings (id) ON DELETE CASCADE;
        ALTER TABLE investment_transactions ADD CONSTRAINT {CHECK_NAME} CHECK (
            investment_holding_id IS NULL
            OR (transaction_type IN ('DEPOSIT', 'WITHDRAWAL') AND amount > 0)
            OR (transaction_type IN ('BUY', 'SELL') AND units > 0 AND price > 0 AND amount > 0)
        );
        CREATE INDEX {HOLDING_INDEX} ON investment_transactions (investment_holding_id, transaction_date)
            WHERE investment_holding_id IS NOT NULL;
        CREATE INDEX {MASTER_INDEX} ON investment_master (user_id);
    """
    with temp_schema() as engine:
        run_sql(engine, first_version)
        assert not column_exists(engine, "investment_transactions", "cost_amount")

        run_sql_file(engine, SCRIPT)

        assert column_exists(engine, "investment_transactions", "cost_amount")
        ids = add_base_rows(engine)
        with pytest.raises(IntegrityError, match=CHECK_NAME):
            insert_transaction(engine, ids, cost_amount=None)
        insert_transaction(engine, ids)
        assert count_transactions(engine) == 1


def test_script_refuses_a_database_without_the_tables():
    schema = f"gold_schemes_empty_{uuid.uuid4().hex[:12]}"
    admin = create_engine(POSTGRES_URL)
    with admin.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    engine = create_engine(POSTGRES_URL, connect_args={"options": f"-csearch_path={schema}"})
    try:
        with pytest.raises(Exception, match="missing table"):
            run_sql_file(engine, SCRIPT)
    finally:
        engine.dispose()
        with admin.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        admin.dispose()


# -----------------------------
# Payment rules
# -----------------------------
@pytest.mark.parametrize(
    "values",
    [
        {"transaction_type": "DEPOSIT", "amount": Decimal("12500")},
        {"transaction_type": "WITHDRAWAL", "amount": Decimal("5000")},
        {"transaction_type": "BUY", "units": Decimal("2.5"), "price": Decimal("8500"), "amount": Decimal("21250")},
        {"transaction_type": "SELL", "units": Decimal("0.125"), "price": Decimal("9000"), "amount": Decimal("1125")},
    ],
)
def test_valid_payments_are_accepted(engine, values):
    ids = add_base_rows(engine)
    insert_transaction(engine, ids, **values)
    assert count_transactions(engine, "investment_holding_id IS NOT NULL") == 1


@pytest.mark.parametrize(
    "values",
    [
        # types of the import are not payments
        {"transaction_type": "SIP"},
        {"transaction_type": "DIVIDEND"},
        {"transaction_type": "deposit"},
        # amounts
        {"transaction_type": "DEPOSIT", "amount": Decimal("0")},
        {"transaction_type": "WITHDRAWAL", "amount": Decimal("-10")},
        # the invested amount added / taken out is always recorded
        {"transaction_type": "DEPOSIT", "cost_amount": None},
        {"transaction_type": "SELL", "units": Decimal("1"), "price": Decimal("8500"), "amount": Decimal("8500"), "cost_amount": Decimal("-1")},
        # BUY / SELL need grams and a rate
        {"transaction_type": "BUY", "units": Decimal("0"), "price": Decimal("8500"), "amount": Decimal("1")},
        {"transaction_type": "BUY", "units": Decimal("1"), "price": Decimal("0"), "amount": Decimal("1")},
        {"transaction_type": "SELL", "units": Decimal("1"), "price": Decimal("8500"), "amount": Decimal("0")},
    ],
)
def test_invalid_payments_are_refused(engine, values):
    ids = add_base_rows(engine)
    with pytest.raises(IntegrityError, match=CHECK_NAME):
        insert_transaction(engine, ids, **values)


def test_imported_rows_are_not_checked(engine):
    """CAS rows have no holding - any type / amount, as before."""
    ids = add_base_rows(engine)
    insert_transaction(engine, ids, holding=False, transaction_type="SIP", amount=Decimal("0"))
    insert_transaction(engine, ids, holding=False, transaction_type="REVERSAL", amount=Decimal("-500"))
    assert count_transactions(engine, "investment_holding_id IS NULL") == 2


def test_payment_needs_an_existing_holding(engine):
    ids = add_base_rows(engine)
    with pytest.raises(IntegrityError, match=FK_NAME):
        insert_transaction(engine, {**ids, "holding_id": str(uuid.uuid4())})


def test_deleting_a_holding_deletes_its_payments_only(engine):
    ids = add_base_rows(engine)
    insert_transaction(engine, ids, transaction_type="DEPOSIT")
    insert_transaction(engine, ids, transaction_type="WITHDRAWAL")
    insert_transaction(engine, ids, holding=False, transaction_type="SIP")

    execute(engine, "DELETE FROM investment_holdings WHERE id = :id", id=ids["holding_id"])

    assert count_transactions(engine, "investment_holding_id IS NOT NULL") == 0
    # imported row of the same account / investment is kept
    assert count_transactions(engine) == 1


# -----------------------------
# price column
# -----------------------------
def test_nav_column_is_renamed_to_price():
    with temp_schema("ALTER TABLE investment_transactions RENAME COLUMN price TO nav;") as engine:
        ids = add_base_rows(engine)
        execute(
            engine,
            """
            INSERT INTO investment_transactions
                (id, investment_account_id, investment_id, transaction_date,
                 transaction_type, units, nav, amount, user_id)
            VALUES
                (:id, :account_id, :master_id, '2024-01-10', 'SIP', 10, 45.5, 455, 1)
            """,
            id=str(uuid.uuid4()),
            account_id=ids["account_id"],
            master_id=ids["master_id"],
        )

        run_sql_file(engine, SCRIPT)

        assert not column_exists(engine, "investment_transactions", "nav")
        assert scalar(engine, "SELECT price FROM investment_transactions") == Decimal("45.5")
        assert constraint_exists(engine, CHECK_NAME)


def test_missing_price_column_is_added():
    with temp_schema("ALTER TABLE investment_transactions DROP COLUMN price;") as engine:
        run_sql_file(engine, SCRIPT)

        assert column_exists(engine, "investment_transactions", "price")
        ids = add_base_rows(engine)
        insert_transaction(engine, ids, holding=False, transaction_type="SIP")
        assert scalar(engine, "SELECT price FROM investment_transactions") == Decimal("0")


def test_existing_price_column_is_kept(engine):
    assert column_exists(engine, "investment_transactions", "price")
    assert not column_exists(engine, "investment_transactions", "nav")


# -----------------------------
# ORM against the script schema
# -----------------------------
def test_orm_models_work_with_the_script_schema(engine, seed):
    Session = sessionmaker(bind=engine)
    with Session() as db:
        master = InvestmentMaster(investment_type="SSY", code="SSY-AANYA", name="SSY - Aanya", user_id=1)
        db.add(master)
        db.flush()
        holding = InvestmentHolding(
            investment_account_id=uuid.UUID(seed["account_id"]),
            investment_id=master.id,
            units=1,
            average_price=Decimal("900000"),
            current_price=Decimal("1150000"),
            invested_amount=Decimal("900000"),
            current_value=Decimal("1150000"),
            user_id=1,
        )
        db.add(holding)
        db.flush()
        db.add(InvestmentTransaction(
            investment_account_id=holding.investment_account_id,
            investment_id=master.id,
            investment_holding_id=holding.id,
            transaction_date=date(2025, 4, 5),
            transaction_type="DEPOSIT",
            units=0,
            price=0,
            amount=Decimal("150000"),
            cost_amount=Decimal("150000"),
            import_source="MANUAL",
            user_id=1,
        ))
        db.commit()

        payment = db.query(InvestmentTransaction).filter_by(investment_holding_id=holding.id).one()
        assert payment.amount == Decimal("150000")

        db.add(InvestmentTransaction(
            investment_account_id=holding.investment_account_id,
            investment_id=master.id,
            investment_holding_id=holding.id,
            transaction_date=date(2025, 4, 6),
            transaction_type="DEPOSIT",
            units=0,
            price=0,
            amount=Decimal("0"),
            cost_amount=Decimal("0"),
            import_source="MANUAL",
            user_id=1,
        ))
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

        db.delete(db.get(InvestmentHolding, holding.id))
        db.commit()
        assert db.query(InvestmentTransaction).count() == 0


# -----------------------------
# Rollback
# -----------------------------
def test_rollback_removes_the_changes_and_the_payments(engine):
    ids = add_base_rows(engine)
    insert_transaction(engine, ids, transaction_type="DEPOSIT")
    insert_transaction(engine, ids, holding=False, transaction_type="SIP")

    run_sql_file(engine, ROLLBACK)

    assert not column_exists(engine, "investment_transactions", "investment_holding_id")
    assert not column_exists(engine, "investment_transactions", "cost_amount")
    assert not constraint_exists(engine, FK_NAME)
    assert not constraint_exists(engine, CHECK_NAME)
    assert not index_exists(engine, HOLDING_INDEX)
    assert not index_exists(engine, MASTER_INDEX)
    # payments deleted, imported row / holding / master kept, price kept
    assert count_transactions(engine) == 1
    assert scalar(engine, "SELECT COUNT(*) FROM investment_holdings") == 1
    assert scalar(engine, "SELECT COUNT(*) FROM investment_master WHERE investment_type = 'GOLD'") == 1
    assert column_exists(engine, "investment_transactions", "price")


def test_rollback_can_run_again_and_script_reapplies(engine):
    run_sql_file(engine, ROLLBACK)
    run_sql_file(engine, ROLLBACK)

    run_sql_file(engine, SCRIPT)

    assert column_exists(engine, "investment_transactions", "investment_holding_id")
    assert column_exists(engine, "investment_transactions", "cost_amount")
    assert constraint_exists(engine, FK_NAME)
    assert constraint_exists(engine, CHECK_NAME)
    assert index_exists(engine, HOLDING_INDEX)
    assert index_exists(engine, MASTER_INDEX)
