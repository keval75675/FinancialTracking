from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from dateutil.relativedelta import relativedelta

from app.constants.fixed_deposit import (
    CompoundingFrequency,
    InterestPayout,
    DAYS_IN_YEAR,
)

TWO_PLACES = Decimal("0.01")
HUNDRED = Decimal("100")


def money(value) -> Decimal:
    return Decimal(value).quantize(
        TWO_PLACES,
        rounding=ROUND_HALF_UP,
    )


def calculate_maturity_date(
    start_date: date,
    tenure_months: int,
    tenure_days: int = 0,
) -> date:
    """
    Maturity date = start date + tenure months + tenure days.
    relativedelta clamps the day of month (31 Jan + 1 month = 28/29 Feb)
    which matches how dayjs behaves on the frontend.
    """
    return start_date + relativedelta(
        months=int(tenure_months or 0),
        days=int(tenure_days or 0),
    )


def tenure_in_years(
    tenure_months: int,
    tenure_days: int = 0,
) -> Decimal:
    months = Decimal(int(tenure_months or 0))
    days = Decimal(int(tenure_days or 0))
    return (months / Decimal(12)) + (days / Decimal(DAYS_IN_YEAR))


def compound_amount(
    principal: Decimal,
    interest_rate: Decimal,
    years: Decimal,
    compounding_frequency: str,
) -> Decimal:
    """
    Returns the un-rounded amount of `principal` grown for `years`
    at `interest_rate` % p.a. using the given compounding frequency.
    """
    principal = Decimal(principal)
    rate = Decimal(interest_rate) / HUNDRED

    if years <= 0:
        return principal

    if compounding_frequency == CompoundingFrequency.SIMPLE:
        return principal * (Decimal(1) + rate * years)

    periods_per_year = CompoundingFrequency.PERIODS_PER_YEAR.get(
        compounding_frequency,
        CompoundingFrequency.PERIODS_PER_YEAR[CompoundingFrequency.QUARTERLY],
    )
    n = Decimal(periods_per_year)
    return principal * (Decimal(1) + rate / n) ** (n * years)


def calculate_maturity(
    principal: Decimal,
    interest_rate: Decimal,
    tenure_months: int,
    tenure_days: int,
    compounding_frequency: str,
    interest_payout: str,
) -> dict:
    """
    Returns maturity_amount, total_interest and periodic_payout
    (periodic_payout is 0 for cumulative deposits).

    * CUMULATIVE  -> interest is compounded and paid on maturity.
    * Other payouts -> interest is paid out periodically (simple
      interest), only the principal comes back on maturity.
    """
    principal = Decimal(principal)
    rate = Decimal(interest_rate)
    years = tenure_in_years(tenure_months, tenure_days)

    if interest_payout == InterestPayout.CUMULATIVE:
        maturity_amount = compound_amount(
            principal,
            rate,
            years,
            compounding_frequency,
        )
        total_interest = maturity_amount - principal
        periodic_payout = Decimal(0)
    else:
        total_interest = principal * (rate / HUNDRED) * years
        maturity_amount = principal
        payouts_per_year = InterestPayout.PAYOUTS_PER_YEAR.get(
            interest_payout,
            InterestPayout.PAYOUTS_PER_YEAR[InterestPayout.QUARTERLY],
        )
        periodic_payout = principal * (rate / HUNDRED) / Decimal(payouts_per_year)

    return {
        "maturity_amount": money(maturity_amount),
        "total_interest": money(total_interest),
        "periodic_payout": money(periodic_payout),
    }


def calculate_current_value(
    principal: Decimal,
    interest_rate: Decimal,
    start_date: date,
    maturity_date: date,
    compounding_frequency: str,
    interest_payout: str,
    as_of: date | None = None,
    maturity_amount: Decimal | None = None,
) -> Decimal:
    """
    Value of the deposit as of `as_of` (defaults to today).
    For cumulative deposits the interest accrued so far is added
    to the principal; for payout deposits the value stays at principal.
    """
    as_of = as_of or date.today()
    principal = Decimal(principal)

    if interest_payout != InterestPayout.CUMULATIVE:
        return money(principal)

    if as_of <= start_date:
        return money(principal)

    if as_of >= maturity_date:
        if maturity_amount is not None:
            return money(maturity_amount)
        return money(
            compound_amount(
                principal,
                interest_rate,
                Decimal((maturity_date - start_date).days) / Decimal(DAYS_IN_YEAR),
                compounding_frequency,
            )
        )

    elapsed_years = Decimal((as_of - start_date).days) / Decimal(DAYS_IN_YEAR)
    return money(
        compound_amount(
            principal,
            interest_rate,
            elapsed_years,
            compounding_frequency,
        )
    )


def calculate_progress(
    start_date: date,
    maturity_date: date,
    as_of: date | None = None,
) -> dict:
    """
    Returns days_elapsed, days_remaining, total_days and progress %.
    days_remaining becomes negative once the maturity date is crossed.
    """
    as_of = as_of or date.today()
    total_days = (maturity_date - start_date).days
    days_elapsed = (as_of - start_date).days
    days_remaining = (maturity_date - as_of).days

    if total_days <= 0:
        progress = Decimal(100)
    else:
        clamped = max(0, min(days_elapsed, total_days))
        progress = Decimal(clamped) / Decimal(total_days) * HUNDRED

    return {
        "total_days": total_days,
        "days_elapsed": max(days_elapsed, 0),
        "days_remaining": days_remaining,
        "progress_percentage": money(progress),
    }
