from decimal import Decimal

import pytest

from app.utils.holding_payment_calculator import (
    apply_payment,
    invested_of,
    payment_amount,
    position,
    reverse_payment,
    value_position,
)

D = Decimal


def gold(units="10", average_price="6000", current_price="8500"):
    """10 g bought at 6,000 / g, rate today 8,500 / g."""
    return position(D(units), D(average_price), D(current_price))


def ssy(invested="900000", value="1150000"):
    return value_position(D(invested), D(value))


# -----------------------------
# Holding as units / prices
# -----------------------------
def test_value_holding_is_one_unit():
    holding = ssy()
    assert (holding["units"], holding["average_price"], holding["current_price"]) == (D("1"), D("900000.00"), D("1150000.00"))
    assert invested_of(holding) == D("900000.00")


def test_payment_amount_defaults_to_units_times_price():
    assert payment_amount(D("2.5"), D("8500")) == D("21250.00")
    # paid with making charges / GST
    assert payment_amount(D("2.5"), D("8500"), D("22000")) == D("22000.00")


# -----------------------------
# BUY / SELL (market types)
# -----------------------------
def test_buy_adds_units_at_a_new_average_cost():
    after = apply_payment(gold(), "MARKET", "BUY", D("5"), D("45000"))
    # (60,000 + 45,000) / 15 g
    assert (after["units"], after["average_price"], after["cost_amount"]) == (D("15"), D("7000.0000"), D("45000.00"))
    # the rate of today does not change
    assert after["current_price"] == D("8500")


def test_sell_takes_units_out_at_the_average_cost():
    after = apply_payment(gold(), "MARKET", "SELL", D("4"), D("36000"))
    assert (after["units"], after["average_price"], after["cost_amount"]) == (D("6"), D("6000"), D("24000.00"))
    assert invested_of(after) == D("36000")


def test_sell_everything():
    after = apply_payment(gold(), "MARKET", "SELL", D("10"), D("85000"))
    assert after["units"] == D("0")
    assert after["cost_amount"] == D("60000.00")


def test_cannot_sell_more_than_held():
    with pytest.raises(ValueError, match="Cannot sell 10.5 - only 10 left"):
        apply_payment(gold(), "MARKET", "SELL", D("10.5"), D("1"))


def test_first_buy_of_an_empty_holding():
    after = apply_payment(gold(units="0", average_price="0"), "MARKET", "BUY", D("2"), D("17000"))
    assert (after["units"], after["average_price"]) == (D("2"), D("8500.0000"))


# -----------------------------
# DEPOSIT / WITHDRAWAL (value types)
# -----------------------------
def test_deposit_raises_invested_and_value():
    after = apply_payment(ssy(), "VALUE", "DEPOSIT", amount=D("150000"))
    assert (after["average_price"], after["current_price"], after["cost_amount"]) == (D("1050000.00"), D("1300000.00"), D("150000.00"))
    assert after["units"] == D("1")


def test_withdrawal_takes_its_share_of_the_invested_amount():
    after = apply_payment(ssy(invested="900000", value="1200000"), "VALUE", "WITHDRAWAL", amount=D("600000"))
    # half the value -> half the invested amount
    assert (after["average_price"], after["current_price"], after["cost_amount"]) == (D("450000.00"), D("600000.00"), D("450000.00"))


def test_withdraw_the_whole_value():
    after = apply_payment(ssy(), "VALUE", "WITHDRAWAL", amount=D("1150000"))
    assert (after["average_price"], after["current_price"]) == (D("0.00"), D("0.00"))


def test_cannot_withdraw_more_than_the_value():
    with pytest.raises(ValueError, match="more than the current value of 1150000.00"):
        apply_payment(ssy(), "VALUE", "WITHDRAWAL", amount=D("1150000.01"))


# -----------------------------
# Payment type per valuation mode
# -----------------------------
@pytest.mark.parametrize(
    "mode, payment_type",
    [("MARKET", "DEPOSIT"), ("MARKET", "WITHDRAWAL"), ("VALUE", "BUY"), ("VALUE", "SELL"), ("VALUE", "SIP")],
)
def test_payment_type_must_fit_the_valuation_mode(mode, payment_type):
    with pytest.raises(ValueError, match="transaction_type must be one of"):
        apply_payment(gold(), mode, payment_type, D("1"), D("1"))


# -----------------------------
# Reverse (edit / delete a payment)
# -----------------------------
@pytest.mark.parametrize(
    "start, mode, payment_type, units, amount",
    [
        (gold(), "MARKET", "BUY", D("5"), D("45000")),
        (gold(), "MARKET", "SELL", D("4"), D("36000")),
        (gold(), "MARKET", "SELL", D("10"), D("85000")),
        (ssy(), "VALUE", "DEPOSIT", D("0"), D("150000")),
        (ssy(), "VALUE", "WITHDRAWAL", D("0"), D("575000")),
        (ssy(), "VALUE", "WITHDRAWAL", D("0"), D("1150000")),
    ],
)
def test_reverse_gives_back_the_holding(start, mode, payment_type, units, amount):
    after = apply_payment(start, mode, payment_type, units, amount)
    back = reverse_payment(after, mode, payment_type, units, amount, after["cost_amount"])
    assert back["units"] == start["units"]
    assert invested_of(back) == invested_of(start)
    assert back["current_price"] == start["current_price"]


def test_reverse_a_sell_after_a_later_buy_gives_back_its_cost():
    """The sale took 4 g out at 6,000 - deleting it adds 24,000 back, whatever the average is now."""
    sold = apply_payment(gold(), "MARKET", "SELL", D("4"), D("36000"))
    bought = apply_payment(sold, "MARKET", "BUY", D("4"), D("40000"))
    back = reverse_payment(bought, "MARKET", "SELL", D("4"), D("36000"), sold["cost_amount"])
    # 6 g x 6,000 + 40,000 + 24,000 = 1,00,000 for 14 g
    assert back["units"] == D("14")
    assert back["average_price"] == D("7142.8571")
    # the average cost is kept to 4 decimals (investment_holdings.average_price)
    assert abs(invested_of(back) - D("100000")) < D("0.01")


def test_cannot_reverse_a_buy_whose_units_were_sold():
    bought = apply_payment(gold(units="0", average_price="0"), "MARKET", "BUY", D("5"), D("40000"))
    sold = apply_payment(bought, "MARKET", "SELL", D("3"), D("27000"))
    with pytest.raises(ValueError, match="Only 2 left - the 5 bought were sold since"):
        reverse_payment(sold, "MARKET", "BUY", D("5"), D("40000"), bought["cost_amount"])


def test_cannot_reverse_a_deposit_above_the_current_value():
    """The value was updated lower since (e.g. after a withdrawal) - the deposit cannot be taken back."""
    with pytest.raises(ValueError, match="lower than the deposit of 150000.00"):
        reverse_payment(ssy(value="100000"), "VALUE", "DEPOSIT", D("0"), D("150000"), D("150000"))


def test_reverse_a_deposit_never_leaves_a_negative_invested_amount():
    back = reverse_payment(ssy(invested="100000", value="500000"), "VALUE", "DEPOSIT", D("0"), D("150000"), D("150000"))
    assert (back["average_price"], back["current_price"]) == (D("0"), D("350000.00"))
