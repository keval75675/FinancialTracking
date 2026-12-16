"""
Runs database/budget_planning.sql (and the rollback) against a real
PostgreSQL database and checks the API works on the schema it creates.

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
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

from app.database import Base
from app.models.budget import Budget, BudgetItem
from app.models.models import Category, SubCategory, Transaction

POSTGRES_URL = os.getenv("TEST_POSTGRES_URL")

pytestmark = pytest.mark.skipif(
    not POSTGRES_URL,
    reason="TEST_POSTGRES_URL not set - PostgreSQL script tests skipped",
)

DATABASE_DIR = Path(__file__).resolve().parent.parent / "database"
SCRIPT = DATABASE_DIR / "budget_planning.sql"
ROLLBACK = DATABASE_DIR / "budget_planning_rollback.sql"

NEW_TABLES = ("budgets", "budget_items")
NEW_INDEXES = {
    "ix_budgets_user_id",
    "ux_budgets_user_name",
    "ix_budget_items_budget_id",
    "ux_budget_items_category",
    "ix_transactions_user_date",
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
    schema = f"budget_test_{uuid.uuid4().hex[:12]}"
    admin = create_engine(POSTGRES_URL)
    with admin.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))

    engine = create_engine(
        POSTGRES_URL,
        connect_args={"options": f"-csearch_path={schema}"},
    )
    try:
        existing = [
            table
            for name, table in Base.metadata.tables.items()
            if name not in NEW_TABLES
        ]
        Base.metadata.create_all(engine, tables=existing)
        with engine.begin() as connection:
            # added by the script, not part of the existing database
            connection.execute(text("DROP INDEX ix_transactions_user_date"))

        run_sql_file(engine, SCRIPT)
        yield engine
    finally:
        engine.dispose()
        with admin.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        admin.dispose()


def index_names(engine):
    with engine.connect() as connection:
        return set(
            connection.execute(
                text("SELECT indexname FROM pg_indexes WHERE schemaname = current_schema()")
            ).scalars()
        )


def insert_budget(db_session, **values):
    budget = Budget(
        **{"name": "Home", "start_date": date(2025, 1, 1), "user_id": 1, **values}
    )
    db_session.add(budget)
    db_session.commit()
    return budget


# -----------------------------
# Script
# -----------------------------
def test_script_creates_tables_and_indexes(engine):
    tables = set(inspect(engine).get_table_names())
    assert set(NEW_TABLES) <= tables
    assert NEW_INDEXES <= index_names(engine)


def test_script_can_run_twice(engine):
    run_sql_file(engine, SCRIPT)
    assert NEW_INDEXES <= index_names(engine)


def test_columns_match_the_orm_model(engine):
    inspector = inspect(engine)
    for model in (Budget, BudgetItem):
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
                "INSERT INTO budgets (name, start_date, user_id) "
                "VALUES ('Plain SQL', '2025-01-01', 1) "
                "RETURNING id, period_type, status, alert_percentage, created_at"
            )
        ).one()
    assert isinstance(row.id, uuid.UUID)
    assert (row.period_type, row.status, row.alert_percentage) == ("MONTHLY", "ACTIVE", 80)
    assert row.created_at is not None


def test_rollback_drops_everything_and_script_reapplies(engine):
    run_sql_file(engine, ROLLBACK)
    assert not set(NEW_TABLES) & set(inspect(engine).get_table_names())
    assert not NEW_INDEXES & index_names(engine)

    run_sql_file(engine, SCRIPT)
    assert set(NEW_TABLES) <= set(inspect(engine).get_table_names())


# -----------------------------
# Constraints
# -----------------------------
@pytest.mark.parametrize(
    "values, constraint",
    [
        ({"period_type": "WEEKLY"}, "ck_budgets_period_type"),
        ({"status": "DELETED"}, "ck_budgets_status"),
        ({"end_date": date(2024, 12, 31)}, "ck_budgets_dates"),
        ({"expected_income": Decimal("-1")}, "ck_budgets_expected_income"),
        ({"alert_percentage": 0}, "ck_budgets_alert_percentage"),
        ({"alert_percentage": 101}, "ck_budgets_alert_percentage"),
    ],
)
def test_budget_check_constraints(db_session, seed, values, constraint):
    with pytest.raises(IntegrityError, match=constraint):
        insert_budget(db_session, **values)


def test_budget_name_unique_per_user_case_insensitive(db_session, seed):
    insert_budget(db_session, name="Home")
    insert_budget(db_session, name="home", user_id=2)  # other user is fine

    with pytest.raises(IntegrityError, match="ux_budgets_user_name"):
        insert_budget(db_session, name="HOME")


def test_budget_item_constraints(db_session, seed):
    budget = insert_budget(db_session)

    def add_item(**values):
        db_session.add(BudgetItem(budget_id=budget.id, **values))
        db_session.commit()

    add_item(category_id=seed["household_id"], amount=Decimal("10"))
    add_item(category_id=seed["food_id"], subcategory_id=seed["groceries_id"], amount=Decimal("10"))

    # whole category twice (NULL sub category) - caught thanks to COALESCE
    with pytest.raises(IntegrityError, match="ux_budget_items_category"):
        add_item(category_id=seed["household_id"], amount=Decimal("20"))
    db_session.rollback()

    with pytest.raises(IntegrityError, match="ux_budget_items_category"):
        add_item(category_id=seed["food_id"], subcategory_id=seed["groceries_id"], amount=Decimal("20"))
    db_session.rollback()

    with pytest.raises(IntegrityError, match="ck_budget_items_amount"):
        add_item(category_id=seed["food_id"], subcategory_id=seed["dining_id"], amount=Decimal("0"))
    db_session.rollback()

    with pytest.raises(IntegrityError, match="fk_budget_items_budget"):
        db_session.add(BudgetItem(budget_id=uuid.uuid4(), category_id=seed["food_id"], amount=Decimal("1")))
        db_session.commit()


# -----------------------------
# Cascades
# -----------------------------
def test_deleting_budget_deletes_items_in_database(engine, db_session, seed):
    budget = insert_budget(db_session)
    db_session.add(BudgetItem(budget_id=budget.id, category_id=seed["food_id"], amount=Decimal("1")))
    db_session.commit()

    # plain SQL - no ORM cascade involved
    with engine.begin() as connection:
        connection.execute(text("DELETE FROM budgets"))
        assert connection.execute(text("SELECT COUNT(*) FROM budget_items")).scalar() == 0


def test_deleting_category_removes_its_budget_line(client, budget_payload, seed, db_session):
    created = client.post("/budgets", json=budget_payload).json()

    # a budgeted category without transactions can still be deleted
    db_session.delete(db_session.get(SubCategory, seed["cleaning_id"]))
    db_session.delete(db_session.get(Category, seed["household_id"]))
    db_session.commit()

    data = client.get(f"/budgets/{created['id']}").json()
    assert [(x["category_name"], x["subcategory_name"]) for x in data["items"]] == [
        ("Food", "Dining Out"),
        ("Food", "Groceries"),
    ]


# -----------------------------
# API on PostgreSQL
# -----------------------------
def test_api_end_to_end(client, budget_payload, seed, db_session):
    response = client.post("/budgets", json=budget_payload)
    assert response.status_code == 200, response.text
    budget_id = response.json()["id"]

    for txn_date, amount, subcategory_id in [
        ("2025-04-02", "-4000", seed["groceries_id"]),
        ("2025-04-20", "-5600.50", seed["groceries_id"]),
        ("2025-04-10", "-3500", seed["dining_id"]),
    ]:
        db_session.add(
            Transaction(
                txn_date=date.fromisoformat(txn_date),
                description="test",
                amount=Decimal(amount),
                category_id=seed["food_id"],
                subcategory_id=subcategory_id,
                account_id=seed["bank_account_id"],
                user_id=1,
            )
        )
    db_session.commit()

    data = client.get(f"/budgets/{budget_id}/report", params={"as_of": "2025-04-15"}).json()
    spent = {x["subcategory_name"]: Decimal(x["spent_amount"]) for x in data["items"]}
    assert spent == {"Dining Out": Decimal("3500"), "Groceries": Decimal("9600.50"), None: Decimal("0")}
    assert data["exceeded_count"] == 1

    history = client.get(f"/budgets/{budget_id}/history", params={"count": 2, "as_of": "2025-04-15"}).json()
    assert [Decimal(x["total_spent"]) for x in history["periods"]] == [Decimal("0"), Decimal("13100.50")]

    suggestions = client.get("/budgets/suggestions", params={"months": 1, "as_of": "2025-05-01"}).json()
    assert Decimal(suggestions["categories"][0]["suggested_amount"]) == Decimal("13100.50")

    # update syncs items, duplicate name is rejected by the service (not a 500)
    body = {**budget_payload, "items": [{"category_id": seed["food_id"], "amount": "15000"}]}
    assert client.put(f"/budgets/{budget_id}", json=body).status_code == 200
    client.post("/budgets", json={**budget_payload, "name": "Other"})
    response = client.put(f"/budgets/{budget_id}", json={**body, "name": "OTHER"})
    assert response.status_code == 400

    assert [x["name"] for x in client.get("/budgets").json()] == ["Household Budget", "Other"]
    assert client.delete(f"/budgets/{budget_id}").status_code == 200
