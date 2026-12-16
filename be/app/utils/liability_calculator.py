"""
Pure loan maths for liabilities (no database access).

- Interest is charged monthly:
    REDUCING  outstanding principal x rate / 12
    FLAT      original principal x rate / 12
- Instalment N is due N - 1 months after the first EMI date, always
  calculated from that anchor so month end dates do not drift:
  31 Jan -> 28 Feb -> 31 Mar (and not 31 Jan -> 28 Feb -> 28 Mar).
- The outstanding principal is never stored - it is the principal minus
  the principal part of every payment (see apply_payments).
- Floating rates: a rate change applies from its effective date on. A
  payment is charged interest at the rate in force on its date, an
  instalment at the rate (and EMI) in force on its due date - the past is
  never recalculated with a newer rate (see terms_on).
"""
from datetime import date
from decimal import Decimal, ROUND_HALF_UP, ROUND_UP
from typing import Optional

from dateutil.relativedelta import relativedelta

from app.constants.liability import (
    MAX_TENURE_MONTHS,
    InterestType,
    LiabilityPaymentType,
)

ZERO = Decimal("0")
PAISA = Decimal("0.01")
HUNDRED = Decimal("100")
MONTHS_IN_YEAR = Decimal("12")


def money(value, rounding=ROUND_HALF_UP) -> Decimal:
    """Rounds to 2 decimals (half up by default). str() keeps floats exact."""
    return Decimal(str(value)).quantize(
        PAISA,
        rounding=rounding,
    )


def field_value(item, key):
    """Value of `key` on a model / schema object or a dict (None when missing)."""
    if isinstance(item, dict):
        return item.get(key)
    return getattr(item, key, None)


# -----------------------------
# Rate changes
# -----------------------------
def ordered_rate_changes(rate_changes) -> list:
    return sorted(rate_changes or [], key=lambda x: field_value(x, "effective_date"))


def terms_on(rate_changes, on_date: date, interest_rate, emi_amount=None):
    """
    (interest rate, EMI) in force on `on_date`: the loan terms, changed by
    every rate change effective on or before that date. A rate change
    without an EMI keeps the EMI in force.
    """
    rate = interest_rate
    emi = emi_amount
    for change in ordered_rate_changes(rate_changes):
        if field_value(change, "effective_date") > on_date:
            break
        rate = field_value(change, "interest_rate")
        if field_value(change, "emi_amount") is not None:
            emi = field_value(change, "emi_amount")
    return rate, emi


# -----------------------------
# Interest / EMI
# -----------------------------
def monthly_interest(
    outstanding,
    principal,
    interest_rate,
    interest_type: str,
) -> Decimal:
    """Interest charged for one month."""
    base = principal if interest_type == InterestType.FLAT else outstanding
    return money(
        Decimal(str(base)) * Decimal(str(interest_rate)) / HUNDRED / MONTHS_IN_YEAR
    )


def amortize(
    outstanding,
    principal,
    interest_rate,
    interest_type: str,
    emi_amount,
    limit: int = MAX_TENURE_MONTHS,
):
    """
    Yields (opening, payment, interest, principal part, closing) of every
    instalment until `outstanding` is repaid (at most `limit` instalments).
    The last instalment is smaller - just what is left plus its interest.
    Stops early when the EMI does not cover the interest (never repaid).
    """
    balance = money(outstanding)
    emi_amount = money(emi_amount)
    count = 0

    while balance > 0 and count < limit:
        interest = monthly_interest(balance, principal, interest_rate, interest_type)
        payment = min(emi_amount, balance + interest)
        principal_part = payment - interest
        if principal_part <= 0:
            return

        yield balance, payment, interest, principal_part, balance - principal_part
        balance -= principal_part
        count += 1


def count_instalments(
    outstanding,
    principal,
    interest_rate,
    interest_type: str,
    emi_amount,
    limit: int = MAX_TENURE_MONTHS,
) -> Optional[int]:
    """Instalments needed to repay `outstanding`. None when not repaid within `limit`."""
    balance = money(outstanding)
    count = 0
    for _, _, _, _, closing in amortize(
        balance,
        principal,
        interest_rate,
        interest_type,
        emi_amount,
        limit,
    ):
        balance = closing
        count += 1
    return count if balance <= 0 else None


