from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.utils.liability_calculator import (
    apply_payments,
    calculate_emi,
    count_due,
    count_instalments,
    due_date,
    monthly_interest,
    project_schedule,
    schedule_totals,
    terms_on,
    validate_emi,
)


def payment(payment_date, amount, payment_type="EMI", **values):
    return {
        "payment_date": payment_date,
        "payment_type": payment_type,
        "amount": Decimal(str(amount)),
        "principal_component": None,
        "interest_component": None,
        **values,
    }


def schedule(principal, rate, tenure, interest_type="REDUCING", first=date(2025, 2, 5)):
    emi = calculate_emi(Decimal(principal), Decimal(rate), tenure, interest_type)
    return emi, project_schedule(Decimal(principal), Decimal(principal), Decimal(rate), interest_type, emi, first)


# -----------------------------
# Monthly interest
# -----------------------------
def test_reducing_interest_is_on_the_outstanding_principal():
    # 500000 * 8.5% / 12
    assert monthly_interest(Decimal("500000"), Decimal("1000000"), Decimal("8.5"), "REDUCING") == Decimal("3541.67")


def test_flat_interest_is_on_the_original_principal():
    # 1000000 * 8.5% / 12, whatever is outstanding
    assert monthly_interest(Decimal("500000"), Decimal("1000000"), Decimal("8.5"), "FLAT") == Decimal("7083.33")


def test_zero_rate_has_no_interest():
    assert monthly_interest(Decimal("500000"), Decimal("500000"), Decimal("0"), "REDUCING") == Decimal("0.00")


# -----------------------------
# EMI
# -----------------------------
def test_reducing_emi_matches_the_standard_formula():
    # P r (1+r)^n / ((1+r)^n - 1) = 10746.95..
    emi, rows = schedule("500000", "10.5", 60)
    assert emi == Decimal("10746.96")
    assert len(rows) == 60


def test_emi_is_raised_a_paisa_when_rounding_would_leave_an_extra_instalment():
    # formula: 8678.227.. -> 8678.23, but with the interest rounded every
    # month 8678.23 leaves a few rupees for a 241st instalment
    principal, rate = Decimal("1000000"), Decimal("8.5")
    assert count_instalments(principal, principal, rate, "REDUCING", Decimal("8678.23"), 240) is None

    emi, rows = schedule(principal, rate, 240)
    assert emi == Decimal("8678.24")
    assert len(rows) == 240
    # the last instalment is just what is left
    assert rows[-1]["emi_amount"] < emi
    assert rows[-1]["closing_balance"] == Decimal("0.00")


@pytest.mark.parametrize(
    "principal, rate, tenure, interest_type",
    [
        ("2500000", "8.4", 300, "REDUCING"),
        ("750000", "9.15", 84, "REDUCING"),
        ("300000", "13.99", 36, "REDUCING"),
        ("45000", "36", 12, "REDUCING"),
        ("100000", "10", 1, "REDUCING"),
        ("50000000", "7.25", 360, "REDUCING"),
        ("600000", "7.5", 48, "FLAT"),
        ("99999.99", "0", 7, "REDUCING"),
        ("100000", "0", 3, "FLAT"),
    ],
)
def test_schedule_repays_exactly_within_the_tenure(principal, rate, tenure, interest_type):
    emi, rows = schedule(principal, rate, tenure, interest_type)

    assert len(rows) == tenure
    assert rows[-1]["closing_balance"] == Decimal("0.00")
    assert sum(row["principal_amount"] for row in rows) == Decimal(principal)
    assert all(row["emi_amount"] == emi for row in rows[:-1])
    assert Decimal("0") < rows[-1]["emi_amount"] <= emi


def test_zero_rate_emi_is_principal_over_tenure_rounded_up():
    emi, rows = schedule("100000", "0", 3)
    assert emi == Decimal("33333.34")
    assert [row["emi_amount"] for row in rows] == [Decimal("33333.34"), Decimal("33333.34"), Decimal("33333.32")]


