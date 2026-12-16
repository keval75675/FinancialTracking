"""
Pure investment maths for the financial overview (no database access).

Everything is "as of today" and read from the stored records only:
- holdings (mutual funds / stocks / gold / saving schemes ...): current
  value as last updated, grouped by the net worth component of their
  type (app/constants/investment_type.py).
  The gain is only known when a purchase cost is recorded - stocks
  imported from a CAS statement have none, their value counts but they
  are left out of the invested amount and the gain.
- fixed deposits (active): value as of today (FixedDepositService).
  Cumulative FDs grow until maturity; payout FDs stay at the principal,
  their interest is paid out along the way.
- provident funds (open EPF / PPF): balance + interest accrued this
  financial year (ProvidentFundService). Invested = value - interest
  earned (opening balances count as invested); the EPS pension share is
  never part of the value.

Gain = value - invested, of the positions with a known cost.
"""
from calendar import monthrange
from datetime import date, datetime
from decimal import Decimal
from typing import Optional

from app.constants.financial_overview import NetWorthComponent
from app.constants.fixed_deposit import InterestPayout
from app.constants.provident_fund import SchemeType
from app.utils.income_expense_calculator import calculate_percentage, money
from app.utils.investment_type import net_worth_component_of, type_info
from app.utils.report_period import shift_months

ZERO = Decimal("0")
HUNDRED = Decimal("100")

# Order of the asset types in the allocation
ASSET_ORDER = [
    NetWorthComponent.MUTUAL_FUNDS,
    NetWorthComponent.STOCKS,
    NetWorthComponent.FIXED_DEPOSITS,
    NetWorthComponent.PROVIDENT_FUNDS,
    NetWorthComponent.GOLD,
    NetWorthComponent.SAVING_SCHEMES,
    NetWorthComponent.OTHER_INVESTMENTS,
]


def to_decimal(value) -> Decimal:
    return Decimal(str(value or 0))


def gain_percentage(gain: Optional[Decimal], invested: Decimal) -> Optional[Decimal]:
    if gain is None or invested <= 0:
        return None
    return calculate_percentage(gain, invested)


def asset_of(investment_type: str) -> str:
    return net_worth_component_of(investment_type)


# -----------------------------
# Lines
# -----------------------------
def holding_line(holding: dict, stale_before: datetime) -> dict:
    """
    One holding (a mapped InvestmentHoldingService row). invested / gain
    are empty when no purchase cost is recorded. stale_before: price
    updates before this are old (it depends on the type - see
    FinancialOverviewService.stale_before).
    """
    value = to_decimal(holding["current_value"])
    invested = to_decimal(holding["invested_amount"])
    has_cost = invested > 0
    gain = value - invested if has_cost else None
    # price day of a fund / stock (market data), last update of the others
    last_updated = holding.get("valued_at", holding["last_updated"])
    info = type_info(holding["investment_type"])

    return {
        "id": str(holding["id"]),
        "name": holding["investment_name"],
        "code": holding["investment_code"],
        "investment_type": holding["investment_type"],
        "type_label": info["label"],
        "valuation_mode": info["valuation_mode"],
        "asset": asset_of(holding["investment_type"]),
        "account_id": str(holding["investment_account_id"]),
        "account_name": holding["account_name"],
        "category": holding["category"],
        "sector": holding["sector"],
        "units": to_decimal(holding["units"]),
        "average_price": to_decimal(holding["average_price"]) if has_cost else None,
        "current_price": to_decimal(holding["current_price"]),
        "current_value": money(value),
        "invested_amount": money(invested) if has_cost else None,
        "gain": money(gain) if has_cost else None,
        "gain_percentage": gain_percentage(gain, invested),
        "has_cost": has_cost,
        "last_updated": last_updated,
        "is_stale": last_updated is None or last_updated < stale_before,
        # MF / STOCK (market data)
        "has_price": holding.get("has_price", True),
        "price_source": holding.get("price_source"),
        "day_change": holding.get("day_change"),
        "day_change_percentage": holding.get("day_change_percentage"),
    }


