"""
Runs database/liability_tracking.sql, database/liability_rate_changes.sql
and database/liability_auto_pay.sql (and their rollbacks) against a real
PostgreSQL database and checks the API works on the schema they create.

Skipped unless TEST_POSTGRES_URL is set, e.g.

    TEST_POSTGRES_URL=postgresql://postgres:postgres@localhost:5432/finance_test pytest

Every test works in its own temporary schema (dropped afterwards), so the
database may be shared - existing tables are never touched.
"""
import os
import uuid
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import MetaData, Table, create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

from app.database import Base
from app.models.liability import Liability, LiabilityPayment, LiabilityRateChange
from app.models.models import Account, Transaction
from app.models.recurring_transaction import RecurringTransaction

POSTGRES_URL = os.getenv("TEST_POSTGRES_URL")

pytestmark = pytest.mark.skipif(
    not POSTGRES_URL,
    reason="TEST_POSTGRES_URL not set - PostgreSQL script tests skipped",
)

DATABASE_DIR = Path(__file__).resolve().parent.parent / "database"
SCRIPT = DATABASE_DIR / "liability_tracking.sql"
ROLLBACK = DATABASE_DIR / "liability_tracking_rollback.sql"
RATE_SCRIPT = DATABASE_DIR / "liability_rate_changes.sql"
RATE_ROLLBACK = DATABASE_DIR / "liability_rate_changes_rollback.sql"
AUTO_PAY_SCRIPT = DATABASE_DIR / "liability_auto_pay.sql"
AUTO_PAY_ROLLBACK = DATABASE_DIR / "liability_auto_pay_rollback.sql"

# in the order they are run (rollbacks in reverse)
SCRIPTS = (SCRIPT, RATE_SCRIPT, AUTO_PAY_SCRIPT)
ROLLBACKS = (AUTO_PAY_ROLLBACK, RATE_ROLLBACK, ROLLBACK)

# columns the scripts add to tables that existed before
NEW_COLUMNS = {"recurring_transactions": ("liability_id",)}

NEW_TABLES = ("liabilities", "liability_payments", "liability_rate_changes")
NEW_INDEXES = {
    "ux_recurring_transactions_liability",
    "ux_liability_rate_changes_date",
    "ix_liabilities_user_id",
    "ux_liabilities_user_name",
    "ix_liability_payments_liability_id",
    "ux_liability_payments_transaction",
}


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
    schema = f"liability_test_{uuid.uuid4().hex[:12]}"
    admin = create_engine(POSTGRES_URL)
    with admin.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))

    engine = create_engine(
        POSTGRES_URL,
        connect_args={"options": f"-csearch_path={schema}"},
    )
    try:
        existing_metadata().create_all(engine)
        for script in SCRIPTS:
            run_sql_file(engine, script)
        yield engine
    finally:
        engine.dispose()
        with admin.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        admin.dispose()


def existing_metadata():
    """The tables as they were before the scripts: no liability tables, no new columns."""
    metadata = MetaData()
    for name, table in Base.metadata.tables.items():
        if name in NEW_TABLES:
            continue
        dropped = NEW_COLUMNS.get(name)
        if not dropped:
            table.to_metadata(metadata)
            continue
        Table(
            name,
            metadata,
            *[column._copy() for column in table.columns if column.name not in dropped],
        )
    return metadata


def index_names(engine):
    with engine.connect() as connection:
        return set(
            connection.execute(
                text("SELECT indexname FROM pg_indexes WHERE schemaname = current_schema()")
            ).scalars()
        )


def insert_liability(db_session, **values):
    item = Liability(
        **{
            "name": "Home Loan",
            "liability_type": "HOME_LOAN",
            "principal_amount": Decimal("100000"),
            "start_date": date(2025, 1, 1),
            "user_id": 1,
            **values,
        }
    )
    db_session.add(item)
    db_session.commit()
    return item


def insert_payment(db_session, liability, **values):
    payment = LiabilityPayment(
        **{
            "liability_id": liability.id,
            "payment_date": date(2025, 2, 1),
            "amount": Decimal("1000"),
            "user_id": 1,
            **values,
        }
    )
    db_session.add(payment)
    db_session.commit()
    return payment


def insert_rate_change(db_session, liability, **values):
    change = LiabilityRateChange(
        **{
            "liability_id": liability.id,
            "effective_date": date(2025, 4, 1),
            "interest_rate": Decimal("9"),
            "user_id": 1,
            **values,
        }
    )
    db_session.add(change)
    db_session.commit()
    return change