def test_flat_emi():
    # (100000 + 10% for 1 year) / 12
    emi, rows = schedule("100000", "10", 12, "FLAT")
    assert emi == Decimal("9166.67")
    # same interest every month - on the original principal
    assert {row["interest_amount"] for row in rows} == {Decimal("833.33")}
    # interest is rounded to the paisa every month
    assert schedule_totals(rows)["total_interest"] == Decimal("9999.96")


# -----------------------------
# EMI validation
# -----------------------------
def test_validate_emi_accepts_an_emi_that_repays_the_loan():
    validate_emi(Decimal("1000000"), Decimal("8.5"), "REDUCING", Decimal("8678.24"))


def test_validate_emi_rejects_emi_not_covering_the_interest():
    with pytest.raises(ValueError, match="greater than the monthly interest of 7083.33"):
        validate_emi(Decimal("1000000"), Decimal("8.5"), "REDUCING", Decimal("7083.33"))


def test_validate_emi_rejects_emi_too_low_for_the_longest_tenure():
    # covers the interest, but would take more than 50 years
    with pytest.raises(ValueError, match="within 600 months"):
        validate_emi(Decimal("1000000"), Decimal("8.5"), "REDUCING", Decimal("7090"))


def test_validate_emi_flat_interest():
    with pytest.raises(ValueError, match="833.33"):
        validate_emi(Decimal("100000"), Decimal("10"), "FLAT", Decimal("800"))


# -----------------------------
# Due dates
# -----------------------------
def test_due_dates_are_anchored_on_the_first_emi_date():
    first = date(2025, 1, 31)
    assert due_date(first, 1) == date(2025, 1, 31)
    # clamped to month end ...
    assert due_date(first, 2) == date(2025, 2, 28)
    # ... without drifting
    assert due_date(first, 3) == date(2025, 3, 31)
    assert due_date(date(2027, 12, 29), 3) == date(2028, 2, 29)


@pytest.mark.parametrize(
    "as_of, expected",
    [
        (date(2025, 1, 4), 0),
        (date(2025, 1, 5), 1),
        (date(2025, 2, 4), 1),
        (date(2025, 2, 5), 2),
        (date(2026, 1, 5), 13),
    ],
)
def test_count_due(as_of, expected):
    assert count_due(date(2025, 1, 5), as_of) == expected


def test_count_due_month_end_anchor():
    first = date(2025, 1, 31)
    assert count_due(first, date(2025, 2, 27)) == 1
    assert count_due(first, date(2025, 2, 28)) == 2
    assert count_due(first, date(2025, 3, 30)) == 2
    assert count_due(first, date(2025, 3, 31)) == 3


# -----------------------------
# Schedule
# -----------------------------
def test_schedule_rows():
    rows = project_schedule(
        Decimal("20000"), Decimal("20000"), Decimal("12"), "REDUCING",
        Decimal("10000"), date(2025, 1, 31),
    )
    assert rows == [
        {
            "instalment_number": 1,
            "due_date": date(2025, 1, 31),
            "interest_rate": Decimal("12"),
            "opening_balance": Decimal("20000.00"),
            "emi_amount": Decimal("10000.00"),
            "interest_amount": Decimal("200.00"),
            "principal_amount": Decimal("9800.00"),
            "closing_balance": Decimal("10200.00"),
        },
        {
            "instalment_number": 2,
            "due_date": date(2025, 2, 28),
            "interest_rate": Decimal("12"),
            "opening_balance": Decimal("10200.00"),
            "emi_amount": Decimal("10000.00"),
            "interest_amount": Decimal("102.00"),
            "principal_amount": Decimal("9898.00"),
            "closing_balance": Decimal("302.00"),
        },
        {
            "instalment_number": 3,
            "due_date": date(2025, 3, 31),
            "interest_rate": Decimal("12"),
            "opening_balance": Decimal("302.00"),
            "emi_amount": Decimal("305.02"),
            "interest_amount": Decimal("3.02"),
            "principal_amount": Decimal("302.00"),
            "closing_balance": Decimal("0.00"),
        },
    ]
    assert schedule_totals(rows) == {
        "instalments": 3,
        "total_interest": Decimal("305.02"),
        "total_payable": Decimal("20305.02"),
        "end_date": date(2025, 3, 31),
    }


