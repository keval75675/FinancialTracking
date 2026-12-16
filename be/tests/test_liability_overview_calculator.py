from datetime import date
from decimal import Decimal

from app.utils.liability_overview_calculator import (
    balance_on,
    build_timeline,
    build_type_breakdown,
    loan_line,
    projected_balance,
    summarize,
    timeline_dates,
    timeline_step,
)


def d(value):
    return date.fromisoformat(value)


def liability(name, liability_type="HOME_LOAN", status="ACTIVE", **overrides):
    """A liability as mapped by LiabilityService.map_liability (the keys used)."""
    return {
        "id": f"l-{name}",
        "name": name,
        "liability_type": liability_type,
        "lender_name": "SBI",
        "status": status,
        "closed_date": None,
        "start_date": d("2025-01-10"),
        "principal_amount": Decimal("1000000"),
        "outstanding_principal": Decimal("900000.00"),
        "principal_paid": Decimal("100000.00"),
        "interest_paid": Decimal("40000.00"),
        "charges_paid": Decimal("0.00"),
        "total_paid": Decimal("140000.00"),
        "progress_percentage": Decimal("10.00"),
        "current_interest_rate": Decimal("8.5"),
        "monthly_emi": Decimal("10000.00"),
        "has_schedule": True,
        "is_fully_paid": False,
        "next_due_date": d("2025-12-05"),
        "days_to_next_due": 20,
        "overdue_emis": 0,
        "is_overdue": False,
        "is_due_soon": False,
        "remaining_emis": 120,
        "remaining_interest": Decimal("300000.00"),
        "projected_end_date": d("2035-11-05"),
        "auto_pay": None,
        **overrides,
    }


ITEMS = [
    liability("Home"),
    liability(
        "Car",
        "VEHICLE_LOAN",
        principal_amount=Decimal("500000"),
        outstanding_principal=Decimal("100000.00"),
        principal_paid=Decimal("400000.00"),
        interest_paid=Decimal("60000.00"),
        charges_paid=Decimal("500.00"),
        total_paid=Decimal("460500.00"),
        current_interest_rate=Decimal("10"),
        monthly_emi=Decimal("12000.00"),
        remaining_interest=Decimal("5000.00"),
        projected_end_date=d("2026-08-19"),
        is_overdue=True,
        overdue_emis=2,
        auto_pay={"status": "ACTIVE"},
    ),
    liability(
        "Friend",
        "BORROWED",
        principal_amount=Decimal("50000"),
        outstanding_principal=Decimal("50000.00"),
        principal_paid=Decimal("0.00"),
        interest_paid=Decimal("0.00"),
        total_paid=Decimal("0.00"),
        current_interest_rate=Decimal("0"),
        monthly_emi=None,
        has_schedule=False,
        next_due_date=None,
        days_to_next_due=None,
        remaining_emis=None,
        remaining_interest=None,
        projected_end_date=None,
    ),
    liability("Old Gold Loan", "GOLD_LOAN", status="CLOSED", closed_date=d("2024-12-31"), outstanding_principal=Decimal("0.00")),
]


# -----------------------------
# Summary
# -----------------------------
def test_summary_of_the_active_liabilities():
    summary = summarize(ITEMS)

    assert (summary["active_count"], summary["closed_count"]) == (3, 1)
    assert summary["total_borrowed"] == Decimal("1550000.00")
    assert summary["total_outstanding"] == Decimal("1050000.00")
    assert summary["principal_repaid"] == Decimal("500000.00")
    assert summary["repaid_percentage"] == Decimal("32.26")
    assert summary["interest_paid"] == Decimal("100000.00")
    assert summary["charges_paid"] == Decimal("500.00")
    assert summary["total_paid"] == Decimal("600500.00")
    # the borrowed money has no EMI
    assert summary["total_monthly_emi"] == Decimal("22000.00")
    assert summary["remaining_interest"] == Decimal("305000.00")
    assert summary["lifetime_interest"] == Decimal("405000.00")
    # (9,00,000 x 8.5 + 1,00,000 x 10 + 50,000 x 0) / 10,50,000
    assert summary["average_interest_rate"] == Decimal("8.24")
    assert (summary["overdue_count"], summary["overdue_emis"], summary["due_soon_count"]) == (1, 2, 0)
    assert summary["open_ended_count"] == 1


def test_no_debt_free_date_while_a_loan_without_schedule_is_open():
    summary = summarize(ITEMS)
    assert summary["debt_free_date"] is None
    # the EMI loans still have an end
    assert summary["last_emi_date"] == d("2035-11-05")
    # once the money borrowed from a friend is repaid: the last EMI loan
    items = [x for x in ITEMS if x["name"] != "Friend"]
    assert summarize(items)["debt_free_date"] == d("2035-11-05")