def calculate_emi(
    principal,
    interest_rate,
    tenure_months: int,
    interest_type: str = InterestType.REDUCING,
) -> Decimal:
    """
    Monthly instalment that repays `principal` in `tenure_months`.

    * REDUCING - standard EMI formula P x r x (1 + r)^n / ((1 + r)^n - 1)
    * FLAT     - (principal + flat interest for the tenure) / n

    Rounded UP to the paisa, then raised a paisa at a time until the
    schedule (where every month's interest is rounded) is repaid within
    the tenure - so there is never an extra instalment of a few paise.
    """
    principal = Decimal(str(principal))
    rate = Decimal(str(interest_rate))
    months = int(tenure_months)

    if interest_type == InterestType.FLAT:
        total = principal + principal * rate / HUNDRED * months / MONTHS_IN_YEAR
        emi_amount = total / months
    elif rate == 0:
        emi_amount = principal / months
    else:
        monthly_rate = rate / HUNDRED / MONTHS_IN_YEAR
        factor = (1 + monthly_rate) ** months
        emi_amount = principal * monthly_rate * factor / (factor - 1)

    emi_amount = money(emi_amount, ROUND_UP)
    while count_instalments(
        principal,
        principal,
        rate,
        interest_type,
        emi_amount,
        months,
    ) is None:
        emi_amount += PAISA
    return emi_amount


def validate_emi(
    principal,
    interest_rate,
    interest_type: str,
    emi_amount,
):
    """Raises ValueError when `emi_amount` can never repay the loan."""
    interest = monthly_interest(principal, principal, interest_rate, interest_type)
    if money(emi_amount) <= interest:
        raise ValueError(
            f"EMI amount must be greater than the monthly interest of {interest}"
        )

    if count_instalments(
        principal,
        principal,
        interest_rate,
        interest_type,
        emi_amount,
    ) is None:
        raise ValueError(
            f"EMI amount is too low to repay the loan within {MAX_TENURE_MONTHS} months"
        )


# -----------------------------
# Due dates
# -----------------------------
def due_date(first_emi_date: date, number: int) -> date:
    """Due date of instalment `number` (1 = first EMI)."""
    return first_emi_date + relativedelta(months=number - 1)


def count_due(first_emi_date: date, as_of: date) -> int:
    """Number of instalments due on or before `as_of`."""
    if as_of < first_emi_date:
        return 0

    months = (as_of.year - first_emi_date.year) * 12 + as_of.month - first_emi_date.month
    count = months + 1

    # day of month of the anchor (e.g. the 25th) not reached yet
    if due_date(first_emi_date, count) > as_of:
        count -= 1
    return count


# -----------------------------
# Schedule
# -----------------------------
def project_schedule(
    outstanding,
    principal,
    interest_rate,
    interest_type: str,
    emi_amount,
    first_emi_date: date,
    first_number: int = 1,
    limit: int = MAX_TENURE_MONTHS,
    rate_changes=None,
) -> list[dict]:
    """
    Repayment schedule of `outstanding` paying `emi_amount` every month,
    starting with instalment `first_number`. With rate changes every
    instalment uses the rate / EMI in force on its due date, so a change
    announced for a future date applies from that instalment on. Stops
    when the EMI does not cover the interest (never repaid).
    """
    rows = []
    balance = money(outstanding)
    number = first_number

    while balance > 0 and len(rows) < limit:
        due = due_date(first_emi_date, number)
        rate, emi = terms_on(rate_changes, due, interest_rate, emi_amount)
        interest = monthly_interest(balance, principal, rate, interest_type)
        payment = min(money(emi), balance + interest)
        principal_part = payment - interest
        if principal_part <= 0:
            break

        rows.append({
            "instalment_number": number,
            "due_date": due,
            "interest_rate": Decimal(str(rate)),
            "opening_balance": balance,
            "emi_amount": payment,
            "interest_amount": interest,
            "principal_amount": principal_part,
            "closing_balance": balance - principal_part,
        })
        balance -= principal_part
        number += 1
    return rows