def test_schedule_continues_numbering_and_dates_after_paid_emis():
    rows = project_schedule(
        Decimal("10200"), Decimal("20000"), Decimal("12"), "REDUCING",
        Decimal("10000"), date(2025, 1, 31), first_number=2,
    )
    assert [(r["instalment_number"], r["due_date"]) for r in rows] == [
        (2, date(2025, 2, 28)),
        (3, date(2025, 3, 31)),
    ]


def test_schedule_of_nothing_outstanding_is_empty():
    assert project_schedule(Decimal("0"), Decimal("1000"), Decimal("10"), "REDUCING", Decimal("100"), date(2025, 1, 1)) == []
    assert schedule_totals([]) == {
        "instalments": 0,
        "total_interest": Decimal("0.00"),
        "total_payable": Decimal("0.00"),
        "end_date": None,
    }


def test_schedule_stops_when_emi_does_not_cover_the_interest():
    assert project_schedule(Decimal("1000000"), Decimal("1000000"), Decimal("12"), "REDUCING", Decimal("10000"), date(2025, 1, 1)) == []
    assert count_instalments(Decimal("1000000"), Decimal("1000000"), Decimal("12"), "REDUCING", Decimal("10000")) is None


# -----------------------------
# Payments (ledger)
# -----------------------------
def test_emi_is_split_into_interest_for_the_month_and_principal():
    result = apply_payments(
        Decimal("20000"), Decimal("12"), "REDUCING",
        [payment(date(2025, 1, 31), "10000"), payment(date(2025, 2, 28), "10000")],
    )
    first, second = result["rows"]
    assert (first["interest_paid"], first["principal_paid"], first["outstanding_after"]) == (
        Decimal("200.00"), Decimal("9800.00"), Decimal("10200.00"),
    )
    # interest of the 2nd month is on what is left
    assert (second["interest_paid"], second["principal_paid"], second["outstanding_after"]) == (
        Decimal("102.00"), Decimal("9898.00"), Decimal("302.00"),
    )
    assert first["is_auto_split"] is True
    assert result["outstanding_principal"] == Decimal("302.00")
    assert result["principal_paid"] == Decimal("19698.00")
    assert result["interest_paid"] == Decimal("302.00")
    assert result["total_paid"] == Decimal("20000.00")
    assert result["emi_paid_count"] == 2
    assert result["payments_count"] == 2
    assert result["last_payment_date"] == date(2025, 2, 28)


def test_prepayment_is_all_principal():
    result = apply_payments(
        Decimal("20000"), Decimal("12"), "REDUCING",
        [payment(date(2025, 1, 10), "5000", "PREPAYMENT")],
    )
    [row] = result["rows"]
    assert (row["principal_paid"], row["interest_paid"]) == (Decimal("5000.00"), Decimal("0.00"))
    assert result["outstanding_principal"] == Decimal("15000.00")
    assert result["emi_paid_count"] == 0


def test_charges_do_not_reduce_the_principal():
    result = apply_payments(
        Decimal("20000"), Decimal("12"), "REDUCING",
        [payment(date(2025, 1, 10), "590", "CHARGES")],
    )
    [row] = result["rows"]
    assert (row["principal_paid"], row["interest_paid"], row["charges_paid"]) == (
        Decimal("0.00"), Decimal("0.00"), Decimal("590.00"),
    )
    assert result["outstanding_principal"] == Decimal("20000.00")
    assert result["charges_paid"] == Decimal("590.00")
    assert result["total_paid"] == Decimal("590.00")


