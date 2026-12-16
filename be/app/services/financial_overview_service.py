from datetime import date, datetime, timedelta
from decimal import Decimal

from sqlalchemy.orm import Session

from app.constants.financial_overview import (
    STALE_PRICE_DAYS,
    UPCOMING_DAYS,
    AttentionSeverity,
    AttentionType,
    CompareMode,
    NetWorthComponent,
    ReportPeriod,
    UpcomingType,
)
from app.constants.fixed_deposit import FixedDepositStatus
from app.constants.investment_type import ValuationMode
from app.constants.provident_fund import (
    FINANCIAL_YEAR_START_MONTH,
    PPF_MAX_YEARLY_DEPOSIT,
    PPF_MIN_YEARLY_DEPOSIT,
    PPF_MINIMUM_DUE_FROM_MONTH,
    ProvidentFundStatus,
    SchemeType,
)
from app.constants.liability import LiabilityStatus, LiabilityType
from app.constants.recurring_transaction import RecurringStatus
from app.models.models import Account
from app.services.fixed_deposit_service import FixedDepositService
from app.services.income_expense_report_service import IncomeExpenseReportService
from app.services.investment_holding_service import InvestmentHoldingService
from app.services.liability_service import LiabilityService
from app.services.provident_fund_service import ProvidentFundService
from app.utils.income_expense_calculator import calculate_percentage, money
from app.utils.investment_type import net_worth_component_of, stale_after_days
from app.utils.liability_calculator import count_due, due_date
from app.utils.provident_fund_calculator import financial_year_end, financial_year_of

ZERO = Decimal("0")

# Cash flow cards of the overview (fixed periods - the overview has no date filter)
CASH_FLOW_PERIODS = [
    ReportPeriod.THIS_MONTH,
    ReportPeriod.FY_TO_DATE,
]


