import uuid
from datetime import date, timedelta
from decimal import Decimal

from dateutil.relativedelta import relativedelta

from app.models.liability import Liability
from app.services.liability_service import LiabilityService

API = "/liabilities"


def create_liability(client, payload, **overrides):
    response = client.post(API, json={**payload, **overrides})
    assert response.status_code == 200, response.text
    return response.json()


def add_payment(client, liability_id, **body):
    response = client.post(f"{API}/{liability_id}/payments", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def borrowed_payload(**overrides):
    """Money borrowed from a friend - no interest, no EMI schedule."""
    return {
        "name": "Borrowed from Rahul",
        "liability_type": "BORROWED",
        "lender_name": "Rahul",
        "principal_amount": "50000",
        "start_date": "2025-03-01",
        **overrides,
    }


def add_other_user_liability(db_session, **overrides):
    item = Liability(
        **{
            "name": "Other user loan",
            "liability_type": "PERSONAL_LOAN",
            "principal_amount": Decimal("100000"),
            "interest_rate": Decimal("12"),
            "interest_type": "REDUCING",
            "start_date": date(2025, 1, 1),
            "tenure_months": 12,
            "first_emi_date": date(2025, 2, 1),
            "status": "ACTIVE",
            "user_id": 2,
            **overrides,
        }
    )
    db_session.add(item)
    db_session.commit()
    return item


# -----------------------------
# Create
# -----------------------------
def test_create_returns_terms_and_derived_schedule(client, liability_payload):
    data = create_liability(client, liability_payload)

    assert data["id"]
    assert data["name"] == "SBI Home Loan"
    assert data["liability_type"] == "HOME_LOAN"
    assert data["lender_name"] == "State Bank of India"
    assert data["account_number"] == "HL-1001"
    assert Decimal(data["principal_amount"]) == Decimal("1000000")
    assert Decimal(data["interest_rate"]) == Decimal("8.5")
    assert data["interest_type"] == "REDUCING"
    assert data["start_date"] == "2025-01-10"
    assert data["tenure_months"] == 240
    assert data["first_emi_date"] == "2025-02-05"
    assert data["emi_amount"] is None
    assert data["status"] == "ACTIVE"
    assert data["closed_date"] is None
    assert data["remarks"] == "Flat 101"
    assert data["user_id"] == 1

    # derived from the terms
    assert data["has_schedule"] is True
    assert Decimal(data["monthly_emi"]) == Decimal("8678.24")
    assert data["end_date"] == "2045-01-05"
    assert Decimal(data["total_interest"]) == Decimal("1082772.87")
    assert Decimal(data["total_payable"]) == Decimal("2082772.87")

    # nothing paid yet
    assert data["payments_count"] == 0
    assert data["emi_paid_count"] == 0
    assert Decimal(data["total_paid"]) == Decimal("0")
    assert Decimal(data["outstanding_principal"]) == Decimal("1000000")
    assert Decimal(data["progress_percentage"]) == Decimal("0")
    assert data["is_fully_paid"] is False
    assert data["last_payment_date"] is None
    assert data["next_due_date"] == "2025-02-05"
    assert data["remaining_emis"] == 240
    assert Decimal(data["remaining_interest"]) == Decimal("1082772.87")
    assert data["projected_end_date"] == "2045-01-05"


def test_derived_values_are_not_stored(client, liability_payload, db_session):
    from sqlalchemy import inspect

    columns = {c["name"] for c in inspect(db_session.get_bind()).get_columns("liabilities")}
    assert {"outstanding_principal", "monthly_emi", "next_due_date", "end_date"}.isdisjoint(columns)

    # client supplied values are simply ignored
    data = create_liability(
        client,
        liability_payload,
        outstanding_principal="1",
        monthly_emi="1",
        status="CLOSED",
        user_id=2,
    )
    assert Decimal(data["outstanding_principal"]) == Decimal("1000000")
    assert Decimal(data["monthly_emi"]) == Decimal("8678.24")
    assert data["status"] == "ACTIVE"
    assert data["user_id"] == 1


def test_first_emi_date_defaults_to_one_month_after_start(client, liability_payload):
    payload = {k: v for k, v in liability_payload.items() if k != "first_emi_date"}
    data = create_liability(client, payload, start_date="2025-01-31")
    assert data["first_emi_date"] == "2025-02-28"


def test_lender_emi_is_used_instead_of_the_calculated_one(client, liability_payload):
    # lender rounds the EMI up to 9000 - loan is repaid sooner
    data = create_liability(client, liability_payload, emi_amount="9000")

    assert Decimal(data["emi_amount"]) == Decimal("9000")
    assert Decimal(data["monthly_emi"]) == Decimal("9000")
    assert data["remaining_emis"] < 240
    assert data["end_date"] < "2045-01-05"


def test_emi_without_tenure_still_has_a_schedule(client):
    data = create_liability(
        client,
        borrowed_payload(emi_amount="10000", interest_rate="0"),
    )
    assert data["has_schedule"] is True
    assert data["tenure_months"] is None
    assert data["first_emi_date"] == "2025-04-01"
    assert data["remaining_emis"] == 5
    assert data["end_date"] == "2025-08-01"
    assert Decimal(data["total_interest"]) == Decimal("0")


def test_liability_without_schedule(client):
    # a first EMI date without a schedule is dropped
    data = create_liability(client, borrowed_payload(first_emi_date="2025-04-01"))

    assert data["has_schedule"] is False
    assert data["first_emi_date"] is None
    assert Decimal(data["interest_rate"]) == Decimal("0")
    assert data["interest_type"] == "REDUCING"
    for key in (
        "monthly_emi", "end_date", "total_interest", "total_payable", "next_due_date",
        "days_to_next_due", "remaining_emis", "remaining_interest", "projected_end_date",
    ):
        assert data[key] is None, key
    assert data["overdue_emis"] == 0
    assert data["is_overdue"] is False
    assert Decimal(data["outstanding_principal"]) == Decimal("50000")


def test_flat_interest_loan(client):
    data = create_liability(
        client,
        borrowed_payload(
            name="Bike loan",
            liability_type="VEHICLE_LOAN",
            principal_amount="100000",
            interest_rate="10",
            interest_type="FLAT",
            tenure_months=12,
        ),
    )
    assert Decimal(data["monthly_emi"]) == Decimal("9166.67")
    assert data["remaining_emis"] == 12


def test_text_fields_are_trimmed_and_amounts_rounded(client, liability_payload):
    data = create_liability(
        client,
        liability_payload,
        name="  Home  ",
        lender_name="   ",
        account_number=" HL-9 ",
        remarks="",
        principal_amount="1000.555",
        interest_rate="8.12345",
        tenure_months=12,
    )
    assert data["name"] == "Home"
    assert data["lender_name"] is None
    assert data["account_number"] == "HL-9"
    assert data["remarks"] is None
    assert Decimal(data["principal_amount"]) == Decimal("1000.56")
    assert Decimal(data["interest_rate"]) == Decimal("8.123")


def test_every_liability_type_can_be_created(client, liability_payload):
    for liability_type in (
        "HOME_LOAN", "VEHICLE_LOAN", "PERSONAL_LOAN", "EDUCATION_LOAN", "GOLD_LOAN",
        "LOAN_AGAINST_PROPERTY", "CREDIT_CARD", "BORROWED", "OTHER",
    ):
        data = create_liability(client, liability_payload, name=liability_type, liability_type=liability_type)
        assert data["liability_type"] == liability_type


# -----------------------------
# Create - validation (422)
# -----------------------------
def test_create_rejects_invalid_payloads(client, liability_payload):
    invalid = [
        {"name": ""},
        {"name": "   "},
        {"name": "x" * 151},
        {"liability_type": "MORTGAGE"},
        {"liability_type": None},
        {"principal_amount": "0"},
        {"principal_amount": "0.001"},
        {"principal_amount": "-1"},
        {"principal_amount": None},
        {"interest_rate": "-0.5"},
        {"interest_rate": "100.5"},
        {"interest_type": "COMPOUND"},
        {"start_date": None},
        {"tenure_months": 0},
        {"tenure_months": 601},
        {"first_emi_date": "2025-01-09"},
        {"emi_amount": "0"},
        {"emi_amount": "-10"},
        # does not even cover the interest
        {"emi_amount": "7000"},
        # would take more than 50 years
        {"emi_amount": "7090"},
    ]
    for override in invalid:
        response = client.post(API, json={**liability_payload, **override})
        assert response.status_code == 422, (override, response.text)


def test_validation_messages(client, liability_payload):
    def message(**override):
        response = client.post(API, json={**liability_payload, **override})
        assert response.status_code == 422
        return response.json()["detail"][0]["msg"]

    assert "Name is required" in message(name="   ")
    assert "liability_type must be one of" in message(liability_type="MORTGAGE")
    assert "interest_type must be one of" in message(interest_type="COMPOUND")
    assert "First EMI date must be on or after start date" in message(first_emi_date="2025-01-09")
    assert "EMI amount must be greater than the monthly interest of 7083.33" in message(emi_amount="7000")
    assert "within 600 months" in message(emi_amount="7090")


# -----------------------------
# Create - business rules (400)
# -----------------------------
def test_create_rejects_duplicate_name_case_insensitive(client, liability_payload):
    create_liability(client, liability_payload)
    response = client.post(API, json={**liability_payload, "name": "sbi home LOAN"})
    assert response.status_code == 400
    assert response.json()["detail"] == "Liability sbi home LOAN already exists."


def test_name_of_another_user_is_not_a_duplicate(client, liability_payload, db_session):
    add_other_user_liability(db_session, name="SBI Home Loan")
    create_liability(client, liability_payload)


def test_duplicate_check_is_not_a_pattern_match(client, liability_payload):
    create_liability(client, liability_payload, name="Loan_1")
    # "_" would match any character with ilike
    create_liability(client, liability_payload, name="LoanX1")


# -----------------------------
# List / Get / Filters
# -----------------------------
def test_get_by_id_and_not_found(client, liability_payload, db_session):
    created = create_liability(client, liability_payload)

    response = client.get(f"{API}/{created['id']}")
    assert response.status_code == 200
    assert response.json()["name"] == "SBI Home Loan"
    assert Decimal(response.json()["monthly_emi"]) == Decimal("8678.24")

    assert client.get(f"{API}/{uuid.uuid4()}").status_code == 404

    other = add_other_user_liability(db_session)
    response = client.get(f"{API}/{other.id}")
    assert response.status_code == 404
    assert response.json()["detail"] == "Liability not found"


def test_list_is_user_scoped(client, liability_payload, db_session):
    add_other_user_liability(db_session)
    create_liability(client, liability_payload)

    assert [x["name"] for x in client.get(API).json()] == ["SBI Home Loan"]


def test_list_filters(client, liability_payload):
    home = create_liability(client, liability_payload)
    create_liability(client, borrowed_payload())
    create_liability(
        client,
        liability_payload,
        name="HDFC Car Loan",
        liability_type="VEHICLE_LOAN",
        lender_name="HDFC Bank",
        account_number="CL-77",
        tenure_months=60,
    )
    client.put(f"{API}/{home['id']}/status", json={"status": "CLOSED", "closed_date": "2025-06-01"})

    def names(**params):
        return sorted(x["name"] for x in client.get(API, params=params).json())

    assert names(status="ACTIVE") == ["Borrowed from Rahul", "HDFC Car Loan"]
    assert names(status="CLOSED") == ["SBI Home Loan"]
    assert names(liability_type="VEHICLE_LOAN") == ["HDFC Car Loan"]
    # name / lender / account number
    assert names(search="rahul") == ["Borrowed from Rahul"]
    assert names(search="hdfc bank") == ["HDFC Car Loan"]
    assert names(search="CL-7") == ["HDFC Car Loan"]
    assert names(search="nothing") == []


def test_list_order_active_first_soonest_due_first(client, liability_payload):
    create_liability(client, liability_payload, name="Due Mar", first_emi_date="2025-03-01")
    create_liability(client, liability_payload, name="Due Feb", first_emi_date="2025-02-01")
    create_liability(client, borrowed_payload(name="No schedule"))
    closed = create_liability(client, liability_payload, name="Closed", first_emi_date="2025-01-15")
    client.put(f"{API}/{closed['id']}/status", json={"status": "CLOSED"})

    assert [x["name"] for x in client.get(API).json()] == ["Due Feb", "Due Mar", "No schedule", "Closed"]


# -----------------------------
# Due dates / overdue (today injected)
# -----------------------------
def get_model(db_session, liability_id):
    db_session.expire_all()
    return db_session.get(Liability, uuid.UUID(str(liability_id)))


def test_next_due_and_overdue_emis(client, liability_payload, db_session):
    created = create_liability(client, liability_payload)
    item = get_model(db_session, created["id"])

    # before the first EMI
    data = LiabilityService.map_liability(item, today=date(2025, 1, 20))
    assert data["next_due_date"] == date(2025, 2, 5)
    assert data["days_to_next_due"] == 16
    assert (data["overdue_emis"], data["is_overdue"], data["is_due_soon"]) == (0, False, False)

    # within a week of the due date
    data = LiabilityService.map_liability(item, today=date(2025, 1, 29))
    assert (data["days_to_next_due"], data["is_due_soon"], data["is_overdue"]) == (7, True, False)

    # due today is not overdue yet
    data = LiabilityService.map_liability(item, today=date(2025, 2, 5))
    assert (data["days_to_next_due"], data["is_due_soon"], data["is_overdue"]) == (0, True, False)

    # the day after
    data = LiabilityService.map_liability(item, today=date(2025, 2, 6))
    assert (data["overdue_emis"], data["is_overdue"], data["is_due_soon"]) == (1, True, False)
    assert data["days_to_next_due"] == -1

    # three instalments missed
    data = LiabilityService.map_liability(item, today=date(2025, 4, 20))
    assert data["overdue_emis"] == 3
    assert data["next_due_date"] == date(2025, 2, 5)


def test_paid_emis_move_the_next_due_date(client, liability_payload, db_session):
    created = create_liability(client, liability_payload)
    add_payment(client, created["id"], payment_date="2025-02-05", amount="8678.24")
    add_payment(client, created["id"], payment_date="2025-03-05", amount="8678.24")

    data = LiabilityService.map_liability(get_model(db_session, created["id"]), today=date(2025, 4, 20))
    assert data["next_due_date"] == date(2025, 4, 5)
    assert data["overdue_emis"] == 1
    assert data["remaining_emis"] == 238


def test_overdue_flags_through_the_api(client, liability_payload):
    today = date.today()
    create_liability(client, liability_payload, name="Overdue", start_date="2020-01-01", first_emi_date="2020-02-01")
    create_liability(
        client,
        liability_payload,
        name="Due soon",
        start_date=(today - timedelta(days=20)).isoformat(),
        first_emi_date=(today + timedelta(days=3)).isoformat(),
    )
    rows = {x["name"]: x for x in client.get(API).json()}

    assert rows["Overdue"]["is_overdue"] is True
    assert rows["Overdue"]["overdue_emis"] > 60
    assert rows["Due soon"]["is_due_soon"] is True
    assert rows["Due soon"]["days_to_next_due"] == 3


# -----------------------------
# Update
# -----------------------------
def test_update_recalculates(client, liability_payload):
    created = create_liability(client, liability_payload)

    response = client.put(
        f"{API}/{created['id']}",
        json={**liability_payload, "tenure_months": 120, "interest_rate": "9", "name": "Home Loan"},
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["id"] == created["id"]
    assert data["name"] == "Home Loan"
    assert data["remaining_emis"] == 120
    assert data["end_date"] == "2035-01-05"
    assert Decimal(data["monthly_emi"]) > Decimal("8678.24")


def test_update_can_remove_the_schedule(client, liability_payload):
    created = create_liability(client, liability_payload)
    payload = {**liability_payload, "tenure_months": None}
    data = client.put(f"{API}/{created['id']}", json=payload).json()
    assert data["has_schedule"] is False
    assert data["first_emi_date"] is None


def test_update_duplicate_and_not_found(client, liability_payload):
    create_liability(client, liability_payload)
    second = create_liability(client, liability_payload, name="Second")

    response = client.put(f"{API}/{second['id']}", json={**liability_payload, "name": "SBI HOME LOAN"})
    assert response.status_code == 400

    # keeping its own name is fine
    assert client.put(f"{API}/{second['id']}", json={**liability_payload, "name": "second"}).status_code == 200

    response = client.put(f"{API}/{uuid.uuid4()}", json=liability_payload)
    assert response.status_code == 404


def test_update_rejects_terms_that_break_recorded_payments(client, liability_payload):
    created = create_liability(client, liability_payload)
    add_payment(client, created["id"], payment_date="2025-03-01", payment_type="PREPAYMENT", amount="600000")

    # principal lower than what was already repaid
    response = client.put(f"{API}/{created['id']}", json={**liability_payload, "principal_amount": "500000"})
    assert response.status_code == 400
    assert "exceeds the outstanding principal" in response.json()["detail"]

    # start date after a payment
    response = client.put(
        f"{API}/{created['id']}",
        json={**liability_payload, "start_date": "2025-03-02", "first_emi_date": "2025-04-05"},
    )
    assert response.status_code == 400
    assert response.json()["detail"] == "Payments exist before the start date."

    # nothing was changed
    data = client.get(f"{API}/{created['id']}").json()
    assert Decimal(data["principal_amount"]) == Decimal("1000000")
    assert data["start_date"] == "2025-01-10"


# -----------------------------
# Status
# -----------------------------
def test_close_and_reopen(client, liability_payload):
    created = create_liability(client, liability_payload)

    response = client.put(
        f"{API}/{created['id']}/status",
        json={"status": "CLOSED", "closed_date": "2025-12-31", "remarks": "Foreclosed"},
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["status"] == "CLOSED"
    assert data["closed_date"] == "2025-12-31"
    assert data["remarks"] == "Foreclosed"
    # nothing is due on a closed liability
    assert data["next_due_date"] is None
    assert data["is_overdue"] is False
    assert data["remaining_emis"] == 0

    data = client.put(f"{API}/{created['id']}/status", json={"status": "ACTIVE"}).json()
    assert data["status"] == "ACTIVE"
    assert data["closed_date"] is None
    # remarks are kept when not sent
    assert data["remarks"] == "Foreclosed"
    assert data["next_due_date"] == "2025-02-05"


def test_close_defaults_to_today(client, liability_payload):
    created = create_liability(client, liability_payload)
    data = client.put(f"{API}/{created['id']}/status", json={"status": "CLOSED"}).json()
    assert data["closed_date"] == date.today().isoformat()


def test_status_errors(client, liability_payload):
    created = create_liability(client, liability_payload)

    response = client.put(f"{API}/{created['id']}/status", json={"status": "PAID"})
    assert response.status_code == 422

    response = client.put(f"{API}/{created['id']}/status", json={"status": "CLOSED", "closed_date": "2025-01-09"})
    assert response.status_code == 400
    assert response.json()["detail"] == "Closed date must be on or after start date."

    response = client.put(f"{API}/{uuid.uuid4()}/status", json={"status": "CLOSED"})
    assert response.status_code == 404


# -----------------------------
# Delete
# -----------------------------
def test_delete_removes_liability_and_payments(client, liability_payload, db_session):
    from app.models.liability import LiabilityPayment

    created = create_liability(client, liability_payload)
    add_payment(client, created["id"], payment_date="2025-02-05", amount="8678.24")

    response = client.delete(f"{API}/{created['id']}")
    assert response.status_code == 200
    assert response.json()["message"] == "Liability deleted successfully"

    assert client.get(API).json() == []
    db_session.expire_all()
    assert db_session.query(LiabilityPayment).count() == 0
    assert client.delete(f"{API}/{created['id']}").status_code == 404


def test_cannot_delete_liability_of_another_user(client, db_session):
    other = add_other_user_liability(db_session)
    assert client.delete(f"{API}/{other.id}").status_code == 404
    db_session.expire_all()
    assert db_session.get(Liability, other.id) is not None


# -----------------------------
# Summary
# -----------------------------
def test_summary(client, liability_payload, db_session):
    home = create_liability(client, liability_payload)
    add_payment(client, home["id"], payment_date="2025-02-05", amount="8678.24")
    add_payment(client, home["id"], payment_date="2025-02-10", payment_type="CHARGES", amount="500")

    create_liability(
        client,
        liability_payload,
        name="Car Loan",
        liability_type="VEHICLE_LOAN",
        principal_amount="500000",
        interest_rate="10.5",
        tenure_months=60,
    )
    create_liability(client, borrowed_payload())

    closed = create_liability(client, liability_payload, name="Old Loan", principal_amount="999")
    client.put(f"{API}/{closed['id']}/status", json={"status": "CLOSED"})

    add_other_user_liability(db_session)

    data = LiabilityService.get_summary(db_session, 1, today=date(2025, 2, 20))

    assert data["total_liabilities"] == 4
    assert data["active_count"] == 3
    assert data["closed_count"] == 1
    # car loan EMI of 5 Feb not paid
    assert data["overdue_count"] == 1
    assert data["due_soon_count"] == 0

    # amounts cover active liabilities only
    assert data["total_principal"] == Decimal("1550000.00")
    # 1000000 - 1594.91 principal of the first EMI
    assert data["total_outstanding"] == Decimal("1548405.09")
    assert data["total_principal_paid"] == Decimal("1594.91")
    assert data["total_interest_paid"] == Decimal("7083.33")
    assert data["total_charges_paid"] == Decimal("500.00")
    assert data["total_paid"] == Decimal("9178.24")
    # home 8678.24 + car 10746.96 (borrowed money has no EMI)
    assert data["total_monthly_emi"] == Decimal("19425.20")
    assert data["total_remaining_interest"] > Decimal("1000000")
    # (998405.09 * 8.5 + 500000 * 10.5 + 50000 * 0) / 1548405.09
    assert data["average_interest_rate"] == Decimal("8.87")

    assert data["by_type"] == [
        {
            "liability_type": "HOME_LOAN",
            "count": 1,
            "total_outstanding": Decimal("998405.09"),
            "total_monthly_emi": Decimal("8678.24"),
        },
        {
            "liability_type": "VEHICLE_LOAN",
            "count": 1,
            "total_outstanding": Decimal("500000.00"),
            "total_monthly_emi": Decimal("10746.96"),
        },
        {
            "liability_type": "BORROWED",
            "count": 1,
            "total_outstanding": Decimal("50000.00"),
            "total_monthly_emi": Decimal("0.00"),
        },
    ]


def test_summary_endpoint_and_type_filter(client, liability_payload):
    create_liability(client, liability_payload)
    create_liability(client, borrowed_payload())

    data = client.get(f"{API}/summary").json()
    assert data["total_liabilities"] == 2
    assert Decimal(data["total_outstanding"]) == Decimal("1050000")

    data = client.get(f"{API}/summary", params={"liability_type": "BORROWED"}).json()
    assert data["total_liabilities"] == 1
    assert Decimal(data["total_outstanding"]) == Decimal("50000")
    assert [x["liability_type"] for x in data["by_type"]] == ["BORROWED"]


def test_summary_without_liabilities(client):
    data = client.get(f"{API}/summary").json()
    assert data["total_liabilities"] == 0
    assert Decimal(data["total_outstanding"]) == Decimal("0")
    assert Decimal(data["average_interest_rate"]) == Decimal("0")
    assert data["by_type"] == []


def test_fully_paid_loan_has_no_emi_in_the_summary(client, liability_payload):
    created = create_liability(client, liability_payload, principal_amount="10000", tenure_months=12)
    add_payment(client, created["id"], payment_date="2025-02-01", payment_type="PREPAYMENT", amount="10000")

    data = client.get(f"{API}/{created['id']}").json()
    assert data["is_fully_paid"] is True
    assert Decimal(data["progress_percentage"]) == Decimal("100")
    assert data["next_due_date"] is None
    assert data["remaining_emis"] == 0

    summary = client.get(f"{API}/summary").json()
    assert Decimal(summary["total_monthly_emi"]) == Decimal("0")


# -----------------------------
# Calculator
# -----------------------------
def test_calculate_endpoint(client):
    response = client.post(
        f"{API}/calculate",
        json={
            "principal_amount": "500000",
            "interest_rate": "10.5",
            "tenure_months": 60,
            "start_date": "2025-01-15",
        },
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert Decimal(data["emi_amount"]) == Decimal("10746.96")
    assert data["instalments"] == 60
    assert data["first_emi_date"] == "2025-02-15"
    assert data["end_date"] == "2030-01-15"
    assert Decimal(data["total_payable"]) == Decimal("500000") + Decimal(data["total_interest"])
    assert len(data["rows"]) == 60

    first = data["rows"][0]
    assert first["instalment_number"] == 1
    assert first["due_date"] == "2025-02-15"
    # 500000 * 10.5% / 12
    assert Decimal(first["interest_amount"]) == Decimal("4375.00")
    assert Decimal(data["rows"][-1]["closing_balance"]) == Decimal("0")


def test_calculate_validation(client):
    body = {"principal_amount": "500000", "interest_rate": "10.5", "tenure_months": 60, "start_date": "2025-01-15"}
    for override in (
        {"principal_amount": "0"},
        {"tenure_months": 0},
        {"tenure_months": None},
        {"interest_type": "X"},
        {"first_emi_date": "2025-01-14"},
    ):
        response = client.post(f"{API}/calculate", json={**body, **override})
        assert response.status_code == 422, override


# -----------------------------
# Schedule
# -----------------------------
def test_schedule_of_a_new_loan_is_the_full_schedule(client, liability_payload):
    created = create_liability(client, liability_payload)

    response = client.get(f"{API}/{created['id']}/schedule")
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["liability_id"] == created["id"]
    assert data["name"] == "SBI Home Loan"
    assert Decimal(data["monthly_emi"]) == Decimal("8678.24")
    assert Decimal(data["outstanding_principal"]) == Decimal("1000000")
    assert data["instalments"] == 240
    assert len(data["rows"]) == 240
    assert data["end_date"] == "2045-01-05"
    assert Decimal(data["total_interest"]) == Decimal("1082772.87")


def test_schedule_after_payments_and_prepayment(client, liability_payload):
    created = create_liability(client, liability_payload)
    add_payment(client, created["id"], payment_date="2025-02-05", amount="8678.24")
    add_payment(client, created["id"], payment_date="2025-02-20", payment_type="PREPAYMENT", amount="200000")

    data = client.get(f"{API}/{created['id']}/schedule").json()

    # 1000000 - 1594.91 - 200000
    assert Decimal(data["outstanding_principal"]) == Decimal("798405.09")
    first = data["rows"][0]
    assert first["instalment_number"] == 2
    assert first["due_date"] == "2025-03-05"
    assert Decimal(first["opening_balance"]) == Decimal("798405.09")
    # the EMI stays, the tenure gets shorter
    assert Decimal(first["emi_amount"]) == Decimal("8678.24")
    assert data["instalments"] < 239
    assert data["end_date"] < "2045-01-05"

    liability = client.get(f"{API}/{created['id']}").json()
    assert liability["remaining_emis"] == data["instalments"]
    assert liability["projected_end_date"] == data["end_date"]
    assert liability["remaining_interest"] == data["total_interest"]
    # the planned schedule (as per the loan terms) does not change
    assert liability["end_date"] == "2045-01-05"


def test_schedule_errors(client, liability_payload):
    created = create_liability(client, borrowed_payload())
    response = client.get(f"{API}/{created['id']}/schedule")
    assert response.status_code == 400
    assert response.json()["detail"] == "Liability has no EMI schedule. Set the tenure or EMI amount."

    assert client.get(f"{API}/{uuid.uuid4()}/schedule").status_code == 404


def test_schedule_of_a_closed_liability_is_empty(client, liability_payload):
    created = create_liability(client, liability_payload)
    client.put(f"{API}/{created['id']}/status", json={"status": "CLOSED"})

    data = client.get(f"{API}/{created['id']}/schedule").json()
    assert data["rows"] == []
    assert data["instalments"] == 0
    assert data["end_date"] is None


def test_due_dates_follow_month_end(client, liability_payload):
    created = create_liability(
        client,
        liability_payload,
        start_date="2025-01-01",
        first_emi_date="2025-01-31",
        tenure_months=4,
    )
    rows = client.get(f"{API}/{created['id']}/schedule").json()["rows"]
    assert [r["due_date"] for r in rows] == ["2025-01-31", "2025-02-28", "2025-03-31", "2025-04-30"]


def test_end_date_is_tenure_months_after_first_emi(client, liability_payload):
    created = create_liability(client, liability_payload, tenure_months=36)
    first = date.fromisoformat(created["first_emi_date"])
    assert created["end_date"] == (first + relativedelta(months=35)).isoformat()