def test_manual_split_is_used_as_entered():
    result = apply_payments(
        Decimal("20000"), Decimal("12"), "REDUCING",
        [payment(date(2025, 1, 31), "10000", principal_component=Decimal("9750"), interest_component=Decimal("250"))],
    )
    [row] = result["rows"]
    assert (row["principal_paid"], row["interest_paid"]) == (Decimal("9750.00"), Decimal("250.00"))
    assert row["is_auto_split"] is False
    assert result["outstanding_principal"] == Decimal("10250.00")


def test_emi_smaller_than_the_interest_pays_interest_only():
    result = apply_payments(
        Decimal("20000"), Decimal("12"), "REDUCING",
        [payment(date(2025, 1, 31), "150")],
    )
    [row] = result["rows"]
    assert (row["interest_paid"], row["principal_paid"]) == (Decimal("150.00"), Decimal("0.00"))


def test_flat_interest_emi_split():
    result = apply_payments(
        Decimal("100000"), Decimal("10"), "FLAT",
        [payment(date(2025, 1, 31), "9166.67"), payment(date(2025, 2, 28), "9166.67")],
    )
    assert [row["interest_paid"] for row in result["rows"]] == [Decimal("833.33"), Decimal("833.33")]


def test_paying_more_than_the_outstanding_principal_is_rejected():
    with pytest.raises(ValueError, match="Payment of 20001.00 on 2025-01-10 exceeds the outstanding principal of 20000.00"):
        apply_payments(
            Decimal("20000"), Decimal("12"), "REDUCING",
            [payment(date(2025, 1, 10), "20001", "PREPAYMENT")],
        )


def test_final_emi_may_include_the_last_interest():
    # 302 left + 3.02 interest
    result = apply_payments(
        Decimal("20000"), Decimal("12"), "REDUCING",
        [
            payment(date(2025, 1, 31), "10000"),
            payment(date(2025, 2, 28), "10000"),
            payment(date(2025, 3, 31), "305.02"),
        ],
    )
    assert result["outstanding_principal"] == Decimal("0.00")
    assert result["interest_paid"] == Decimal("305.02")


def test_fit_cuts_the_last_emi_and_skips_emis_after_repayment():
    result = apply_payments(
        Decimal("20000"), Decimal("12"), "REDUCING",
        [
            payment(date(2025, 1, 31), "10000", fit=True),
            payment(date(2025, 2, 28), "10000", fit=True),
            payment(date(2025, 3, 31), "10000", fit=True),
            payment(date(2025, 4, 30), "10000", fit=True),
        ],
    )
    assert [(row["amount"], row["skipped"]) for row in result["rows"]] == [
        (Decimal("10000.00"), False),
        (Decimal("10000.00"), False),
        (Decimal("305.02"), False),
        (Decimal("0.00"), True),
    ]
    assert result["outstanding_principal"] == Decimal("0.00")
    assert result["emi_paid_count"] == 3
    assert result["payments_count"] == 3
    assert result["last_payment_date"] == date(2025, 3, 31)


def test_fit_never_charges_flat_interest_after_repayment():
    result = apply_payments(
        Decimal("1000"), Decimal("12"), "FLAT",
        [
            payment(date(2025, 1, 31), "1000", "PREPAYMENT"),
            payment(date(2025, 2, 28), "500", fit=True),
        ],
    )
    assert result["rows"][1]["skipped"] is True
    assert result["interest_paid"] == Decimal("0.00")


def test_works_with_model_like_objects():
    item = SimpleNamespace(
        payment_date=date(2025, 1, 31),
        payment_type="EMI",
        amount=Decimal("10000"),
        principal_component=None,
        interest_component=None,
    )
    result = apply_payments(Decimal("20000"), Decimal("12"), "REDUCING", [item])
    assert result["outstanding_principal"] == Decimal("10200.00")