# -----------------------------
# Script
# -----------------------------
def test_script_creates_tables_and_indexes(engine):
    tables = set(inspect(engine).get_table_names())
    assert set(NEW_TABLES) <= tables
    assert NEW_INDEXES <= index_names(engine)


def test_script_can_run_twice(engine):
    for script in SCRIPTS:
        run_sql_file(engine, script)
    assert NEW_INDEXES <= index_names(engine)


def test_columns_match_the_orm_model(engine):
    inspector = inspect(engine)
    for model in (Liability, LiabilityPayment, LiabilityRateChange, RecurringTransaction):
        db_columns = {
            column["name"]: column["nullable"]
            for column in inspector.get_columns(model.__tablename__)
        }
        model_columns = {
            column.name: column.nullable
            for column in model.__table__.columns
        }
        assert db_columns == model_columns, model.__tablename__


def test_database_generates_uuid_and_defaults(engine, seed):
    with engine.begin() as connection:
        row = connection.execute(
            text(
                "INSERT INTO liabilities (name, liability_type, principal_amount, start_date, user_id) "
                "VALUES ('Plain SQL', 'OTHER', 1000, '2025-01-01', 1) "
                "RETURNING id, interest_rate, interest_type, status, created_at"
            )
        ).one()
        payment = connection.execute(
            text(
                "INSERT INTO liability_payments (liability_id, payment_date, amount, user_id) "
                "VALUES (:liability_id, '2025-02-01', 100, 1) "
                "RETURNING id, payment_type"
            ),
            {"liability_id": row.id},
        ).one()
    assert isinstance(row.id, uuid.UUID)
    assert (row.interest_rate, row.interest_type, row.status) == (Decimal("0"), "REDUCING", "ACTIVE")
    assert row.created_at is not None
    assert isinstance(payment.id, uuid.UUID)
    assert payment.payment_type == "EMI"


def test_rollback_drops_everything_and_script_reapplies(engine):
    for script in ROLLBACKS:
        run_sql_file(engine, script)
    assert not set(NEW_TABLES) & set(inspect(engine).get_table_names())
    assert not NEW_INDEXES & index_names(engine)
    columns = {c["name"] for c in inspect(engine).get_columns("recurring_transactions")}
    assert "liability_id" not in columns
    # existing tables are untouched
    assert "transactions" in inspect(engine).get_table_names()

    for script in SCRIPTS:
        run_sql_file(engine, script)
    assert set(NEW_TABLES) <= set(inspect(engine).get_table_names())


def test_rate_change_rollback_keeps_loans_and_payments(engine, db_session, seed):
    liability = insert_liability(db_session)
    insert_payment(db_session, liability)
    insert_rate_change(db_session, liability)

    run_sql_file(engine, RATE_ROLLBACK)

    tables = set(inspect(engine).get_table_names())
    assert "liability_rate_changes" not in tables
    with engine.connect() as connection:
        assert connection.execute(text("SELECT COUNT(*) FROM liabilities")).scalar() == 1
        assert connection.execute(text("SELECT COUNT(*) FROM liability_payments")).scalar() == 1


# -----------------------------
# Constraints
# -----------------------------
@pytest.mark.parametrize(
    "values, constraint",
    [
        ({"liability_type": "MORTGAGE"}, "ck_liabilities_type"),
        ({"interest_type": "COMPOUND"}, "ck_liabilities_interest_type"),
        ({"status": "PAID"}, "ck_liabilities_status"),
        ({"principal_amount": Decimal("0")}, "ck_liabilities_principal"),
        ({"interest_rate": Decimal("-1")}, "ck_liabilities_interest_rate"),
        ({"interest_rate": Decimal("100.5")}, "ck_liabilities_interest_rate"),
        ({"tenure_months": 0}, "ck_liabilities_tenure"),
        ({"tenure_months": 601}, "ck_liabilities_tenure"),
        ({"emi_amount": Decimal("0")}, "ck_liabilities_emi"),
        ({"first_emi_date": date(2024, 12, 31)}, "ck_liabilities_dates"),
        ({"status": "CLOSED", "closed_date": date(2024, 12, 31)}, "ck_liabilities_dates"),
        ({"status": "CLOSED"}, "ck_liabilities_closed"),
        ({"closed_date": date(2025, 6, 1)}, "ck_liabilities_closed"),
    ],
)
def test_liability_check_constraints(db_session, seed, values, constraint):
    with pytest.raises(IntegrityError, match=constraint):
        insert_liability(db_session, **values)


