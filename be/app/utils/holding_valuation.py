"""
Value of a fund / stock holding from the price of its investment master
(pure functions, no database). The holding stores units and the average
cost only - the price is the master's latest NAV / close, so every user
holding it is valued the same, every day, without touching the holding.

No price yet: the holding is worth 0 (it is flagged as not priced).
"""
from datetime import date, datetime
from decimal import Decimal

from app.utils.holding_payment_calculator import money, to_decimal

HUNDRED = Decimal("100")
PERCENT = Decimal("0.01")


def percentage(part: Decimal, whole: Decimal) -> Decimal:
    if whole <= 0:
        return Decimal("0")
    return (part / whole * HUNDRED).quantize(PERCENT)


def market_valuation(units, average_price, invested_amount, price, previous_close) -> dict:
    """
    units x price of the master. invested_amount: as stored (units x
    average cost when not stored). previous_close: for the day change.
    """
    units = to_decimal(units)
    invested = to_decimal(invested_amount) if invested_amount is not None else units * to_decimal(average_price)
    has_price = price is not None and to_decimal(price) > 0
    price = to_decimal(price) if has_price else Decimal("0")
    value = units * price
    profit = value - invested

    day_change = day_change_percentage = None
    if has_price and previous_close is not None and to_decimal(previous_close) > 0:
        previous = to_decimal(previous_close)
        day_change = money(units * (price - previous))
        day_change_percentage = percentage(price - previous, previous)

    return {
        "current_price": price,
        "invested_amount": money(invested),
        "current_value": money(value),
        "profit_loss": money(profit),
        "profit_percentage": percentage(profit, invested),
        "day_change": day_change,
        "day_change_percentage": day_change_percentage,
        "has_price": has_price,
    }


def valued_at(price_date: date | None) -> datetime | None:
    """Price day as a datetime (compared with the stale limit like last_updated)."""
    if price_date is None:
        return None
    return datetime.combine(price_date, datetime.min.time())