def fd_line(fd: dict) -> dict:
    """
    One active fixed deposit (a mapped FixedDepositService row).
    interest_earned: accrued so far (cumulative) or paid out so far,
    pro rata (payout). interest_to_earn: the rest of the interest.
    """
    principal = to_decimal(fd["principal_amount"])
    value = to_decimal(fd["current_value"])
    total_interest = to_decimal(fd["total_interest"])

    if fd["interest_payout"] == InterestPayout.CUMULATIVE:
        earned = max(value - principal, ZERO)
    else:
        progress = min(max(to_decimal(fd["progress_percentage"]), ZERO), HUNDRED)
        earned = total_interest * progress / HUNDRED
    earned = min(earned, total_interest)

    return {
        "id": str(fd["id"]),
        "name": fd["name"],
        "bank_name": fd["bank_name"],
        "account_id": str(fd["investment_account_id"]),
        "account_name": fd["account_name"],
        "principal_amount": money(principal),
        "interest_rate": to_decimal(fd["interest_rate"]),
        "interest_payout": fd["interest_payout"],
        "start_date": fd["start_date"],
        "maturity_date": fd["maturity_date"],
        "maturity_amount": money(fd["maturity_amount"]),
        "current_value": money(value),
        "total_interest": money(total_interest),
        "interest_earned": money(earned),
        "interest_to_earn": money(total_interest - earned),
        "days_remaining": fd["days_remaining"],
        "progress_percentage": money(fd["progress_percentage"]),
        "is_overdue": fd["is_overdue"],
        "is_maturing_soon": fd["is_maturing_soon"],
    }


def pf_line(fund: dict) -> dict:
    """One open EPF / PPF account (a mapped ProvidentFundService row)."""
    return {
        "id": str(fund["id"]),
        "name": fund["name"],
        "scheme_type": fund["scheme_type"],
        "status": fund["status"],
        "institution_name": fund["institution_name"],
        "account_id": str(fund["investment_account_id"]),
        "account_name": fund["account_name"],
        "balance": money(to_decimal(fund["balance"])),
        "accrued_interest": money(to_decimal(fund["accrued_interest"])),
        "current_value": money(to_decimal(fund["current_value"])),
        "invested_amount": money(to_decimal(fund["invested_amount"])),
        "interest_earned": money(to_decimal(fund["interest_earned"])),
        "current_year_contributions": money(to_decimal(fund["current_year_contributions"])),
        "current_interest_rate": to_decimal(fund["current_interest_rate"]),
        "rate_is_provisional": fund["rate_is_provisional"],
        "maturity_date": fund["maturity_date"],
        "days_to_maturity": fund["days_to_maturity"],
        "is_matured": bool(fund["is_matured"]),
        "is_maturing_soon": bool(fund["is_maturing_soon"]),
        "warnings_count": len(fund["warnings"]),
    }


# -----------------------------
# Summary
# -----------------------------
def summarize(holdings: list[dict], deposits: list[dict], provident_funds: list[dict] = ()) -> dict:
    """
    Totals of the portfolio. invested / gain cover the positions with a
    known cost (every FD and provident fund, the holdings with a purchase
    cost).
    """
    with_cost = [x for x in holdings if x["has_cost"]]
    without_cost = [x for x in holdings if not x["has_cost"]]

    total_value = (
        sum((x["current_value"] for x in holdings), ZERO)
        + sum((x["current_value"] for x in deposits), ZERO)
        + sum((x["current_value"] for x in provident_funds), ZERO)
    )
    invested = (
        sum((x["invested_amount"] for x in with_cost), ZERO)
        + sum((x["principal_amount"] for x in deposits), ZERO)
        + sum((x["invested_amount"] for x in provident_funds), ZERO)
    )
    value_with_cost = (
        sum((x["current_value"] for x in with_cost), ZERO)
        + sum((x["current_value"] for x in deposits), ZERO)
        + sum((x["current_value"] for x in provident_funds), ZERO)
    )
    gain = value_with_cost - invested

    return {
        "total_value": money(total_value),
        "total_invested": money(invested),
        "total_gain": money(gain),
        "gain_percentage": gain_percentage(gain, invested),
        "holdings_count": len(holdings),
        "fixed_deposits_count": len(deposits),
        "provident_funds_count": len(provident_funds),
        "without_cost_count": len(without_cost),
        "without_cost_value": money(sum((x["current_value"] for x in without_cost), ZERO)),
    }


