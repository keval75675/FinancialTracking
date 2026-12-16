from datetime import date
from decimal import Decimal

from app.models.liability import Liability
from app.services.liability_overview_service import LiabilityOverviewService

API = "/financial-overview/liabilities"


# -----------------------------
# Helpers
# -----------------------------
def liabilities(client):
    response = client.get(API)
    assert response.status_code == 200, response.text
    return response.json()


def dec(value):
    return Decimal(value) if value is not None else None


def create_liability(client, payload, **overrides):
    response = client.post("/liabilities", json={**payload, **overrides})
    assert response.status_code == 200, response.text
    return response.json()


def add_payment(client, liability_id, **body):
    response = client.post(f"/liabilities/{liability_id}/payments", json=body)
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


def car_loan_payload():
    return {
        "name": "HDFC Car Loan",
        "liability_type": "VEHICLE_LOAN",
        "lender_name": "HDFC Bank",
        "principal_amount": "500000",
        "interest_rate": "9.5",
        "interest_type": "REDUCING",
        "start_date": "2025-01-01",
        "tenure_months": 36,
        "first_emi_date": "2025-02-01",
    }


def point(timeline, label):
    return next(x for x in timeline["points"] if x["label"] == label)


# -----------------------------
# Summary / loans
# -----------------------------
def test_totals_match_the_liabilities_page(client, seed, liability_payload):
    home = create_liability(client, liability_payload)
    add_payment(client, home["id"], payment_date="2025-02-05", payment_type="EMI", amount=home["monthly_emi"])
    add_payment(client, home["id"], payment_date="2025-03-05", payment_type="PREPAYMENT", amount="50000")
    create_liability(client, car_loan_payload())
    create_liability(client, borrowed_payload())

    summary = liabilities(client)["summary"]
    page = client.get("/liabilities/summary").json()

    assert summary["active_count"] == page["active_count"] == 3
    for key, page_key in [
        ("total_borrowed", "total_principal"),
        ("total_outstanding", "total_outstanding"),
        ("principal_repaid", "total_principal_paid"),
        ("interest_paid", "total_interest_paid"),
        ("total_monthly_emi", "total_monthly_emi"),
        ("remaining_interest", "total_remaining_interest"),
        ("average_interest_rate", "average_interest_rate"),
    ]:
        assert dec(summary[key]) == dec(page[page_key]), key

    assert dec(summary["lifetime_interest"]) == dec(summary["interest_paid"]) + dec(summary["remaining_interest"])
    assert dec(summary["repaid_percentage"]) == (
        dec(summary["principal_repaid"]) * 100 / dec(summary["total_borrowed"])
    ).quantize(Decimal("0.01"))
    # the borrowed money has no schedule - no debt free date yet
    assert summary["open_ended_count"] == 1
    assert summary["debt_free_date"] is None


def test_debt_free_date_is_the_end_of_the_last_loan(client, seed, liability_payload):
    home = create_liability(client, liability_payload)
    create_liability(client, car_loan_payload())

    data = liabilities(client)
    assert data["summary"]["debt_free_date"] == home["projected_end_date"]
    assert data["summary"]["open_ended_count"] == 0


def test_loans_active_first_with_their_share(client, seed, liability_payload):
    home = create_liability(client, liability_payload)
    car = create_liability(client, car_loan_payload())
    old = create_liability(client, borrowed_payload(name="Old loan"))
    response = client.put(f"/liabilities/{old['id']}/status", json={"status": "CLOSED", "closed_date": "2025-06-30"})
    assert response.status_code == 200, response.text

    data = liabilities(client)
    loans = {x["name"]: x for x in data["loans"]}

    assert [x["status"] for x in data["loans"]] == ["ACTIVE", "ACTIVE", "CLOSED"]
    assert data["summary"]["closed_count"] == 1
    assert dec(loans["SBI Home Loan"]["share_percentage"]) == Decimal("66.67")
    assert dec(loans["HDFC Car Loan"]["share_percentage"]) == Decimal("33.33")
    assert dec(loans["Old loan"]["share_percentage"]) == Decimal("0")
    assert loans["Old loan"]["closed_date"] == "2025-06-30"

    line = loans["SBI Home Loan"]
    assert line["id"] == home["id"]
    assert (line["lender_name"], line["liability_type"], line["has_schedule"]) == ("State Bank of India", "HOME_LOAN", True)
    assert dec(line["monthly_emi"]) == dec(home["monthly_emi"])
    assert line["remaining_emis"] == 240
    assert line["projected_end_date"] == home["projected_end_date"]
    assert loans["HDFC Car Loan"]["id"] == car["id"]