def schedule_totals(rows: list[dict]) -> dict:
    return {
        "instalments": len(rows),
        "total_interest": money(sum((row["interest_amount"] for row in rows), ZERO)),
        "total_payable": money(sum((row["emi_amount"] for row in rows), ZERO)),
        "end_date": rows[-1]["due_date"] if rows else None,
    }


# -----------------------------
# Payments (ledger)
# -----------------------------
def apply_payments(
    principal,
    interest_rate,
    interest_type: str,
    payments: list,
    rate_changes=None,
) -> dict:
    """
    Walks the payments in the given (ledger) order and splits each one
    into principal / interest / charges.

    payments: objects / dicts with payment_type, payment_date, amount,
              principal_component, interest_component and optionally
              `fit` (new EMIs recorded by the system - the amount is cut
              down to what is left, and to 0 once the loan is repaid)

    * manual split (both components filled) - used as entered
    * EMI        - interest for the month at the rate in force on the
                   payment date (see terms_on), the rest is principal
    * PREPAYMENT - all principal
    * CHARGES    - neither principal nor interest

    Raises ValueError when a payment would take the outstanding principal
    below zero. Rows are returned in the same order as `payments`.
    """
    outstanding = money(principal)
    rows = []
    principal_paid = ZERO
    interest_paid = ZERO
    charges_paid = ZERO
    emi_paid_count = 0
    payments_count = 0
    last_payment_date = None

    for item in payments:
        payment_type = field_value(item, "payment_type")
        payment_date = field_value(item, "payment_date")
        amount = money(field_value(item, "amount"))
        principal_component = field_value(item, "principal_component")
        interest_component = field_value(item, "interest_component")
        is_auto_split = principal_component is None or interest_component is None
        charges_part = ZERO
        rate, _ = terms_on(rate_changes, payment_date, interest_rate)

        if payment_type == LiabilityPaymentType.CHARGES:
            principal_part = ZERO
            interest_part = ZERO
            charges_part = amount
        elif not is_auto_split:
            principal_part = money(principal_component)
            interest_part = money(interest_component)
        else:
            interest_part = ZERO
            if payment_type == LiabilityPaymentType.EMI:
                interest_part = monthly_interest(
                    outstanding,
                    principal,
                    rate,
                    interest_type,
                )
            if field_value(item, "fit"):
                amount = ZERO if outstanding <= 0 else min(amount, outstanding + interest_part)
            interest_part = min(interest_part, amount)
            principal_part = amount - interest_part

        if principal_part > outstanding:
            raise ValueError(
                f"Payment of {amount} on {payment_date} exceeds the "
                f"outstanding principal of {outstanding}."
            )

        outstanding -= principal_part
        skipped = amount <= 0

        if not skipped:
            payments_count += 1
            principal_paid += principal_part
            interest_paid += interest_part
            charges_paid += charges_part
            if payment_type == LiabilityPaymentType.EMI:
                emi_paid_count += 1
            if last_payment_date is None or payment_date > last_payment_date:
                last_payment_date = payment_date

        rows.append({
            "amount": money(amount),
            "principal_paid": money(principal_part),
            "interest_paid": money(interest_part),
            "charges_paid": money(charges_part),
            "outstanding_after": money(outstanding),
            "interest_rate": Decimal(str(rate)),
            "is_auto_split": is_auto_split,
            "skipped": skipped,
        })

    return {
        "rows": rows,
        "outstanding_principal": money(outstanding),
        "principal_paid": money(principal_paid),
        "interest_paid": money(interest_paid),
        "charges_paid": money(charges_paid),
        "total_paid": money(principal_paid + interest_paid + charges_paid),
        "emi_paid_count": emi_paid_count,
        "payments_count": payments_count,
        "last_payment_date": last_payment_date,
    }