def test_no_payments():
    result = apply_payments(Decimal("20000"), Decimal("12"), "REDUCING", [])
    assert result["rows"] == []
    assert result["outstanding_principal"] == Decimal("20000.00")
    assert result["total_paid"] == Decimal("0.00")
    assert result["last_payment_date"] is None


# -----------------------------
# Rate changes (floating rate)
# -----------------------------
RATE_CHANGES = [
    # given out of order on purpose
    {"effective_date": date(2025, 6, 1), "interest_rate": Decimal("7.5"), "emi_amount": None},
    {"effective_date": date(2025, 3, 1), "interest_rate": Decimal("9"), "emi_amount": Decimal("9000")},
]


def test_terms_on_follows_the_rate_changes():
    base = (Decimal("8.5"), Decimal("8678.24"))
    assert terms_on(RATE_CHANGES, date(2025, 2, 28), *base) == base
    # effective from the day itself
    assert terms_on(RATE_CHANGES, date(2025, 3, 1), *base) == (Decimal("9"), Decimal("9000"))
    # a change without an EMI keeps the revised EMI
    assert terms_on(RATE_CHANGES, date(2025, 7, 1), *base) == (Decimal("7.5"), Decimal("9000"))
    assert terms_on([], date(2030, 1, 1), *base) == base


def test_each_payment_is_charged_the_rate_of_its_date():
    changes = [{"effective_date": date(2025, 2, 1), "interest_rate": Decimal("24"), "emi_amount": None}]
    result = apply_payments(
        Decimal("20000"), Decimal("12"), "REDUCING",
        [payment(date(2025, 1, 31), "10000"), payment(date(2025, 2, 28), "5000")],
        changes,
    )
    first, second = result["rows"]
    # January at 12%, February at 24% on what is left
    assert (first["interest_rate"], first["interest_paid"]) == (Decimal("12"), Decimal("200.00"))
    assert (second["interest_rate"], second["interest_paid"]) == (Decimal("24"), Decimal("204.00"))
    assert result["outstanding_principal"] == Decimal("5404.00")


def test_a_later_rate_change_never_rewrites_earlier_payments():
    payments = [payment(date(2025, 1, 31), "10000")]
    before = apply_payments(Decimal("20000"), Decimal("12"), "REDUCING", payments)
    after = apply_payments(
        Decimal("20000"), Decimal("12"), "REDUCING", payments,
        [{"effective_date": date(2025, 2, 1), "interest_rate": Decimal("24"), "emi_amount": None}],
    )
    assert after["rows"] == before["rows"]


def test_schedule_uses_the_terms_of_every_due_date():
    # rate cut from the 2nd instalment, EMI revised from the 3rd
    changes = [
        {"effective_date": date(2025, 2, 1), "interest_rate": Decimal("6"), "emi_amount": None},
        {"effective_date": date(2025, 3, 15), "interest_rate": Decimal("6"), "emi_amount": Decimal("5000")},
    ]
    rows = project_schedule(
        Decimal("20000"), Decimal("20000"), Decimal("12"), "REDUCING",
        Decimal("4000"), date(2025, 1, 31), rate_changes=changes,
    )
    assert [(r["due_date"], r["interest_rate"], r["interest_amount"], r["emi_amount"]) for r in rows[:3]] == [
        (date(2025, 1, 31), Decimal("12"), Decimal("200.00"), Decimal("4000.00")),
        # 16200 * 6% / 12
        (date(2025, 2, 28), Decimal("6"), Decimal("81.00"), Decimal("4000.00")),
        (date(2025, 3, 31), Decimal("6"), Decimal("61.41"), Decimal("5000.00")),
    ]
    assert rows[-1]["closing_balance"] == Decimal("0.00")


def test_schedule_without_rate_changes_is_unchanged():
    args = (Decimal("1000000"), Decimal("1000000"), Decimal("8.5"), "REDUCING", Decimal("8678.24"), date(2025, 2, 5))
    assert project_schedule(*args) == project_schedule(*args, rate_changes=[])
    assert len(project_schedule(*args)) == 240