def test_outstanding_by_type(client, seed, liability_payload):
    create_liability(client, liability_payload)
    create_liability(client, car_loan_payload())
    create_liability(client, borrowed_payload())

    by_type = liabilities(client)["by_type"]
    assert [(x["liability_type"], dec(x["amount"]), x["count"]) for x in by_type] == [
        ("HOME_LOAN", Decimal("1000000.00"), 1),
        ("VEHICLE_LOAN", Decimal("500000.00"), 1),
        ("BORROWED", Decimal("50000.00"), 1),
    ]
    assert dec(by_type[2]["monthly_emi"]) == Decimal("0")


def test_net_worth_liabilities_match(client, seed, liability_payload):
    create_liability(client, liability_payload)
    create_liability(client, borrowed_payload())

    overview = client.get("/financial-overview").json()
    assert dec(liabilities(client)["summary"]["total_outstanding"]) == dec(overview["net_worth"]["total_liabilities"])


def test_no_liabilities(client, seed):
    data = liabilities(client)

    assert data["summary"]["active_count"] == 0
    assert dec(data["summary"]["total_outstanding"]) == Decimal("0")
    assert data["by_type"] == data["loans"] == []
    assert data["timeline"]["points"] == []
    assert data["timeline"]["today_index"] is None


def test_other_users_liabilities_are_not_used(client, db_session, seed):
    db_session.add(
        Liability(
            name="Other user loan",
            liability_type="PERSONAL_LOAN",
            principal_amount=Decimal("100000"),
            interest_rate=Decimal("12"),
            interest_type="REDUCING",
            start_date=date(2025, 1, 1),
            tenure_months=12,
            first_emi_date=date(2025, 2, 1),
            status="ACTIVE",
            user_id=2,
        )
    )
    db_session.commit()

    assert liabilities(client)["loans"] == []


# -----------------------------
# Due dates (today injected)
# -----------------------------
def test_overdue_and_due_soon(client, db_session, seed, liability_payload):
    create_liability(client, liability_payload)  # first EMI 5 Feb 2025
    create_liability(client, car_loan_payload())  # first EMI 1 Feb 2025

    # car EMI in 5 days, home loan EMI in 9 days (due soon = 7 days)
    data = LiabilityOverviewService.get_liabilities(db_session, 1, today=date(2025, 1, 27))
    assert (data["summary"]["due_soon_count"], data["summary"]["overdue_count"]) == (1, 0)

    data = LiabilityOverviewService.get_liabilities(db_session, 1, today=date(2025, 3, 10))
    summary = data["summary"]
    # 1 & 5 Feb, 1 & 5 Mar unpaid
    assert (summary["overdue_count"], summary["overdue_emis"]) == (2, 4)
    assert all(x["is_overdue"] for x in data["loans"])


