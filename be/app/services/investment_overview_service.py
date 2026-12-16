from datetime import date

from sqlalchemy.orm import Session

from app.constants.financial_overview import (
    CONCENTRATION_TOP_COUNT,
    MATURITY_LADDER_MONTHS,
    TOP_MOVERS_LIMIT,
    NetWorthComponent,
)
from app.models.investment_account import InvestmentAccount
from app.services.financial_overview_service import FinancialOverviewService
from app.utils.investment_overview_calculator import (
    add_shares,
    build_account_allocation,
    build_asset_allocation,
    build_concentration,
    build_group_allocation,
    build_maturity_ladder,
    build_top_movers,
    fd_line,
    holding_line,
    pf_line,
    summarize,
    summarize_deposits,
    summarize_provident_funds,
)


class InvestmentOverviewService:
    """
    Investments tab of the financial overview - as of today, from the
    stored holdings, fixed deposits and provident funds only (no
    transactions, no date filter). Nothing is stored.

    The total value is the same as the investments of the net worth on
    the overview tab (open holdings + active FDs + open EPF / PPF).
    """

    @staticmethod
    def get_account_types(db: Session, user_id) -> dict:
        """{investment account id: account type (MF / STOCK / FD ...)}"""
        return {
            str(row.id): row.account_type
            for row in db.query(InvestmentAccount.id, InvestmentAccount.account_type)
            .filter(InvestmentAccount.user_id == user_id)
            .all()
        }

    @staticmethod
    def get_investments(
        db: Session,
        user_id,
        today: date | None = None,
    ):
        today = today or date.today()

        holdings = [
            holding_line(
                item,
                FinancialOverviewService.stale_before(today, item["investment_type"]),
            )
            for item in FinancialOverviewService.open_holdings(db, user_id)
        ]
        deposits = sorted(
            (
                fd_line(item)
                for item in FinancialOverviewService.get_active_fixed_deposits(db, user_id, today)
            ),
            key=lambda x: (x["maturity_date"], x["name"].lower()),
        )

        provident_funds = [
            pf_line(item)
            for item in FinancialOverviewService.get_open_provident_funds(db, user_id, today)
        ]

        summary = summarize(holdings, deposits, provident_funds)
        holdings = add_shares(holdings, summary["total_value"])
        funds = [x for x in holdings if x["asset"] == NetWorthComponent.MUTUAL_FUNDS]
        stocks = [x for x in holdings if x["asset"] == NetWorthComponent.STOCKS]

        return {
            "as_of": today,
            "prices_as_of": FinancialOverviewService.prices_as_of(
                [
                    {"valued_at": x["last_updated"], "valuation_mode": x["valuation_mode"]}
                    for x in holdings
                ]
            ),
            "stale_count": len([x for x in holdings if x["is_stale"]]),
            "summary": summary,
            "allocation": build_asset_allocation(holdings, deposits, provident_funds),
            "accounts": build_account_allocation(
                holdings,
                deposits,
                InvestmentOverviewService.get_account_types(db, user_id),
                provident_funds,
            ),
            "fund_categories": build_group_allocation(funds, "category"),
            "stock_sectors": build_group_allocation(stocks, "sector"),
            # gold, SSY, NSC ... - every holding by its type
            "investment_types": build_group_allocation(holdings, "type_label"),
            "holdings": holdings,
            "top_movers": build_top_movers(holdings, TOP_MOVERS_LIMIT),
            "concentration": build_concentration(holdings, deposits, CONCENTRATION_TOP_COUNT, provident_funds),
            "fixed_deposits": {
                **summarize_deposits(deposits),
                "ladder": build_maturity_ladder(deposits, today, MATURITY_LADDER_MONTHS),
                "deposits": deposits,
            },
            "provident_funds": summarize_provident_funds(provident_funds),
        }
