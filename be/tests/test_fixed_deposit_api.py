from datetime import date, timedelta
from decimal import Decimal


def create_fd(client, payload, **overrides):
    body = {**payload, **overrides}
    response = client.post("/fixed-deposits", json=body)
    assert response.status_code == 200, response.text
    return response.json()


# -----------------------------
# Create
# -----------------------------
def test_create_calculates_maturity_date_and_amount(client, fd_payload):
    data = create_fd(client, fd_payload)

    assert data["id"]
    assert data["status"] == "ACTIVE"
    assert data["maturity_date"] == "2026-01-15"
    assert Decimal(data["maturity_amount"]) == Decimal("107713.59")
    assert Decimal(data["total_interest"]) == Decimal("7713.59")
    assert data["user_id"] == 1
    assert data["account_name"] == "SBI FD Account"
    assert "current_value" in data and "days_remaining" in data
    # bank name defaults from the investment account provider
    assert data["bank_name"] == "State Bank of India"


def test_maturity_values_are_derived_not_stored(client, fd_payload, db_session):
    from sqlalchemy import inspect
    from app.models.fixed_deposit import FixedDeposit

    # columns do not exist on the table / model
    columns = {c["name"] for c in inspect(db_session.get_bind()).get_columns("fixed_deposits")}
    assert {"maturity_date", "maturity_amount", "total_interest"}.isdisjoint(columns)
    assert not hasattr(FixedDeposit, "maturity_amount")

    # ...but are always present in API responses
    data = create_fd(client, fd_payload)
    assert data["maturity_date"] == "2026-01-15"
    assert Decimal(data["maturity_amount"]) == Decimal("107713.59")

    # client supplied values are simply ignored (no override)
    data = create_fd(
        client,
        fd_payload,
        fd_number="FD-X",
        maturity_date="2030-01-01",
        maturity_amount="999999",
        bank_name="SBI Main Branch",
    )
    assert data["maturity_date"] == "2026-01-15"
    assert Decimal(data["maturity_amount"]) == Decimal("107713.59")
    assert data["bank_name"] == "SBI Main Branch"


def test_create_payout_fd(client, fd_payload):
    data = create_fd(
        client,
        fd_payload,
        fd_number="FD-2002",
        interest_payout="QUARTERLY",
        principal_amount="200000",
        interest_rate="8",
    )
    assert Decimal(data["maturity_amount"]) == Decimal("200000.00")
    assert Decimal(data["total_interest"]) == Decimal("16000.00")


def test_create_rejects_duplicate_fd_number_in_same_account(client, fd_payload):
    create_fd(client, fd_payload)
    response = client.post("/fixed-deposits", json={**fd_payload, "fd_number": "fd-1001"})
    assert response.status_code == 400
    assert "already exists" in response.json()["detail"]


def test_create_rejects_account_of_another_user(client, fd_payload, seed):
    response = client.post(
        "/fixed-deposits",
        json={**fd_payload, "investment_account_id": seed["other_account_id"]},
    )
    assert response.status_code == 400
    assert response.json()["detail"] == "Investment account not found."


def test_create_validation_errors(client, fd_payload):
    # zero tenure
    response = client.post(
        "/fixed-deposits", json={**fd_payload, "tenure_months": 0, "tenure_days": 0}
    )
    assert response.status_code == 422

    # negative principal
    response = client.post("/fixed-deposits", json={**fd_payload, "principal_amount": "-5"})
    assert response.status_code == 422

    # invalid compounding
    response = client.post(
        "/fixed-deposits", json={**fd_payload, "compounding_frequency": "WEEKLY"}
    )
    assert response.status_code == 422

    # blank name
    response = client.post("/fixed-deposits", json={**fd_payload, "name": "   "})
    assert response.status_code == 422


# -----------------------------
# List / Get / Filters
# -----------------------------
def test_list_returns_enriched_rows(client, fd_payload, seed):
    create_fd(client, fd_payload)

    response = client.get("/fixed-deposits")
    assert response.status_code == 200
    rows = response.json()
    assert len(rows) == 1

    row = rows[0]
    assert row["account_name"] == "SBI FD Account"
    assert row["account_type"] == "FD"
    assert "current_value" in row
    assert "days_remaining" in row
    assert "progress_percentage" in row
    assert row["is_overdue"] in (True, False)


