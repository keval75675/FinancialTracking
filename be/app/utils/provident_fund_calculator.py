"""
Pure provident fund maths (no database access) - EPF and PPF.

Only the passbook entries are stored. Everything else is derived here:

- Financial years always run April - March (Indian financial year),
  whatever the financial year start month of the user.
- Interest is worked out month by month and credited once a year, on
  31 March (an opening balance earns from its own month - it is money
  already in the account):
    PPF: on the lowest balance between the 5th and the end of the month -
         deposits up to the 5th earn interest for that month.
    EPF: on the balance at the start of the month, less what is withdrawn
         in the month - contributions earn from the month after they are
         credited.
  The rate of a month is the rate in force on its first day.
- An INTEREST entry is the interest of its financial year (interest_fy) as
  credited / edited by the user. It replaces the calculated interest of
  that year. It is added to the balance on its date when that is inside
  the year (e.g. interest paid with a final settlement), otherwise at the
  end of the year (EPF interest is often credited months later).
- The interest of the current financial year is "accrued": earned up to
  the end of the last complete month, not credited yet.
- Interest is kept to the paisa - passbook figures entered as INTEREST
  entries win anyway.

The EPS (pension) share never counts in the balance - it is information
only.
"""
from calendar import monthrange
from collections import defaultdict
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from dateutil.relativedelta import relativedelta

from app.constants.provident_fund import (
    EPF_DEPOSIT_CUTOFF_DAY,
    FINANCIAL_YEAR_START_MONTH,
    PPF_DEPOSIT_CUTOFF_DAY,
    PPF_EXTENSION_YEARS,
    PPF_MATURING_SOON_DAYS,
    PPF_MAX_YEARLY_DEPOSIT,
    PPF_MIN_YEARLY_DEPOSIT,
    PPF_TENURE_YEARS,
    ContributionFrequency,
    EntryType,
    InterestSource,
    RateSource,
    SchemeType,
    WarningCode,
)

ZERO = Decimal("0")
HUNDRED = Decimal("100")
PAISA = Decimal("0.01")
# % per annum -> rate of one month
MONTHLY_DIVISOR = Decimal("1200")


def to_decimal(value) -> Decimal:
    return Decimal(str(value or 0))


def money(value) -> Decimal:
    return Decimal(str(value)).quantize(PAISA, rounding=ROUND_HALF_UP)


def field_value(item, key):
    """Value of `key` on a model / schema object or a dict (None when missing)."""
    if isinstance(item, dict):
        return item.get(key)
    return getattr(item, key, None)