# -----------------------------
# Allocation
# -----------------------------
def build_asset_allocation(holdings: list[dict], deposits: list[dict], provident_funds: list[dict] = ()) -> list[dict]:
    """Value / invested / gain / share per asset type (ASSET_ORDER), empty ones left out."""
    positions = [
        {
            "asset": x["asset"],
            "value": x["current_value"],
            "invested": x["invested_amount"],
            "has_cost": x["has_cost"],
        }
        for x in holdings
    ] + [
        {
            "asset": NetWorthComponent.FIXED_DEPOSITS,
            "value": x["current_value"],
            "invested": x["principal_amount"],
            "has_cost": True,
        }
        for x in deposits
    ] + [
        {
            "asset": NetWorthComponent.PROVIDENT_FUNDS,
            "value": x["current_value"],
            "invested": x["invested_amount"],
            "has_cost": True,
        }
        for x in provident_funds
    ]
    total = sum((x["value"] for x in positions), ZERO)

    result = []
    for asset in ASSET_ORDER:
        rows = [x for x in positions if x["asset"] == asset]
        if not rows:
            continue
        amount = sum((x["value"] for x in rows), ZERO)
        with_cost = [x for x in rows if x["has_cost"]]
        invested = sum((x["invested"] for x in with_cost), ZERO)
        gain = sum((x["value"] for x in with_cost), ZERO) - invested if with_cost else None
        result.append({
            "asset": asset,
            "amount": money(amount),
            "invested_amount": money(invested) if with_cost else None,
            "gain": money(gain) if gain is not None else None,
            "gain_percentage": gain_percentage(gain, invested),
            "count": len(rows),
            "share_percentage": calculate_percentage(amount, total),
            "without_cost_value": money(sum((x["value"] for x in rows if not x["has_cost"]), ZERO)),
        })
    return result


def build_account_allocation(
    holdings: list[dict],
    deposits: list[dict],
    account_types: dict,
    provident_funds: list[dict] = (),
) -> list[dict]:
    """Value per investment account (demat, folios, bank FDs, EPF / PPF ...), biggest first."""
    accounts = {}
    for line in list(holdings) + list(deposits) + list(provident_funds):
        account = accounts.setdefault(line["account_id"], {
            "account_id": line["account_id"],
            "account_name": line["account_name"],
            "account_type": account_types.get(line["account_id"]),
            "amount": ZERO,
            "count": 0,
        })
        account["amount"] += line["current_value"]
        account["count"] += 1

    total = sum((x["amount"] for x in accounts.values()), ZERO)
    result = [
        {
            **account,
            "amount": money(account["amount"]),
            "share_percentage": calculate_percentage(account["amount"], total),
        }
        for account in accounts.values()
    ]
    result.sort(key=lambda x: (-x["amount"], (x["account_name"] or "").lower()))
    return result


def build_group_allocation(holdings: list[dict], key: str) -> list[dict]:
    """
    Value of the holdings per `key` (category of the funds, sector of the
    stocks) - share of these holdings. Empty names are one group (None).
    """
    groups = {}
    for line in holdings:
        name = (line[key] or "").strip() or None
        group = groups.setdefault(name, {"name": name, "amount": ZERO, "count": 0})
        group["amount"] += line["current_value"]
        group["count"] += 1

    total = sum((x["amount"] for x in groups.values()), ZERO)
    result = [
        {
            **group,
            "amount": money(group["amount"]),
            "share_percentage": calculate_percentage(group["amount"], total),
        }
        for group in groups.values()
    ]
    # "not specified" last
    result.sort(key=lambda x: (x["name"] is None, -x["amount"], (x["name"] or "").lower()))
    return result


# -----------------------------
# Holdings
# -----------------------------
def add_shares(holdings: list[dict], total_value: Decimal) -> list[dict]:
    """Share of the portfolio of every holding, biggest first."""
    result = [
        {**line, "share_percentage": calculate_percentage(line["current_value"], total_value)}
        for line in holdings
    ]
    result.sort(key=lambda x: (-x["current_value"], x["name"].lower()))
    return result


def build_top_movers(holdings: list[dict], limit: int) -> dict:
    """Best / worst holdings by gain % - only holdings with a known cost."""
    known = [x for x in holdings if x["gain_percentage"] is not None]
    gainers = sorted(
        (x for x in known if x["gain_percentage"] > 0),
        key=lambda x: (-x["gain_percentage"], -x["current_value"]),
    )
    losers = sorted(
        (x for x in known if x["gain_percentage"] < 0),
        key=lambda x: (x["gain_percentage"], -x["current_value"]),
    )
    return {
        "gainers": gainers[:limit],
        "losers": losers[:limit],
    }