def test_list_is_user_scoped(client, fd_payload, db_session, seed):
    from app.models.fixed_deposit import FixedDeposit
    import uuid

    # FD belonging to another user inserted directly
    db_session.add(
        FixedDeposit(
            id=uuid.uuid4(),
            investment_account_id=uuid.UUID(seed["other_account_id"]),
            name="Other user FD",
            principal_amount=Decimal("5000"),
            interest_rate=Decimal("6"),
            tenure_months=6,
            tenure_days=0,
            start_date=date(2025, 1, 1),
            status="ACTIVE",
            user_id=2,
        )
    )
    db_session.commit()

    create_fd(client, fd_payload)
    rows = client.get("/fixed-deposits").json()
    assert [r["name"] for r in rows] == ["SBI 1 Year FD"]


def test_list_filters_by_status_and_search(client, fd_payload):
    first = create_fd(client, fd_payload)
    create_fd(client, fd_payload, name="HDFC Tax Saver", fd_number="FD-9")

    client.put(f"/fixed-deposits/{first['id']}/status", json={"status": "CLOSED"})

    assert len(client.get("/fixed-deposits?status=ACTIVE").json()) == 1
    assert len(client.get("/fixed-deposits?status=CLOSED").json()) == 1
    assert client.get("/fixed-deposits?search=hdfc").json()[0]["name"] == "HDFC Tax Saver"
    assert client.get("/fixed-deposits?search=FD-1001").json()[0]["name"] == "SBI 1 Year FD"


def test_list_filters_by_account(client, fd_payload, seed):
    create_fd(client, fd_payload)
    assert len(client.get(f"/fixed-deposits?account_id={seed['account_id']}").json()) == 1
    assert len(client.get(f"/fixed-deposits?account_id={seed['other_account_id']}").json()) == 0


def test_get_by_id_and_not_found(client, fd_payload):
    created = create_fd(client, fd_payload)

    response = client.get(f"/fixed-deposits/{created['id']}")
    assert response.status_code == 200
    assert response.json()["name"] == "SBI 1 Year FD"
    assert response.json()["account_name"] == "SBI FD Account"

    response = client.get("/fixed-deposits/00000000-0000-0000-0000-000000000000")
    assert response.status_code == 404