def format_inr(value) -> str:
    """₹ amount with Indian digit grouping: 150000 -> ₹1,50,000.00"""
    amount = money(value)
    sign = "-" if amount < 0 else ""
    whole, fraction = f"{abs(amount):.2f}".split(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        whole = ",".join(groups + [tail])
    return f"{sign}₹{whole}.{fraction}"


# -----------------------------
# Financial year
# -----------------------------
def financial_year_of(on: date) -> int:
    """Financial year of a date, by its starting year (2024 = FY 2024-25)."""
    return on.year if on.month >= FINANCIAL_YEAR_START_MONTH else on.year - 1


def financial_year_start(financial_year: int) -> date:
    return date(financial_year, FINANCIAL_YEAR_START_MONTH, 1)


def financial_year_end(financial_year: int) -> date:
    return financial_year_start(financial_year + 1) - relativedelta(days=1)


def financial_year_label(financial_year: int) -> str:
    return f"FY {financial_year}-{(financial_year + 1) % 100:02d}"


def month_end(value: date) -> date:
    return value.replace(day=monthrange(value.year, value.month)[1])


# -----------------------------
# PPF maturity
# -----------------------------
def ppf_maturity_date(opening_date: date, extension_blocks: int = 0) -> date:
    """
    15 full financial years after the end of the year of opening (+ 5
    years per extension): opened 10 Jun 2020 (FY 2020-21) -> 1 Apr 2036.
    """
    return financial_year_start(
        financial_year_of(opening_date)
        + 1
        + PPF_TENURE_YEARS
        + PPF_EXTENSION_YEARS * int(extension_blocks or 0)
    )


def ppf_deposits_allowed(
    opening_date: date,
    extension_blocks: int,
    extension_with_contribution: bool,
    on: date,
) -> bool:
    """Deposits are taken until maturity, then only in an extension with deposits."""
    if on < ppf_maturity_date(opening_date):
        return True
    return (
        int(extension_blocks or 0) > 0
        and bool(extension_with_contribution)
        and on < ppf_maturity_date(opening_date, extension_blocks)
    )


def ppf_maturity(
    opening_date: date,
    extension_blocks: int,
    as_of: date,
) -> dict:
    maturity_date = ppf_maturity_date(opening_date, extension_blocks)
    days = (maturity_date - as_of).days
    return {
        "maturity_date": maturity_date,
        "original_maturity_date": ppf_maturity_date(opening_date),
        "days_to_maturity": days,
        "is_matured": days <= 0,
        "is_maturing_soon": 0 < days <= PPF_MATURING_SOON_DAYS,
    }


# -----------------------------
# Interest rates
# -----------------------------
def merge_rates(official, own) -> list[dict]:
    """
    Official rates with the user's own rates - an own rate replaces the
    official rate of the same date. Oldest first.
    """
    result = {}
    for source, rows in ((RateSource.OFFICIAL, official), (RateSource.USER, own)):
        for row in rows or []:
            effective_from = field_value(row, "effective_from")
            replaced = result.get(effective_from)
            result[effective_from] = {
                "id": field_value(row, "id"),
                "scheme_type": field_value(row, "scheme_type"),
                "effective_from": effective_from,
                "interest_rate": to_decimal(field_value(row, "interest_rate")),
                "remarks": field_value(row, "remarks"),
                "source": source,
                # an own rate hiding the official one
                "official_rate": replaced["interest_rate"] if replaced else None,
            }
    return [result[key] for key in sorted(result)]


def rate_on(rates, on: date):
    """
    (rate, is_provisional) in force on `on`: the latest rate from on or
    before that date. Before the first rate: the first rate, provisional.
    No rates at all: (0, True).
    """
    ordered = sorted(rates or [], key=lambda x: field_value(x, "effective_from"))
    if not ordered:
        return ZERO, True

    current = None
    for row in ordered:
        if field_value(row, "effective_from") > on:
            break
        current = row

    if current is None:
        return to_decimal(field_value(ordered[0], "interest_rate")), True
    return to_decimal(field_value(current, "interest_rate")), False


def is_rate_declared(scheme_type: str, rates, financial_year: int) -> bool:
    """
    EPF: the rate of the year is declared (a rate from 1 April of that
    year). PPF rates are notified ahead, every quarter - always declared
    once there is a rate in force.
    """
    start = financial_year_start(financial_year)
    if scheme_type == SchemeType.EPF:
        return any(field_value(x, "effective_from") == start for x in rates or [])
    return any(field_value(x, "effective_from") <= start for x in rates or [])


# -----------------------------
# Ledger
# -----------------------------
def signed_amount(entry) -> Decimal:
    amount = to_decimal(field_value(entry, "amount"))
    return -amount if field_value(entry, "entry_type") in EntryType.DEBITS else amount


def entry_key(entry):
    """Id of a stored entry, the object itself for an unsaved one."""
    return field_value(entry, "id") or id(entry)


def ordered_entries(entries) -> list:
    """Date order - same date: money in before money out. Stable otherwise."""
    return sorted(
        entries or [],
        key=lambda x: (
            field_value(x, "entry_date"),
            EntryType.LEDGER_ORDER.get(field_value(x, "entry_type"), 99),
        ),
    )


def empty_totals() -> dict:
    return defaultdict(lambda: ZERO)


def run_passbook(
    scheme_type: str,
    entries,
    rates,
    as_of: date,
) -> dict:
    """
    Replays the passbook up to `as_of`, year by year, month by month.

    Returns the financial years (oldest first, each with its months), the
    balance after every entry (`balances`, by entry id), the balance with
    the interest credited so far, the accrued interest of the current year
    and the totals.
    """
    cutoff_day = (
        PPF_DEPOSIT_CUTOFF_DAY if scheme_type == SchemeType.PPF else EPF_DEPOSIT_CUTOFF_DAY
    )
    entries = [x for x in ordered_entries(entries) if field_value(x, "entry_date") <= as_of]
    last_fy = financial_year_of(as_of)

    # INTEREST entries: one per year. Inside its year it is a flow on its
    # date, after the year it is credited on 31 March.
    flows = []
    interest_entries = {}
    for entry in entries:
        if field_value(entry, "entry_type") == EntryType.INTEREST:
            interest_fy = field_value(entry, "interest_fy")
            if interest_fy is None or interest_fy > last_fy:
                continue
            interest_entries[interest_fy] = entry
            if field_value(entry, "entry_date") <= financial_year_end(interest_fy):
                flows.append(entry)
        else:
            flows.append(entry)

    years_seen = [financial_year_of(field_value(x, "entry_date")) for x in flows] + list(interest_entries)
    result = {
        "years": [],
        "balances": {},
        "balance": ZERO,
        "accrued_interest": ZERO,
        "current_value": ZERO,
        "opening_balance": ZERO,
        "total_contributions": ZERO,
        "total_withdrawals": ZERO,
        "total_transfers_in": ZERO,
        "total_transfers_out": ZERO,
        "total_interest": ZERO,
        "interest_earned": ZERO,
        "employee_share": ZERO,
        "employer_share": ZERO,
        "vpf_share": ZERO,
        "pension_share": ZERO,
        "current_interest_rate": rate_on(rates, as_of)[0],
        "rate_is_provisional": not is_rate_declared(scheme_type, rates, last_fy),
        "negative_balance": None,
    }
    if not years_seen:
        return result

    balance = ZERO
    totals = empty_totals()

    for fy in range(min(years_seen), last_fy + 1):
        start = financial_year_start(fy)
        end = financial_year_end(fy)
        year_complete = end <= as_of
        declared = is_rate_declared(scheme_type, rates, fy)
        opening = balance
        year_totals = empty_totals()
        months = []
        accrued = ZERO
        projected = ZERO
        provisional = not declared

        year_flows = [x for x in flows if start <= field_value(x, "entry_date") <= end]
        for entry in year_flows:
            entry_type = field_value(entry, "entry_type")
            amount = to_decimal(field_value(entry, "amount"))
            year_totals[entry_type] += amount
            # EPF split of what was contributed (opening balances keep their
            # split on the entry only)
            if entry_type == EntryType.CONTRIBUTION:
                for share in ("employee_share", "employer_share", "vpf_share", "pension_share"):
                    year_totals[share] += to_decimal(field_value(entry, share))

        for index in range(12):
            month_start = start + relativedelta(months=index)
            last_day = month_end(month_start)
            rate, before_first_rate = rate_on(rates, month_start)

            if month_start > as_of:
                # rest of the current year - at today's balance
                projected += max(balance, ZERO) * rate / MONTHLY_DIVISOR
                continue

            provisional = provisional or before_first_rate
            month_flows = [
                x for x in year_flows
                if month_start <= field_value(x, "entry_date") <= last_day
            ]

            # counted for the whole month: an opening balance (money already
            # in the account) and PPF deposits up to the 5th
            def counts_for_month(entry):
                return (
                    field_value(entry, "entry_type") == EntryType.OPENING_BALANCE
                    or field_value(entry, "entry_date").day <= cutoff_day
                )

            running = balance
            for entry in month_flows:
                if counts_for_month(entry):
                    running += signed_amount(entry)
                    result["balances"][entry_key(entry)] = running
            lowest = running
            for entry in month_flows:
                if not counts_for_month(entry):
                    running += signed_amount(entry)
                    lowest = min(lowest, running)
                    result["balances"][entry_key(entry)] = running
            for entry in month_flows:
                balance_after = result["balances"][entry_key(entry)]
                if balance_after < 0 and result["negative_balance"] is None:
                    result["negative_balance"] = {
                        "entry_date": field_value(entry, "entry_date"),
                        "amount": money(-balance_after),
                    }

            eligible = max(lowest, ZERO)
            interest = eligible * rate / MONTHLY_DIVISOR
            is_complete = last_day <= as_of
            if is_complete:
                accrued += interest
            projected += interest
            balance = running

            months.append({
                "month": month_start,
                "label": month_start.strftime("%b %Y"),
                "eligible_balance": money(eligible),
                "interest_rate": rate,
                "interest": money(interest),
                "closing_balance": money(balance),
                "is_complete": is_complete,
            })

        calculated = money(accrued)
        actual = interest_entries.get(fy)
        if actual is not None:
            interest = money(to_decimal(field_value(actual, "amount")))
            source = InterestSource.ACTUAL
            if field_value(actual, "entry_date") > end:
                # credited late - counts from 31 March
                balance += interest
                result["balances"][entry_key(actual)] = balance
            credited = True
        elif year_complete:
            interest = calculated
            source = InterestSource.CALCULATED
            balance += interest
            credited = True
        else:
            interest = calculated
            source = InterestSource.ACCRUED
            credited = False

        if credited:
            totals["interest"] += interest
        else:
            result["accrued_interest"] = interest

        for key, value in year_totals.items():
            totals[key] += value

        result["years"].append({
            "financial_year": fy,
            "label": financial_year_label(fy),
            "start_date": start,
            "end_date": end,
            "is_current": not year_complete,
            "opening_balance": money(opening),
            "opening_balance_entry": money(year_totals[EntryType.OPENING_BALANCE]),
            "contributions": money(year_totals[EntryType.CONTRIBUTION]),
            "employee_share": money(year_totals["employee_share"]),
            "employer_share": money(year_totals["employer_share"]),
            "vpf_share": money(year_totals["vpf_share"]),
            "pension_share": money(year_totals["pension_share"]),
            "transfers_in": money(year_totals[EntryType.TRANSFER_IN]),
            "transfers_out": money(year_totals[EntryType.TRANSFER_OUT]),
            "withdrawals": money(year_totals[EntryType.WITHDRAWAL]),
            "interest": interest,
            "interest_source": source,
            "interest_entry_id": field_value(actual, "id") if actual is not None else None,
            # as per the rates, to compare with the credited interest
            # (current year: up to the end of the last complete month)
            "calculated_interest": calculated,
            # current year: whole year, if nothing else is paid in / out
            "projected_interest": money(projected) if not year_complete else interest,
            "interest_rate": rate_on(rates, start)[0],
            "rate_is_provisional": provisional,
            # balance with the interest of the year when it is credited
            "closing_balance": money(balance),
            "months": months,
        })

    result.update({
        "balance": money(balance),
        "current_value": money(balance + result["accrued_interest"]),
        "opening_balance": money(totals[EntryType.OPENING_BALANCE]),
        "total_contributions": money(totals[EntryType.CONTRIBUTION]),
        "total_withdrawals": money(totals[EntryType.WITHDRAWAL]),
        "total_transfers_in": money(totals[EntryType.TRANSFER_IN]),
        "total_transfers_out": money(totals[EntryType.TRANSFER_OUT]),
        "total_interest": money(totals["interest"]),
        "interest_earned": money(totals["interest"] + result["accrued_interest"]),
        "employee_share": money(totals["employee_share"]),
        "employer_share": money(totals["employer_share"]),
        "vpf_share": money(totals["vpf_share"]),
        "pension_share": money(totals["pension_share"]),
    })
    return result


# -----------------------------
# PPF deposit rules (warnings only)
# -----------------------------
def ppf_year_deposits(entries, financial_year: int) -> Decimal:
    """Deposits (contributions) made in a financial year."""
    start = financial_year_start(financial_year)
    end = financial_year_end(financial_year)
    return money(sum(
        (
            to_decimal(field_value(x, "amount"))
            for x in entries or []
            if field_value(x, "entry_type") == EntryType.CONTRIBUTION
            and start <= field_value(x, "entry_date") <= end
        ),
        ZERO,
    ))


def ppf_tracked_from(opening_date: date, entries) -> int:
    """
    First financial year whose deposits are all recorded: the year of
    opening - or, for an account tracked from an opening balance, the year
    after it (unless the opening balance is from 1 April).
    """
    opening = next(
        (x for x in entries or [] if field_value(x, "entry_type") == EntryType.OPENING_BALANCE),
        None,
    )
    if opening is None:
        return financial_year_of(opening_date)
    opening_on = field_value(opening, "entry_date")
    fy = financial_year_of(opening_on)
    return fy if opening_on == financial_year_start(fy) else fy + 1


def ppf_warnings(
    opening_date: date,
    extension_blocks: int,
    extension_with_contribution: bool,
    entries,
    as_of: date,
) -> list[dict]:
    """
    Deposits above the yearly limit, completed years below the minimum,
    deposits after maturity. Warnings only - nothing is refused.
    """
    warnings = []
    entries = [x for x in entries or [] if field_value(x, "entry_date") <= as_of]
    deposits = [x for x in entries if field_value(x, "entry_type") == EntryType.CONTRIBUTION]
    limit = Decimal(PPF_MAX_YEARLY_DEPOSIT)
    minimum = Decimal(PPF_MIN_YEARLY_DEPOSIT)

    for fy in sorted({financial_year_of(field_value(x, "entry_date")) for x in deposits}):
        total = ppf_year_deposits(deposits, fy)
        if total > limit:
            warnings.append({
                "code": WarningCode.PPF_LIMIT_EXCEEDED,
                "financial_year": fy,
                "entry_date": None,
                "amount": money(total - limit),
                "message": (
                    f"PPF deposits of {financial_year_label(fy)} are {format_inr(total)} - "
                    f"{format_inr(total - limit)} above the {format_inr(limit)} yearly limit. "
                    "The excess earns no interest; record its refund as a withdrawal."
                ),
            })

    maturity = ppf_maturity_date(opening_date, extension_blocks)
    original_maturity = ppf_maturity_date(opening_date)
    for fy in range(ppf_tracked_from(opening_date, entries), financial_year_of(as_of)):
        start = financial_year_start(fy)
        if start >= original_maturity and not (
            int(extension_blocks or 0) > 0 and extension_with_contribution and start < maturity
        ):
            continue
        total = ppf_year_deposits(deposits, fy)
        if total < minimum:
            warnings.append({
                "code": WarningCode.PPF_MINIMUM_NOT_MET,
                "financial_year": fy,
                "entry_date": None,
                "amount": money(minimum - total),
                "message": (
                    f"PPF deposits of {financial_year_label(fy)} are {format_inr(total)} - "
                    f"below the {format_inr(minimum)} yearly minimum. The account is "
                    "discontinued until the missed years are paid with a penalty."
                ),
            })

    for entry in deposits:
        on = field_value(entry, "entry_date")
        if not ppf_deposits_allowed(opening_date, extension_blocks, extension_with_contribution, on):
            warnings.append({
                "code": WarningCode.PPF_DEPOSIT_AFTER_MATURITY,
                "financial_year": financial_year_of(on),
                "entry_date": on,
                "amount": money(to_decimal(field_value(entry, "amount"))),
                "message": (
                    f"Deposit of {format_inr(field_value(entry, 'amount'))} on {on.isoformat()} is after "
                    "maturity - deposits need an extension with contribution."
                ),
            })

    return warnings


def negative_balance_warning(negative) -> list[dict]:
    if not negative:
        return []
    on = negative["entry_date"]
    return [{
        "code": WarningCode.NEGATIVE_BALANCE,
        "financial_year": financial_year_of(on),
        "entry_date": on,
        "amount": negative["amount"],
        "message": (
            f"Withdrawals are {format_inr(negative['amount'])} more than the balance on "
            f"{on.isoformat()} - an interest credit or contribution may be missing."
        ),
    }]


# -----------------------------
# Projection (calculator)
# -----------------------------
def project(
    scheme_type: str,
    start_financial_year: int,
    years: int,
    interest_rate,
    contribution_amount,
    contribution_frequency: str,
    opening_balance=ZERO,
    annual_increase_percentage=ZERO,
) -> dict:
    """
    Balance after `years` financial years at a flat rate, contributing
    `contribution_amount` every month / year (on the 5th - PPF deposits
    earn for that month, EPF contributions from the next month), raised by
    `annual_increase_percentage` every year (salary hikes).
    Uses the same passbook maths as the real accounts.
    """
    start = financial_year_start(start_financial_year)
    entries = []
    if to_decimal(opening_balance) > 0:
        entries.append({
            "entry_date": start,
            "entry_type": EntryType.OPENING_BALANCE,
            "amount": to_decimal(opening_balance),
        })

    growth = Decimal(1) + to_decimal(annual_increase_percentage) / HUNDRED
    for year in range(years):
        fy_start = financial_year_start(start_financial_year + year)
        amount = money(to_decimal(contribution_amount) * growth ** year)
        if amount <= 0:
            continue
        if contribution_frequency == ContributionFrequency.YEARLY:
            dates = [fy_start.replace(day=5)]
        else:
            dates = [(fy_start + relativedelta(months=m)).replace(day=5) for m in range(12)]
        entries.extend(
            {"entry_date": on, "entry_type": EntryType.CONTRIBUTION, "amount": amount}
            for on in dates
        )

    last_fy = start_financial_year + years - 1
    rates = [{"effective_from": start, "interest_rate": to_decimal(interest_rate)}]
    ledger = run_passbook(scheme_type, entries, rates, financial_year_end(last_fy))

    rows = [
        {
            "financial_year": row["financial_year"],
            "label": row["label"],
            "opening_balance": row["opening_balance"],
            "contributions": row["contributions"],
            "interest": row["interest"],
            "closing_balance": row["closing_balance"],
        }
        for row in ledger["years"]
    ]
    return {
        "start_date": start,
        "end_date": financial_year_end(last_fy),
        "opening_balance": money(to_decimal(opening_balance)),
        "total_contributions": ledger["total_contributions"],
        "total_interest": ledger["total_interest"],
        "maturity_amount": ledger["balance"],
        "years": rows,
    }
