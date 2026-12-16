from app.constants.financial_overview import STALE_PRICE_DAYS
from app.constants.investment_transaction_type import InvestmentTransactionType
from app.constants.investment_type import (
    INVESTMENT_TYPES,
    VALUE_STALE_DAYS,
    InvestmentType,
    ValuationMode,
)
from app.utils.investment_type import (
    allows_payments,
    is_imported_type,
    is_value_type,
    net_worth_component_of,
    stale_after_days,
    type_info,
    type_label,
    valuation_mode_of,
)


# -----------------------------
# Static list
# -----------------------------
def test_every_type_has_its_settings():
    assert list(INVESTMENT_TYPES) == InvestmentType.ALL
    for settings in INVESTMENT_TYPES.values():
        assert settings["valuation_mode"] in ValuationMode.ALL
        assert settings["label"]
        # units / prices are labelled for the market priced types only
        assert (settings["unit_label"] is None) == (settings["valuation_mode"] == ValuationMode.VALUE)


def test_net_worth_component_of_each_type():
    assert {code: net_worth_component_of(code) for code in InvestmentType.ALL} == {
        "MF": "MUTUAL_FUNDS",
        "STOCK": "STOCKS",
        "GOLD": "GOLD",
        "NPS": "OTHER_INVESTMENTS",
        "SSY": "SAVING_SCHEMES",
        "NSC": "SAVING_SCHEMES",
        "KVP": "SAVING_SCHEMES",
        "SCSS": "SAVING_SCHEMES",
        "PO_RD": "SAVING_SCHEMES",
        "LIC": "OTHER_INVESTMENTS",
        "OTHER": "OTHER_INVESTMENTS",
    }


def test_valuation_modes():
    assert [code for code in InvestmentType.ALL if valuation_mode_of(code) == ValuationMode.MARKET] == ["MF", "STOCK", "GOLD", "NPS"]
    assert is_value_type("SSY") is True
    assert is_value_type("GOLD") is False


def test_gold_labels_and_stale_days():
    gold = type_info("GOLD")
    assert (gold["label"], gold["unit_label"], gold["price_label"]) == ("Gold", "Grams", "Rate / gram")
    assert stale_after_days("GOLD") == STALE_PRICE_DAYS
    assert stale_after_days("SSY") == VALUE_STALE_DAYS == 365
    assert type_label("SSY") == "Sukanya Samriddhi Yojana"


def test_payments_are_for_the_manual_types_only():
    # funds / stocks come from the CAS statement
    assert [code for code in InvestmentType.ALL if not allows_payments(code)] == ["MF", "STOCK"]
    assert [code for code in InvestmentType.ALL if is_imported_type(code)] == ["MF", "STOCK"]
    assert InvestmentTransactionType.PAYMENTS == {
        "MARKET": ["BUY", "SELL"],
        "VALUE": ["DEPOSIT", "WITHDRAWAL"],
    }


# -----------------------------
# Types outside the list
# -----------------------------
def test_unknown_type_is_an_other_investment_valued_like_a_fund():
    info = type_info("CRYPTO")
    assert (info["code"], info["label"]) == ("CRYPTO", "CRYPTO")
    assert info["valuation_mode"] == ValuationMode.MARKET
    assert net_worth_component_of("CRYPTO") == "OTHER_INVESTMENTS"
    assert allows_payments("CRYPTO") is False
    assert is_imported_type("CRYPTO") is False
    assert stale_after_days("CRYPTO") == STALE_PRICE_DAYS