def test_liability_name_unique_per_user_case_insensitive(db_session, seed):
    insert_liability(db_session, name="Home Loan")
    insert_liability(db_session, name="home loan", user_id=2)  # other user is fine

    with pytest.raises(IntegrityError, match="ux_liabilities_user_name"):
        insert_liability(db_session, name="HOME LOAN")


@pytest.mark.parametrize(
    "values, constraint",
    [
        ({"payment_type": "REFUND"}, "ck_liability_payments_type"),
        ({"amount": Decimal("0")}, "ck_liability_payments_amount"),
        ({"principal_component": Decimal("1000")}, "ck_liability_payments_split"),
        (
            {"principal_component": Decimal("900"), "interest_component": Decimal("50")},
            "ck_liability_payments_split",
        ),
        (
            {"principal_component": Decimal("1100"), "interest_component": Decimal("-100")},
            "ck_liability_payments_split",
        ),
        (
            {"payment_type": "CHARGES", "principal_component": Decimal("900"), "interest_component": Decimal("100")},
            "ck_liability_payments_split",
        ),
        ({"liability_id": uuid.uuid4()}, "fk_liability_payments_liability"),
        ({"transaction_id": 999}, "fk_liability_payments_transaction"),
    ],
)
def test_payment_constraints(db_session, seed, values, constraint):
    liability = insert_liability(db_session)
    with pytest.raises(IntegrityError, match=constraint):
        insert_payment(db_session, liability, **values)


def test_valid_manual_split_is_accepted(db_session, seed):
    liability = insert_liability(db_session)
    insert_payment(
        db_session,
        liability,
        principal_component=Decimal("900"),
        interest_component=Decimal("100"),
    )


def test_transaction_links_one_payment(db_session, seed):
    liability = insert_liability(db_session)
    txn = Transaction(txn_date=date(2025, 2, 1), description="EMI", amount=Decimal("-1000"), account_id=1, user_id=1)
    db_session.add(txn)
    db_session.commit()

    insert_payment(db_session, liability, transaction_id=txn.id)
    with pytest.raises(IntegrityError, match="ux_liability_payments_transaction"):
        insert_payment(db_session, liability, transaction_id=txn.id)


# -----------------------------
# Cascades
# -----------------------------
def test_deleting_liability_deletes_payments_in_database(engine, db_session, seed):
    liability = insert_liability(db_session)
    insert_payment(db_session, liability)

    # plain SQL - no ORM cascade involved
    with engine.begin() as connection:
        connection.execute(text("DELETE FROM liabilities"))
        assert connection.execute(text("SELECT COUNT(*) FROM liability_payments")).scalar() == 0


def test_deleting_linked_transaction_keeps_the_payment(client, liability_payload, db_session, seed):
    txn = Transaction(txn_date=date(2025, 2, 5), description="HOME LOAN EMI", amount=Decimal("-8678.24"), account_id=1, user_id=1)
    db_session.add(txn)
    db_session.commit()

    liability = client.post("/liabilities", json=liability_payload).json()
    url = f"/liabilities/{liability['id']}/payments"
    response = client.post(url, json={"payment_date": "2025-02-05", "amount": "8678.24", "transaction_id": txn.id})
    assert response.status_code == 200, response.text

    # deleted through the transactions API
    assert client.delete(f"/transactions/{txn.id}").status_code == 200

    [payment] = client.get(url).json()
    assert payment["transaction_id"] is None
    assert Decimal(payment["amount"]) == Decimal("8678.24")
    assert Decimal(client.get(f"/liabilities/{liability['id']}").json()["principal_paid"]) == Decimal("1594.91")