class FinancialOverviewService:
    """
    Overview tab of the financial overview - everything as of today:
    net worth (bank accounts + investments + provident funds - liabilities), income /
    expense of this month and of the financial year so far, what needs
    attention and what is coming up. Nothing is stored.
    """

    # -----------------------------
    # Net worth
    # -----------------------------
    @staticmethod
    def get_bank_accounts(db: Session, user_id):
        accounts = (
            db.query(Account)
            .filter(Account.user_id == user_id)
            .order_by(Account.name)
            .all()
        )
        return [
            {
                "account_id": account.id,
                "account_name": account.name,
                "balance": money(account.current_balance or 0),
            }
            for account in accounts
        ]

    @staticmethod
    def is_open_holding(item) -> bool:
        """
        MARKET holdings with units left (sold out ones are kept with 0
        units), VALUE holdings (SSY, NSC ...) with a value left (units are
        always 1).
        """
        if item.get("valuation_mode") == ValuationMode.VALUE:
            return Decimal(str(item["current_value"] or 0)) > 0
        return Decimal(str(item["units"] or 0)) > 0

    @staticmethod
    def open_holdings(db: Session, user_id):
        """Current holdings still held."""
        return [
            item
            for item in InvestmentHoldingService.get_all(db, user_id)
            if FinancialOverviewService.is_open_holding(item)
        ]

    @staticmethod
    def get_active_fixed_deposits(db: Session, user_id, today: date):
        """Active FDs mapped as of `today` (value, maturity, flags)."""
        return [
            FixedDepositService.map_fixed_deposit(item, today)
            for item in FixedDepositService.apply_filters(
                FixedDepositService.base_query(db, user_id),
                status=FixedDepositStatus.ACTIVE,
            ).all()
        ]

    @staticmethod
    def get_open_provident_funds(db: Session, user_id, today: date):
        """Active / inactive EPF and PPF accounts mapped as of `today`."""
        return ProvidentFundService.get_open(db, user_id, today)

    @staticmethod
    def stale_before(today: date, investment_type: str | None = None) -> datetime:
        """
        Holding prices updated before this are flagged as old -
        STALE_PRICE_DAYS, or the days of the investment type (a passbook
        value such as SSY is updated once a year).
        """
        days = stale_after_days(investment_type) if investment_type else STALE_PRICE_DAYS
        return datetime.combine(today - timedelta(days=days), datetime.min.time())

    @staticmethod
    def valued_at(holding):
        """
        When the value of the holding was last known: the price day of a
        fund / stock (market data), the last update of the others.
        """
        return holding.get("valued_at", holding.get("last_updated"))

    @staticmethod
    def is_stale(holding, today: date) -> bool:
        """Price / value too old - or a fund / stock without a price yet."""
        valued = FinancialOverviewService.valued_at(holding)
        return (
            valued is None
            or valued < FinancialOverviewService.stale_before(today, holding["investment_type"])
        )

    @staticmethod
    def build_components(bank_accounts, holdings, fixed_deposits, provident_funds=()):
        """
        Assets of the net worth - bank accounts, holdings by the component
        of their type (app/constants/investment_type.py), active FDs, open
        provident funds (only when there is one). Gold / saving schemes /
        other investments only when held. NetWorthComponent.ORDER.
        """
        components = {
            NetWorthComponent.BANK_ACCOUNTS: {
                "amount": sum((x["balance"] for x in bank_accounts), ZERO),
                "count": len(bank_accounts),
            },
            NetWorthComponent.MUTUAL_FUNDS: {"amount": ZERO, "count": 0},
            NetWorthComponent.STOCKS: {"amount": ZERO, "count": 0},
            NetWorthComponent.FIXED_DEPOSITS: {
                "amount": sum((Decimal(str(x["current_value"])) for x in fixed_deposits), ZERO),
                "count": len(fixed_deposits),
            },
        }

        if provident_funds:
            components[NetWorthComponent.PROVIDENT_FUNDS] = {
                "amount": sum((Decimal(str(x["current_value"])) for x in provident_funds), ZERO),
                "count": len(provident_funds),
            }

        for holding in holdings:
            key = net_worth_component_of(holding["investment_type"])
            component = components.setdefault(key, {"amount": ZERO, "count": 0})
            component["amount"] += Decimal(str(holding["current_value"] or 0))
            component["count"] += 1

        return [
            {
                "component": key,
                "amount": money(components[key]["amount"]),
                "count": components[key]["count"],
            }
            for key in NetWorthComponent.ORDER
            if key in components
        ]

    @staticmethod
    def build_liability_breakdown(liabilities):
        """Outstanding principal of the active liabilities per type (LiabilityType order)."""
        result = []
        for liability_type in LiabilityType.ALL:
            rows = [x for x in liabilities if x["liability_type"] == liability_type]
            if not rows:
                continue
            result.append({
                "liability_type": liability_type,
                "amount": money(sum((Decimal(str(x["outstanding_principal"])) for x in rows), ZERO)),
                "count": len(rows),
            })
        return result

    @staticmethod
    def prices_as_of(holdings):
        """
        Oldest price update of the market priced holdings - their values are
        at least this recent. VALUE holdings (SSY, NSC ...) have no price.
        """
        dates = [
            FinancialOverviewService.valued_at(x)
            for x in holdings
            if FinancialOverviewService.valued_at(x) is not None
            and x.get("valuation_mode", ValuationMode.MARKET) == ValuationMode.MARKET
        ]
        return min(dates).date() if dates else None

    @staticmethod
    def build_net_worth(bank_accounts, holdings, fixed_deposits, liabilities, provident_funds=()):
        components = FinancialOverviewService.build_components(
            bank_accounts,
            holdings,
            fixed_deposits,
            provident_funds,
        )
        total_assets = sum((x["amount"] for x in components), ZERO)
        total_liabilities = sum(
            (Decimal(str(x["outstanding_principal"])) for x in liabilities),
            ZERO,
        )

        # share of the assets - a negative bank balance has no share
        for component in components:
            component["share_percentage"] = calculate_percentage(
                max(component["amount"], ZERO),
                sum((max(x["amount"], ZERO) for x in components), ZERO),
            )

        return {
            "net_worth": money(total_assets - total_liabilities),
            "total_assets": money(total_assets),
            "total_liabilities": money(total_liabilities),
            "components": components,
            "liabilities": FinancialOverviewService.build_liability_breakdown(liabilities),
            "bank_accounts": bank_accounts,
            "prices_as_of": FinancialOverviewService.prices_as_of(holdings),
        }

    # -----------------------------
    # Attention / upcoming
    # -----------------------------
    @staticmethod
    def build_attention(liabilities, fixed_deposits, holdings, today: date, provident_funds=()):
        """
        Things to act on: overdue / due soon EMIs, FDs past or near their
        maturity, holdings with old prices, PPF maturity / deposits of the
        year. Most important first.
        """
        items = []

        for item in liabilities:
            if item["is_overdue"]:
                items.append({
                    "type": AttentionType.OVERDUE_EMI,
                    "severity": AttentionSeverity.DANGER,
                    "reference_id": str(item["id"]),
                    "name": item["name"],
                    "event_date": item["next_due_date"],
                    "amount": item["monthly_emi"],
                    "count": item["overdue_emis"],
                })
            elif item["is_due_soon"]:
                items.append({
                    "type": AttentionType.EMI_DUE_SOON,
                    "severity": AttentionSeverity.WARNING,
                    "reference_id": str(item["id"]),
                    "name": item["name"],
                    "event_date": item["next_due_date"],
                    "amount": item["monthly_emi"],
                    "count": None,
                })

        for item in fixed_deposits:
            if item["is_overdue"]:
                items.append({
                    "type": AttentionType.FD_OVERDUE,
                    "severity": AttentionSeverity.WARNING,
                    "reference_id": str(item["id"]),
                    "name": item["name"],
                    "event_date": item["maturity_date"],
                    "amount": item["maturity_amount"],
                    "count": None,
                })
            elif item["is_maturing_soon"]:
                items.append({
                    "type": AttentionType.FD_MATURING_SOON,
                    "severity": AttentionSeverity.INFO,
                    "reference_id": str(item["id"]),
                    "name": item["name"],
                    "event_date": item["maturity_date"],
                    "amount": item["maturity_amount"],
                    "count": None,
                })

        stale = [
            x for x in holdings
            if FinancialOverviewService.is_stale(x, today)
        ]
        if stale:
            dates = [
                FinancialOverviewService.valued_at(x)
                for x in stale
                if FinancialOverviewService.valued_at(x) is not None
            ]
            items.append({
                "type": AttentionType.STALE_PRICES,
                "severity": AttentionSeverity.WARNING,
                "reference_id": None,
                "name": None,
                # oldest price update (empty = never updated)
                "event_date": min(dates).date() if dates else None,
                "amount": money(sum((Decimal(str(x["current_value"] or 0)) for x in stale), ZERO)),
                "count": len(stale),
            })

        items.extend(FinancialOverviewService.build_ppf_attention(provident_funds, today))

        items.sort(key=lambda x: (
            AttentionSeverity.ORDER[x["severity"]],
            x["event_date"] is None,
            x["event_date"] or date.max,
            (x["name"] or "").lower(),
        ))
        return items

    @staticmethod
    def build_ppf_attention(provident_funds, today: date):
        """
        Open PPF accounts: past maturity (extend / close), maturing soon,
        minimum deposit of the year still due in its last quarter, and the
        yearly limit (per person - all PPF accounts together) crossed.
        """
        items = []
        fy = financial_year_of(today)
        year_end = financial_year_end(fy)
        last_quarter = PPF_MINIMUM_DUE_FROM_MONTH <= today.month < FINANCIAL_YEAR_START_MONTH
        ppf = [x for x in provident_funds if x["scheme_type"] == SchemeType.PPF]

        for item in ppf:
            if item["is_matured"]:
                items.append({
                    "type": AttentionType.PPF_MATURED,
                    "severity": AttentionSeverity.WARNING,
                    "reference_id": str(item["id"]),
                    "name": item["name"],
                    "event_date": item["maturity_date"],
                    "amount": item["current_value"],
                    "count": None,
                })
            elif item["is_maturing_soon"]:
                items.append({
                    "type": AttentionType.PPF_MATURING_SOON,
                    "severity": AttentionSeverity.INFO,
                    "reference_id": str(item["id"]),
                    "name": item["name"],
                    "event_date": item["maturity_date"],
                    "amount": item["current_value"],
                    "count": None,
                })

            if (
                last_quarter
                and item["status"] == ProvidentFundStatus.ACTIVE
                and item["deposits_allowed"]
                and not item["year_minimum_met"]
            ):
                items.append({
                    "type": AttentionType.PPF_MINIMUM_DUE,
                    "severity": AttentionSeverity.WARNING,
                    "reference_id": str(item["id"]),
                    "name": item["name"],
                    "event_date": year_end,
                    # still to deposit
                    "amount": money(max(
                        Decimal(PPF_MIN_YEARLY_DEPOSIT) - Decimal(str(item["current_year_contributions"])),
                        ZERO,
                    )),
                    "count": None,
                })

        this_year = [x for x in ppf if x["current_financial_year"] == fy]
        deposits = sum((Decimal(str(x["current_year_contributions"])) for x in this_year), ZERO)
        if deposits > PPF_MAX_YEARLY_DEPOSIT:
            items.append({
                "type": AttentionType.PPF_LIMIT_EXCEEDED,
                "severity": AttentionSeverity.WARNING,
                "reference_id": None,
                "name": None,
                "event_date": year_end,
                # above the limit
                "amount": money(deposits - PPF_MAX_YEARLY_DEPOSIT),
                # PPF accounts with deposits this year
                "count": len([x for x in this_year if Decimal(str(x["current_year_contributions"])) > 0]),
            })
        return items

    @staticmethod
    def next_emi_date(item, today: date):
        """
        First instalment due on or after today. Unlike next_due_date (the
        oldest unpaid one) this is never in the past - a loan with an
        overdue EMI still has its next EMI coming. None when no EMI is left.
        """
        if not item["has_schedule"] or item["is_fully_paid"] or not item["remaining_emis"]:
            return None

        number = max(
            count_due(item["first_emi_date"], today - timedelta(days=1)) + 1,
            item["emi_paid_count"] + 1,
        )
        if number > item["emi_paid_count"] + item["remaining_emis"]:
            return None
        return due_date(item["first_emi_date"], number)

    @staticmethod
    def build_upcoming(liabilities, fixed_deposits, today: date, provident_funds=()):
        """EMIs due, FDs and PPFs maturing from today to UPCOMING_DAYS ahead, soonest first."""
        last = today + timedelta(days=UPCOMING_DAYS)
        items = []

        for item in liabilities:
            due = FinancialOverviewService.next_emi_date(item, today)
            if due is None or due > last:
                continue
            auto_pay = item.get("auto_pay")
            items.append({
                "type": UpcomingType.EMI,
                "reference_id": str(item["id"]),
                "name": item["name"],
                "event_date": due,
                "amount": item["monthly_emi"],
                "is_auto_pay": bool(auto_pay and auto_pay["status"] == RecurringStatus.ACTIVE),
            })

        for item in fixed_deposits:
            due = item["maturity_date"]
            if not today <= due <= last:
                continue
            items.append({
                "type": UpcomingType.FD_MATURITY,
                "reference_id": str(item["id"]),
                "name": item["name"],
                "event_date": due,
                "amount": item["maturity_amount"],
                "is_auto_pay": False,
            })

        for item in provident_funds:
            due = item.get("maturity_date")
            if item["scheme_type"] != SchemeType.PPF or due is None or not today <= due <= last:
                continue
            items.append({
                "type": UpcomingType.PPF_MATURITY,
                "reference_id": str(item["id"]),
                "name": item["name"],
                "event_date": due,
                "amount": item["current_value"],
                "is_auto_pay": False,
            })

        items.sort(key=lambda x: (x["event_date"], x["name"].lower()))
        return items

    # -----------------------------
    # Overview
    # -----------------------------
    @staticmethod
    def get_overview(
        db: Session,
        user_id,
        today: date | None = None,
    ):
        today = today or date.today()
        start_month = IncomeExpenseReportService.get_financial_year_start_month(db, user_id)

        bank_accounts = FinancialOverviewService.get_bank_accounts(db, user_id)
        holdings = FinancialOverviewService.open_holdings(db, user_id)
        fixed_deposits = FinancialOverviewService.get_active_fixed_deposits(db, user_id, today)
        provident_funds = FinancialOverviewService.get_open_provident_funds(db, user_id, today)
        liabilities = LiabilityService.get_all(
            db,
            user_id,
            status=LiabilityStatus.ACTIVE,
            today=today,
        )

        return {
            "as_of": today,
            "financial_year_start_month": start_month,
            "net_worth": FinancialOverviewService.build_net_worth(
                bank_accounts,
                holdings,
                fixed_deposits,
                liabilities,
                provident_funds,
            ),
            "cash_flow": [
                IncomeExpenseReportService.get_summary(
                    db,
                    user_id,
                    period,
                    CompareMode.PREVIOUS_PERIOD,
                    today,
                    start_month,
                )
                for period in CASH_FLOW_PERIODS
            ],
            "attention": FinancialOverviewService.build_attention(
                liabilities,
                fixed_deposits,
                holdings,
                today,
                provident_funds,
            ),
            "upcoming": FinancialOverviewService.build_upcoming(
                liabilities,
                fixed_deposits,
                today,
                provident_funds,
            ),
        }
