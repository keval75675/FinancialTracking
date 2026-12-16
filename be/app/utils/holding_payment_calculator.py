"""
Pure maths of the manual payments of a holding (no database access).

A holding is stored as units, average_price and current_price:
- MARKET types (GOLD, NPS ...): units (grams), average_price = cost per
  unit, current_price = rate per unit.
- VALUE types (SSY, NSC ...): units = 1, average_price = invested amount,
  current_price = current value.
Invested amount = units x average_price (average cost method).

What a payment does:
  BUY         units + quantity, invested + amount -> new average cost
  SELL        units - quantity, taken out at the average cost (the
              average cost does not change)
  DEPOSIT     invested + amount, value + amount
  WITHDRAWAL  value - amount, invested - its share of the withdrawal
              (invested x amount / value)

cost_amount is the invested amount a payment added (BUY / DEPOSIT) or
took out (SELL / WITHDRAWAL). It is stored with the payment, so reversing
the payment (edit / delete) gives back exactly what it changed - whatever
happened to the average cost since.

Raises ValueError when a payment takes out more than the holding has.
"""
from decimal import Decimal, ROUND_HALF_UP

from app.constants.investment_transaction_type import InvestmentTransactionType

ZERO = Decimal("0")
ONE = Decimal("1")
PAISA = Decimal("0.01")
# investment_holdings.average_price / current_price: Numeric(18, 4)
PRICE_PLACES = Decimal("0.0001")


def to_decimal(value) -> Decimal:
    return Decimal(str(value or 0))


def money(value) -> Decimal:
    return Decimal(str(value)).quantize(PAISA, rounding=ROUND_HALF_UP)


def price(value) -> Decimal:
    return Decimal(str(value)).quantize(PRICE_PLACES, rounding=ROUND_HALF_UP)


def format_number(value) -> str:
    """10.500000 -> 10.5, 1000.00 -> 1000"""
    return f"{to_decimal(value).normalize():f}"


def position(units, average_price, current_price) -> dict:
    return {
        "units": to_decimal(units),
        "average_price": to_decimal(average_price),
        "current_price": to_decimal(current_price),
    }


def value_position(invested_amount, current_value) -> dict:
    """A VALUE holding (SSY, NSC ...) as units / prices."""
    return position(ONE, money(to_decimal(invested_amount)), money(to_decimal(current_value)))


def invested_of(holding: dict) -> Decimal:
    return holding["units"] * holding["average_price"]


def payment_amount(units, unit_price, amount=None) -> Decimal:
    """BUY / SELL: the amount entered, else units x price."""
    if amount is not None:
        return money(to_decimal(amount))
    return money(to_decimal(units) * to_decimal(unit_price))


# -----------------------------
# MARKET (units)
# -----------------------------
def average_cost(invested: Decimal, units: Decimal) -> Decimal:
    if units <= 0:
        return ZERO
    return price(max(invested, ZERO) / units)


def buy(holding: dict, units, amount) -> dict:
    quantity = to_decimal(units)
    new_units = holding["units"] + quantity
    invested = invested_of(holding) + to_decimal(amount)
    return {
        **holding,
        "units": new_units,
        "average_price": average_cost(invested, new_units),
        "cost_amount": money(to_decimal(amount)),
    }


def sell(holding: dict, units) -> dict:
    quantity = to_decimal(units)
    if quantity > holding["units"]:
        raise ValueError(
            f"Cannot sell {format_number(quantity)} - only {format_number(holding['units'])} left."
        )
    return {
        **holding,
        "units": holding["units"] - quantity,
        "cost_amount": money(quantity * holding["average_price"]),
    }


def undo_buy(holding: dict, units, cost_amount) -> dict:
    quantity = to_decimal(units)
    new_units = holding["units"] - quantity
    if new_units < 0:
        raise ValueError(
            f"Only {format_number(holding['units'])} left - the {format_number(quantity)} bought "
            "were sold since. Remove those sales first."
        )
    invested = invested_of(holding) - to_decimal(cost_amount)
    return {
        **holding,
        "units": new_units,
        "average_price": average_cost(invested, new_units),
    }


def undo_sell(holding: dict, units, cost_amount) -> dict:
    quantity = to_decimal(units)
    new_units = holding["units"] + quantity
    invested = invested_of(holding) + to_decimal(cost_amount)
    return {
        **holding,
        "units": new_units,
        "average_price": average_cost(invested, new_units),
    }


# -----------------------------
# VALUE (amounts)
# -----------------------------
def deposit(holding: dict, amount) -> dict:
    amount = money(to_decimal(amount))
    return {
        **holding,
        "average_price": holding["average_price"] + amount,
        "current_price": holding["current_price"] + amount,
        "cost_amount": amount,
    }


def withdraw(holding: dict, amount) -> dict:
    amount = money(to_decimal(amount))
    value = holding["current_price"]
    if amount > value:
        raise ValueError(
            f"Withdrawal of {amount} is more than the current value of {money(value)}."
        )
    cost = money(holding["average_price"] * amount / value)
    return {
        **holding,
        "average_price": holding["average_price"] - cost,
        "current_price": value - amount,
        "cost_amount": cost,
    }


def undo_deposit(holding: dict, amount, cost_amount) -> dict:
    amount = money(to_decimal(amount))
    value = holding["current_price"]
    if amount > value:
        raise ValueError(
            f"The current value ({money(value)}) is lower than the deposit of {amount} - "
            "update the value of the holding first."
        )
    return {
        **holding,
        "average_price": max(holding["average_price"] - to_decimal(cost_amount), ZERO),
        "current_price": value - amount,
    }


def undo_withdrawal(holding: dict, amount, cost_amount) -> dict:
    return {
        **holding,
        "average_price": holding["average_price"] + to_decimal(cost_amount),
        "current_price": holding["current_price"] + money(to_decimal(amount)),
    }


# -----------------------------
# Apply / reverse
# -----------------------------
def check_payment_type(valuation_mode: str, payment_type: str):
    allowed = InvestmentTransactionType.PAYMENTS.get(valuation_mode, [])
    if payment_type not in allowed:
        raise ValueError(f"transaction_type must be one of {allowed} for this holding.")


def apply_payment(holding: dict, valuation_mode: str, payment_type: str, units=ZERO, amount=ZERO) -> dict:
    """
    Holding (units / average_price / current_price) after the payment,
    with the cost_amount of the payment.
    """
    check_payment_type(valuation_mode, payment_type)
    if payment_type == InvestmentTransactionType.BUY:
        return buy(holding, units, amount)
    if payment_type == InvestmentTransactionType.SELL:
        return sell(holding, units)
    if payment_type == InvestmentTransactionType.DEPOSIT:
        return deposit(holding, amount)
    return withdraw(holding, amount)


def reverse_payment(holding: dict, valuation_mode: str, payment_type: str, units, amount, cost_amount) -> dict:
    """Holding as if the payment was never made."""
    check_payment_type(valuation_mode, payment_type)
    if payment_type == InvestmentTransactionType.BUY:
        return undo_buy(holding, units, cost_amount)
    if payment_type == InvestmentTransactionType.SELL:
        return undo_sell(holding, units, cost_amount)
    if payment_type == InvestmentTransactionType.DEPOSIT:
        return undo_deposit(holding, amount, cost_amount)
    return undo_withdrawal(holding, amount, cost_amount)