# -----------------------------
# Update
# -----------------------------
def test_update_recalculates(client, fd_payload):
    created = create_fd(client, fd_payload)

    response = client.put(
        f"/fixed-deposits/{created['id']}",
        json={**fd_payload, "interest_rate": "7", "tenure_months": 24, "compounding_frequency": "YEARLY"},
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["maturity_date"] == "2027-01-15"
    assert Decimal(data["maturity_amount"]) == Decimal("114490.00")


def test_update_duplicate_and_not_found(client, fd_payload):
    create_fd(client, fd_payload)
    second = create_fd(client, fd_payload, fd_number="FD-2")

    response = client.put(f"/fixed-deposits/{second['id']}", json=fd_payload)
    assert response.status_code == 400

    response = client.put(
        "/fixed-deposits/00000000-0000-0000-0000-000000000000", json=fd_payload
    )
    assert response.status_code == 404


# -----------------------------
# Status
# -----------------------------
def test_mark_matured_defaults_closed_amount_to_maturity_amount(client, fd_payload):
    created = create_fd(client, fd_payload)

    response = client.put(
        f"/fixed-deposits/{created['id']}/status",
        json={"status": "MATURED", "closed_date": "2026-01-15"},
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["status"] == "MATURED"
    assert data["closed_date"] == "2026-01-15"
    assert Decimal(data["closed_amount"]) == Decimal("107713.59")


def test_premature_close_with_amount_and_reopen(client, fd_payload):
    created = create_fd(client, fd_payload)

    response = client.put(
        f"/fixed-deposits/{created['id']}/status",
        json={"status": "CLOSED", "closed_amount": "102500.50", "remarks": "Needed cash"},
    )
    data = response.json()
    assert data["status"] == "CLOSED"
    assert Decimal(data["closed_amount"]) == Decimal("102500.50")
    assert data["remarks"] == "Needed cash"
    assert data["closed_date"] is not None

    response = client.put(f"/fixed-deposits/{created['id']}/status", json={"status": "ACTIVE"})
    data = response.json()
    assert data["status"] == "ACTIVE"
    assert data["closed_amount"] is None
    assert data["closed_date"] is None


def test_invalid_status_rejected(client, fd_payload):
    created = create_fd(client, fd_payload)
    response = client.put(f"/fixed-deposits/{created['id']}/status", json={"status": "LOST"})
    assert response.status_code == 422


# -----------------------------
# Delete
# -----------------------------
def test_delete(client, fd_payload):
    created = create_fd(client, fd_payload)

    response = client.delete(f"/fixed-deposits/{created['id']}")
    assert response.status_code == 200
    assert response.json()["message"] == "Fixed deposit deleted successfully"

    assert client.get("/fixed-deposits").json() == []
    assert client.delete(f"/fixed-deposits/{created['id']}").status_code == 404


# -----------------------------
# Summary
# -----------------------------
def test_summary(client, fd_payload):
    today = date.today()
    # 100000 @ 7.5, started a month ago -> active for ~11 more months
    create_fd(client, fd_payload, start_date=(today - timedelta(days=30)).isoformat())
    create_fd(
        client,
        fd_payload,
        fd_number="FD-SOON",
        principal_amount="50000",
        interest_rate="6.5",
        tenure_months=0,
        tenure_days=100,
        start_date=(today - timedelta(days=90)).isoformat(),  # matures in 10 days
    )
    overdue = create_fd(
        client,
        fd_payload,
        fd_number="FD-OLD",
        principal_amount="10000",
        start_date="2020-01-01",
    )
    closed = create_fd(client, fd_payload, fd_number="FD-CLOSED", principal_amount="999")
    client.put(f"/fixed-deposits/{closed['id']}/status", json={"status": "CLOSED"})

    summary = client.get("/fixed-deposits/summary").json()

    assert summary["total_deposits"] == 4
    assert summary["active_count"] == 3
    assert summary["closed_count"] == 1
    assert summary["maturing_soon_count"] == 1
    assert summary["overdue_count"] == 1
    assert Decimal(summary["total_principal"]) == Decimal("160000.00")
    # weighted average: (100000*7.5 + 50000*6.5 + 10000*7.5) / 160000
    assert Decimal(summary["average_interest_rate"]) == Decimal("7.19")
    assert Decimal(summary["total_current_value"]) > Decimal("160000")

    # overdue row is flagged in the list as well
    rows = {r["id"]: r for r in client.get("/fixed-deposits").json()}
    assert rows[overdue["id"]]["is_overdue"] is True
    assert rows[overdue["id"]]["days_remaining"] < 0


# -----------------------------
# Calculator
# -----------------------------
def test_calculate_endpoint(client):
    response = client.post(
        "/fixed-deposits/calculate",
        json={
            "principal_amount": "100000",
            "interest_rate": "7.5",
            "tenure_months": 12,
            "tenure_days": 0,
            "compounding_frequency": "QUARTERLY",
            "interest_payout": "CUMULATIVE",
            "start_date": "2025-01-15",
        },
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["maturity_date"] == "2026-01-15"
    assert Decimal(data["maturity_amount"]) == Decimal("107713.59")
    assert data["total_days"] == 365


def test_list_is_ordered_by_derived_maturity_date(client, fd_payload):
    create_fd(client, fd_payload, name="Long", fd_number="L", tenure_months=36)
    create_fd(client, fd_payload, name="Short", fd_number="S", tenure_months=0, tenure_days=90)
    create_fd(client, fd_payload, name="Medium", fd_number="M", tenure_months=12)

    rows = client.get("/fixed-deposits").json()
    assert [r["name"] for r in rows] == ["Short", "Medium", "Long"]
    assert [r["maturity_date"] for r in rows] == ["2025-04-15", "2026-01-15", "2028-01-15"]