def test_repaid_loans_are_left_out_of_the_emi_and_debt_free_date():
    items = [
        liability("Home"),
        liability("Done", outstanding_principal=Decimal("0.00"), is_fully_paid=True, projected_end_date=None, remaining_emis=0, monthly_emi=Decimal("9999.00")),
    ]
    summary = summarize(items)
    assert summary["total_monthly_emi"] == Decimal("10000.00")
    assert summary["debt_free_date"] == d("2035-11-05")
    # a repaid loan without a schedule is not "open"
    assert summarize([liability("Friend", has_schedule=False, outstanding_principal=Decimal("0"), projected_end_date=None)])["open_ended_count"] == 0


def test_summary_without_liabilities():
    summary = summarize([])
    assert summary["active_count"] == summary["closed_count"] == 0
    assert summary["total_outstanding"] == Decimal("0")
    assert summary["repaid_percentage"] == Decimal("0")
    assert summary["average_interest_rate"] == Decimal("0")
    assert summary["debt_free_date"] is None
    assert summary["last_emi_date"] is None


# -----------------------------
# Types / loans
# -----------------------------
def test_type_breakdown_biggest_first():
    result = build_type_breakdown(ITEMS)

    assert [(x["liability_type"], x["amount"], x["count"], x["monthly_emi"], x["share_percentage"]) for x in result] == [
        ("HOME_LOAN", Decimal("900000.00"), 1, Decimal("10000.00"), Decimal("85.71")),
        ("VEHICLE_LOAN", Decimal("100000.00"), 1, Decimal("12000.00"), Decimal("9.52")),
        ("BORROWED", Decimal("50000.00"), 1, Decimal("0.00"), Decimal("4.76")),
    ]


def test_loan_line():
    line = loan_line(ITEMS[1], Decimal("1050000"))

    assert line["id"] == "l-Car"
    assert line["outstanding_principal"] == Decimal("100000.00")
    assert line["share_percentage"] == Decimal("9.52")
    assert line["is_auto_pay"] is True
    assert (line["is_overdue"], line["overdue_emis"]) == (True, 2)

    friend = loan_line(ITEMS[2], Decimal("1050000"))
    assert (friend["monthly_emi"], friend["remaining_interest"], friend["is_auto_pay"]) == (None, None, False)

    # closed - no share of the outstanding
    assert loan_line(ITEMS[3], Decimal("1050000"))["share_percentage"] == Decimal("0")


# -----------------------------
# Timeline
# -----------------------------
HISTORY = [
    (d("2025-02-05"), Decimal("995000.00")),
    (d("2025-03-05"), Decimal("990000.00")),
    # prepayment the same day as the EMI
    (d("2025-03-05"), Decimal("940000.00")),
]
SCHEDULE = [
    (d("2025-12-05"), Decimal("930000.00")),
    (d("2026-01-05"), Decimal("920000.00")),
    (d("2026-02-05"), Decimal("0.00")),
]


def test_balance_from_the_payments():
    start = d("2025-01-10")
    assert balance_on(HISTORY, Decimal("1000000"), start, d("2025-01-09")) == Decimal("0")
    assert balance_on(HISTORY, Decimal("1000000"), start, d("2025-01-31")) == Decimal("1000000.00")
    assert balance_on(HISTORY, Decimal("1000000"), start, d("2025-02-05")) == Decimal("995000.00")
    # the last payment of the day counts
    assert balance_on(HISTORY, Decimal("1000000"), start, d("2025-03-05")) == Decimal("940000.00")
    assert balance_on(HISTORY, Decimal("1000000"), start, d("2025-11-30")) == Decimal("940000.00")
    assert balance_on([], Decimal("50000"), start, d("2025-11-30")) == Decimal("50000.00")


def test_projected_balance_from_the_schedule():
    assert projected_balance(SCHEDULE, Decimal("940000"), d("2025-11-30")) == Decimal("940000.00")
    assert projected_balance(SCHEDULE, Decimal("940000"), d("2025-12-31")) == Decimal("930000.00")
    assert projected_balance(SCHEDULE, Decimal("940000"), d("2027-01-01")) == Decimal("0.00")
    # no schedule - stays as it is
    assert projected_balance([], Decimal("50000"), d("2030-01-01")) == Decimal("50000.00")