def build_concentration(
    holdings: list[dict],
    deposits: list[dict],
    top_count: int,
    provident_funds: list[dict] = (),
) -> dict:
    """Share of the portfolio held by the `top_count` biggest positions (holdings, FDs, provident funds)."""
    positions = [
        {"name": x["name"], "asset": x["asset"], "amount": x["current_value"]}
        for x in holdings
    ] + [
        {"name": x["name"], "asset": NetWorthComponent.FIXED_DEPOSITS, "amount": x["current_value"]}
        for x in deposits
    ] + [
        {"name": x["name"], "asset": NetWorthComponent.PROVIDENT_FUNDS, "amount": x["current_value"]}
        for x in provident_funds
    ]
    positions.sort(key=lambda x: (-x["amount"], x["name"].lower()))
    total = sum((x["amount"] for x in positions), ZERO)

    top = [
        {**x, "share_percentage": calculate_percentage(x["amount"], total)}
        for x in positions[:top_count]
    ]
    return {
        "positions_count": len(positions),
        "top_count": len(top),
        "top_share_percentage": calculate_percentage(sum((x["amount"] for x in top), ZERO), total),
        "top_positions": top,
    }


# -----------------------------
# Fixed deposits
# -----------------------------
def build_maturity_ladder(deposits: list[dict], today: date, months: int) -> dict:
    """
    Maturity amount per month, from this month for `months` months.
    Past maturity (still active) and maturing later are totals of their own.
    """
    first = today.replace(day=1)
    buckets = []
    for index in range(months):
        start = shift_months(first, index)
        end = start.replace(day=monthrange(start.year, start.month)[1])
        buckets.append({
            "key": start.strftime("%Y-%m"),
            "label": start.strftime("%b %Y"),
            "start_date": start,
            "end_date": end,
            "amount": ZERO,
            "principal_amount": ZERO,
            "count": 0,
        })
    last = buckets[-1]["end_date"] if buckets else first

    overdue = {"amount": ZERO, "principal_amount": ZERO, "count": 0}
    later = {"amount": ZERO, "principal_amount": ZERO, "count": 0}
    for deposit in deposits:
        maturity = deposit["maturity_date"]
        if maturity < today:
            target = overdue
        elif maturity > last:
            target = later
        else:
            target = buckets[(maturity.year - first.year) * 12 + maturity.month - first.month]
        target["amount"] += deposit["maturity_amount"]
        target["principal_amount"] += deposit["principal_amount"]
        target["count"] += 1

    def finish(item):
        return {key: money(value) if isinstance(value, Decimal) else value for key, value in item.items()}

    return {
        "months": [finish(x) for x in buckets],
        "overdue": finish(overdue),
        "later": finish(later),
    }


def summarize_deposits(deposits: list[dict]) -> dict:
    principal = sum((x["principal_amount"] for x in deposits), ZERO)
    weighted_rate = sum((x["principal_amount"] * x["interest_rate"] for x in deposits), ZERO)
    return {
        "active_count": len(deposits),
        "total_principal": money(principal),
        "total_current_value": money(sum((x["current_value"] for x in deposits), ZERO)),
        "total_maturity_amount": money(sum((x["maturity_amount"] for x in deposits), ZERO)),
        "interest_earned": money(sum((x["interest_earned"] for x in deposits), ZERO)),
        "interest_to_earn": money(sum((x["interest_to_earn"] for x in deposits), ZERO)),
        # weighted by the principal
        "average_interest_rate": money(weighted_rate / principal if principal > 0 else 0),
        "maturing_soon_count": len([x for x in deposits if x["is_maturing_soon"]]),
        "overdue_count": len([x for x in deposits if x["is_overdue"]]),
    }


# -----------------------------
# Provident funds
# -----------------------------
def summarize_provident_funds(funds: list[dict]) -> dict:
    """Totals of the open EPF / PPF accounts, biggest first."""
    def total(rows, key):
        return money(sum((x[key] for x in rows), ZERO))

    epf = [x for x in funds if x["scheme_type"] == SchemeType.EPF]
    ppf = [x for x in funds if x["scheme_type"] == SchemeType.PPF]
    return {
        "count": len(funds),
        "epf_count": len(epf),
        "ppf_count": len(ppf),
        "total_value": total(funds, "current_value"),
        "total_balance": total(funds, "balance"),
        "accrued_interest": total(funds, "accrued_interest"),
        "invested_amount": total(funds, "invested_amount"),
        "interest_earned": total(funds, "interest_earned"),
        "current_year_contributions": total(funds, "current_year_contributions"),
        "epf_value": total(epf, "current_value"),
        "ppf_value": total(ppf, "current_value"),
        "funds": sorted(funds, key=lambda x: (-x["current_value"], x["name"].lower())),
    }