# -----------------------------
# Timeline
# -----------------------------
def test_timeline_actual_balance_from_the_payments(client, db_session, seed, liability_payload):
    home = create_liability(client, liability_payload)
    emi = add_payment(client, home["id"], payment_date="2025-02-05", payment_type="EMI", amount=home["monthly_emi"])
    prepayment = add_payment(client, home["id"], payment_date="2025-03-05", payment_type="PREPAYMENT", amount="100000")

    data = LiabilityOverviewService.get_liabilities(db_session, 1, today=date(2025, 4, 20))
    timeline = data["timeline"]

    # a 20 year loan - one point a year
    assert timeline["step"] == "YEAR"
    assert [x["name"] for x in timeline["series"]] == ["SBI Home Loan"]

    today = timeline["points"][timeline["today_index"]]
    assert today["label"] == "Today"
    assert today["is_projected"] is False
    assert today["balances"] == [Decimal(prepayment["outstanding_after"])]
    assert today["total"] == Decimal(str(data["summary"]["total_outstanding"]))
    assert Decimal(emi["outstanding_after"]) > Decimal(prepayment["outstanding_after"])

    # repaid by the end of the schedule
    last = timeline["points"][-1]
    assert last["is_projected"] is True
    assert last["total"] == Decimal("0.00")
    assert last["point_date"].strftime("%Y-%m") == data["loans"][0]["projected_end_date"].strftime("%Y-%m")
    # the balance only goes down
    totals = [x["total"] for x in timeline["points"]]
    assert totals == sorted(totals, reverse=True)


def test_timeline_by_month_for_a_short_loan(client, db_session, seed):
    car = create_liability(client, car_loan_payload())
    first = add_payment(client, car["id"], payment_date="2025-02-01", payment_type="EMI", amount=car["monthly_emi"])

    timeline = LiabilityOverviewService.get_liabilities(db_session, 1, today=date(2025, 2, 15))["timeline"]

    assert timeline["step"] == "MONTH"
    assert [x["label"] for x in timeline["points"]][:3] == ["Jan 2025", "Today", "Feb 2025"]
    assert point(timeline, "Jan 2025")["balances"] == [Decimal("500000.00")]
    assert point(timeline, "Today")["balances"] == [Decimal(first["outstanding_after"])]
    # projected: the EMI of 1 Mar
    march = point(timeline, "Mar 2025")
    assert march["is_projected"] is True
    assert march["total"] < Decimal(first["outstanding_after"])
    assert timeline["points"][-1]["label"] == "Jan 2028"
    assert timeline["points"][-1]["total"] == Decimal("0.00")


def test_timeline_stacks_the_loans_biggest_first(client, db_session, seed, liability_payload):
    create_liability(client, car_loan_payload())
    create_liability(client, liability_payload)
    create_liability(client, borrowed_payload())

    timeline = LiabilityOverviewService.get_liabilities(db_session, 1, today=date(2025, 4, 20))["timeline"]

    assert [x["name"] for x in timeline["series"]] == ["SBI Home Loan", "HDFC Car Loan", "Borrowed from Rahul"]
    today = timeline["points"][timeline["today_index"]]
    assert today["balances"] == [Decimal("1000000.00"), Decimal("500000.00"), Decimal("50000.00")]
    # no schedule - the borrowed money stays until it is repaid
    assert timeline["points"][-1]["balances"][2] == Decimal("50000.00")


def test_timeline_projection_follows_a_rate_change(client, db_session, seed):
    car = create_liability(client, car_loan_payload())
    before = LiabilityOverviewService.get_liabilities(db_session, 1, today=date(2025, 1, 15))

    # rate hike from May - the EMI stays, the loan takes longer
    response = client.post(
        f"/liabilities/{car['id']}/rate-changes",
        json={"effective_date": "2025-05-01", "interest_rate": "12", "adjustment": "TENURE"},
    )
    assert response.status_code == 200, response.text
    db_session.expire_all()
    after = LiabilityOverviewService.get_liabilities(db_session, 1, today=date(2025, 1, 15))

    assert after["timeline"]["end_date"] > before["timeline"]["end_date"]
    assert after["timeline"]["points"][-1]["total"] == Decimal("0.00")
    assert after["summary"]["remaining_interest"] > before["summary"]["remaining_interest"]


def test_closed_loans_are_not_in_the_timeline(client, seed, liability_payload):
    loan = create_liability(client, liability_payload)
    response = client.put(f"/liabilities/{loan['id']}/status", json={"status": "CLOSED", "closed_date": "2025-06-30"})
    assert response.status_code == 200, response.text

    data = liabilities(client)
    assert data["timeline"]["series"] == []
    assert data["summary"]["active_count"] == 0