# -----------------------------
# API on PostgreSQL
# -----------------------------
def test_api_end_to_end(client, liability_payload):
    response = client.post("/liabilities", json=liability_payload)
    assert response.status_code == 200, response.text
    liability_id = response.json()["id"]
    payments = f"/liabilities/{liability_id}/payments"

    # NUMERIC(6, 3) keeps the rate as sent
    assert Decimal(response.json()["interest_rate"]) == Decimal("8.5")

    response = client.post(f"{payments}/record-due", json={"up_to": "2025-04-30"})
    assert response.status_code == 200, response.text
    assert response.json()["payments_created"] == 3

    prepayment = client.post(payments, json={"payment_date": "2025-04-10", "payment_type": "PREPAYMENT", "amount": "100000"})
    assert prepayment.status_code == 200, prepayment.text

    data = client.get(f"/liabilities/{liability_id}").json()
    assert data["emi_paid_count"] == 3
    assert data["payments_count"] == 4
    assert data["remaining_emis"] < 237

    schedule = client.get(f"/liabilities/{liability_id}/schedule").json()
    assert schedule["rows"][0]["instalment_number"] == 4
    assert Decimal(schedule["outstanding_principal"]) == Decimal(data["outstanding_principal"])

    summary = client.get("/liabilities/summary").json()
    assert Decimal(summary["total_outstanding"]) == Decimal(data["outstanding_principal"])

    # duplicate name is rejected by the service (not a 500)
    response = client.post("/liabilities", json={**liability_payload, "name": "SBI HOME LOAN"})
    assert response.status_code == 400

    client.put(f"/liabilities/{liability_id}/status", json={"status": "CLOSED", "closed_date": "2025-05-01"})
    assert client.get("/liabilities", params={"status": "CLOSED"}).json()[0]["id"] == liability_id

    assert client.delete(f"/liabilities/{liability_id}").status_code == 200
    assert client.get("/liabilities").json() == []


# -----------------------------
# Rate changes
# -----------------------------
@pytest.mark.parametrize(
    "values, constraint",
    [
        ({"interest_rate": Decimal("-1")}, "ck_liability_rate_changes_rate"),
        ({"interest_rate": Decimal("100.5")}, "ck_liability_rate_changes_rate"),
        ({"adjustment": "BOTH"}, "ck_liability_rate_changes_adjustment"),
        # an EMI exactly when the EMI is revised
        ({"adjustment": "EMI"}, "ck_liability_rate_changes_emi"),
        ({"adjustment": "EMI", "emi_amount": Decimal("0")}, "ck_liability_rate_changes_emi"),
        ({"emi_amount": Decimal("9000")}, "ck_liability_rate_changes_emi"),
        ({"liability_id": uuid.uuid4()}, "fk_liability_rate_changes_liability"),
    ],
)
def test_rate_change_constraints(db_session, seed, values, constraint):
    liability = insert_liability(db_session)
    with pytest.raises(IntegrityError, match=constraint):
        insert_rate_change(db_session, liability, **values)


def test_one_rate_change_per_date(db_session, seed):
    liability = insert_liability(db_session)
    insert_rate_change(db_session, liability, adjustment="EMI", emi_amount=Decimal("9000"))
    with pytest.raises(IntegrityError, match="ux_liability_rate_changes_date"):
        insert_rate_change(db_session, liability, interest_rate=Decimal("9.5"))


def test_rate_change_defaults_and_cascade(engine, db_session, seed):
    liability = insert_liability(db_session)
    with engine.begin() as connection:
        row = connection.execute(
            text(
                "INSERT INTO liability_rate_changes (liability_id, effective_date, interest_rate, user_id) "
                "VALUES (:id, '2025-04-01', 9, 1) RETURNING id, adjustment, emi_amount"
            ),
            {"id": liability.id},
        ).one()
        assert isinstance(row.id, uuid.UUID)
        assert (row.adjustment, row.emi_amount) == ("TENURE", None)

        connection.execute(text("DELETE FROM liabilities"))
        assert connection.execute(text("SELECT COUNT(*) FROM liability_rate_changes")).scalar() == 0


def test_rate_change_api_on_postgres(client, liability_payload):
    liability_id = client.post("/liabilities", json=liability_payload).json()["id"]
    response = client.post(f"/liabilities/{liability_id}/payments/record-due", json={"up_to": "2025-03-31"})
    assert response.json()["payments_created"] == 2

    body = {"effective_date": "2025-04-01", "interest_rate": "9", "adjustment": "EMI"}
    preview = client.post(f"/liabilities/{liability_id}/rate-changes/preview", json=body).json()
    change = client.post(f"/liabilities/{liability_id}/rate-changes", json=body)
    assert change.status_code == 200, change.text
    # NUMERIC(18, 2) / (6, 3) keep the values as calculated
    assert change.json()["emi_amount"] == preview["new_emi"] == "8995.50"
    assert change.json()["interest_rate"] == "9.000"

    # duplicate date is rejected by the service (not a 500)
    assert client.post(f"/liabilities/{liability_id}/rate-changes", json=body).status_code == 400

    payments = client.get(f"/liabilities/{liability_id}/payments").json()
    assert [p["interest_rate"] for p in payments] == ["8.500", "8.500"]
    data = client.get(f"/liabilities/{liability_id}").json()
    assert (data["current_interest_rate"], data["monthly_emi"], data["projected_end_date"]) == ("9.000", "8995.50", "2045-01-05")

    assert client.delete(f"/liabilities/{liability_id}/rate-changes/{change.json()['id']}").status_code == 200
    assert client.get(f"/liabilities/{liability_id}").json()["rate_changes_count"] == 0