def test_timeline_step_from_the_length():
    assert timeline_step(d("2025-01-01"), d("2029-12-31")) == "MONTH"
    assert timeline_step(d("2025-01-01"), d("2030-01-01")) == "QUARTER"
    assert timeline_step(d("2025-01-01"), d("2039-12-31")) == "QUARTER"
    assert timeline_step(d("2025-01-01"), d("2040-01-01")) == "YEAR"


def test_timeline_dates_by_month_around_today():
    dates = timeline_dates(d("2025-09-10"), d("2026-01-05"), d("2025-11-15"), "MONTH")
    assert [(x.isoformat(), projected) for x, projected in dates] == [
        ("2025-09-30", False),
        ("2025-10-31", False),
        ("2025-11-15", False),
        ("2025-11-30", True),
        ("2025-12-31", True),
        ("2026-01-31", True),
    ]


def test_timeline_dates_by_quarter_and_year_keep_the_last_month():
    quarters = timeline_dates(d("2025-01-10"), d("2026-02-05"), d("2025-05-20"), "QUARTER")
    assert [x.isoformat() for x, _ in quarters] == ["2025-03-31", "2025-05-20", "2025-06-30", "2025-09-30", "2025-12-31", "2026-02-28"]

    years = timeline_dates(d("2025-01-10"), d("2027-06-05"), d("2025-05-20"), "YEAR")
    assert [x.isoformat() for x, _ in years] == ["2025-05-20", "2025-12-31", "2026-12-31", "2027-06-30"]


def timeline_loan(name, start, principal, outstanding, end, history, schedule):
    return {
        "id": f"l-{name}",
        "name": name,
        "liability_type": "HOME_LOAN",
        "start_date": d(start),
        "principal_amount": Decimal(principal),
        "outstanding_principal": Decimal(outstanding),
        "projected_end_date": d(end) if end else None,
        "history": history,
        "schedule": schedule,
    }


def test_timeline_actual_then_projected():
    home = timeline_loan("Home", "2025-01-10", "1000000", "940000", "2026-02-05", HISTORY, SCHEDULE)
    friend = timeline_loan("Friend", "2025-10-01", "50000", "50000", None, [], [])

    timeline = build_timeline([home, friend], d("2025-11-15"))

    assert timeline["step"] == "MONTH"
    assert (timeline["start_date"], timeline["end_date"]) == (d("2025-01-10"), d("2026-02-05"))
    assert [x["name"] for x in timeline["series"]] == ["Home", "Friend"]

    points = {x["label"]: x for x in timeline["points"]}
    assert list(points)[0] == "Jan 2025"
    assert list(points)[-1] == "Feb 2026"
    assert points["Jan 2025"]["balances"] == [Decimal("1000000.00"), Decimal("0.00")]
    assert points["Mar 2025"]["balances"] == [Decimal("940000.00"), Decimal("0.00")]
    assert points["Oct 2025"]["balances"] == [Decimal("940000.00"), Decimal("50000.00")]

    today = timeline["points"][timeline["today_index"]]
    assert (today["label"], today["point_date"], today["is_projected"]) == ("Today", d("2025-11-15"), False)
    assert today["total"] == Decimal("990000.00")

    assert points["Dec 2025"]["is_projected"] is True
    assert points["Dec 2025"]["balances"] == [Decimal("930000.00"), Decimal("50000.00")]
    # repaid; the money borrowed from a friend stays
    assert points["Feb 2026"]["balances"] == [Decimal("0.00"), Decimal("50000.00")]
    assert points["Feb 2026"]["total"] == Decimal("50000.00")


def test_timeline_without_any_schedule_goes_a_year_ahead():
    friend = timeline_loan("Friend", "2025-10-01", "50000", "50000", None, [], [])
    timeline = build_timeline([friend], d("2025-11-15"))
    assert timeline["end_date"] == d("2026-11-15")
    assert timeline["points"][-1]["label"] == "Nov 2026"


def test_timeline_of_a_loan_starting_after_today():
    future = timeline_loan("Future", "2026-01-10", "100000", "100000", "2026-06-10", [], [])
    timeline = build_timeline([future], d("2025-11-15"))

    assert timeline["points"][0]["label"] == "Today"
    assert timeline["points"][0]["balances"] == [Decimal("0.00")]
    assert timeline["today_index"] == 0
    # nothing owed before the loan is taken, then the principal
    points = {x["label"]: x["total"] for x in timeline["points"]}
    assert (points["Dec 2025"], points["Jan 2026"]) == (Decimal("0.00"), Decimal("100000.00"))


def test_timeline_without_active_loans():
    timeline = build_timeline([], d("2025-11-15"))
    assert timeline["points"] == timeline["series"] == []
    assert timeline["today_index"] is None
