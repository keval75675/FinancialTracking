"""
Lookups of the static investment types (app/constants/investment_type.py).

A type missing from the list (stored before it existed) is valued like a
fund / stock and shown under "Other Investments" - as before the list.
"""
from app.constants.investment_type import (
    INVESTMENT_TYPES,
    UNKNOWN_TYPE,
    InvestmentType,
    ValuationMode,
)


def type_info(investment_type: str) -> dict:
    """Settings of a type with its code and label."""
    settings = INVESTMENT_TYPES.get(investment_type)
    if settings is None:
        return {"code": investment_type, "label": investment_type, **UNKNOWN_TYPE}
    return {"code": investment_type, **settings}


def type_label(investment_type: str) -> str:
    return type_info(investment_type)["label"]


def valuation_mode_of(investment_type: str) -> str:
    return type_info(investment_type)["valuation_mode"]


def is_value_type(investment_type: str) -> bool:
    """Invested amount / current value entered as they are (SSY, NSC ...)."""
    return valuation_mode_of(investment_type) == ValuationMode.VALUE


def net_worth_component_of(investment_type: str) -> str:
    return type_info(investment_type)["net_worth_component"]


def stale_after_days(investment_type: str) -> int:
    return type_info(investment_type)["stale_after_days"]


def allows_payments(investment_type: str) -> bool:
    return type_info(investment_type)["allows_payments"]


def is_imported_type(investment_type: str) -> bool:
    """Kept up to date by the CAS import (mutual funds / stocks)."""
    return investment_type in InvestmentType.IMPORTED


def is_priced_by_market_data(investment_type: str) -> bool:
    """Price of the investment master (MF / STOCK) - none on the holding."""
    return type_info(investment_type)["priced_by_market_data"]