# -----------------------------
# EMI auto-pay
# -----------------------------
def auto_pay_body(seed, **values):
    return {
        "account_id": seed["bank_account_id"],
        "type_id": seed["expense_type_id"],
        "category_id": seed["household_id"],
        "start_date": "2025-02-01",
        **values,
    }


def test_one_auto_pay_per_liability_and_cascade(engine, client, liability_payload, seed, db_session):
    liability_id = client.post("/liabilities", json=liability_payload).json()["id"]
    response = client.post(f"/liabilities/{liability_id}/auto-pay", json=auto_pay_body(seed))
    assert response.status_code == 200, response.text

    with engine.begin() as connection:
        recurring_id = connection.execute(text("SELECT id FROM recurring_transactions")).scalar()
        with pytest.raises(Exception, match="ux_recurring_transactions_liability"):
            connection.execute(
                text(
                    "INSERT INTO recurring_transactions (id, name, amount, type_id, category_id, account_id, frequency, "
                    "interval_count, start_date, status, occurrences_count, user_id, liability_id) "
                    "SELECT gen_random_uuid(), 'copy', amount, type_id, category_id, account_id, frequency, "
                    "interval_count, start_date, status, occurrences_count, user_id, liability_id FROM recurring_transactions"
                )
            )

    # deleting the loan in plain SQL removes its auto-pay
    with engine.begin() as connection:
        connection.execute(text("DELETE FROM liability_payments"))
        connection.execute(text("DELETE FROM liabilities"))
        assert connection.execute(text("SELECT COUNT(*) FROM recurring_transactions WHERE id = :id"), {"id": recurring_id}).scalar() == 0


def test_auto_pay_end_to_end_on_postgres(client, liability_payload, seed, db_session):
    from app.services.recurring_transaction_posting_service import RecurringTransactionPostingService

    liability_id = client.post("/liabilities", json=liability_payload).json()["id"]
    assert client.post(f"/liabilities/{liability_id}/auto-pay", json=auto_pay_body(seed)).status_code == 200

    result = RecurringTransactionPostingService.process_due(db_session, today=date(2025, 4, 10))
    assert result["transactions_created"] == 3
    assert result["items"][0]["amount_posted"] == Decimal("-26034.72")

    payments = client.get(f"/liabilities/{liability_id}/payments").json()
    assert [(p["payment_date"], p["is_auto_paid"], p["account_name"]) for p in payments] == [
        ("2025-02-05", True, "HDFC Savings"),
        ("2025-03-05", True, "HDFC Savings"),
        ("2025-04-05", True, "HDFC Savings"),
    ]
    db_session.expire_all()
    assert db_session.get(Account, seed["bank_account_id"]).current_balance == Decimal("10000") - Decimal("26034.72")

    # decision: deleting a posted transaction keeps the payment, the link is cleared
    transaction_id = payments[0]["transaction_id"]
    assert client.delete(f"/transactions/{transaction_id}").status_code == 200
    payments = client.get(f"/liabilities/{liability_id}/payments").json()
    assert len(payments) == 3
    assert payments[0]["transaction_id"] is None
    assert payments[0]["is_auto_paid"] is False

    # the bank statement is imported - the EMI debits already recorded are skipped
    rows = [
        {"txn_date": "2025-03-06", "description": "ACH SBI EMI", "amount": -8678.24, "type_id": 1,
         "category_id": seed["household_id"], "subcategory_id": None, "account_id": seed["bank_account_id"]},
        {"txn_date": "2025-03-08", "description": "GROCERY", "amount": -900, "type_id": 1,
         "category_id": seed["food_id"], "subcategory_id": None, "account_id": seed["bank_account_id"]},
    ]
    saved = client.post("/transactions/save", json={"data": rows}).json()
    assert (saved["saved"], saved["emi_matched"]) == (1, 1)
    # importing the same statement again: still not twice
    again = client.post("/transactions/save", json={"data": rows[:1]}).json()
    assert (again["saved"], again["emi_matched"]) == (0, 1)

    # turning auto-pay off keeps everything posted
    assert client.delete(f"/liabilities/{liability_id}/auto-pay").status_code == 200
    assert len(client.get(f"/liabilities/{liability_id}/payments").json()) == 3
