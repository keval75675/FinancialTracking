"""Identifiers of the mutual funds / stocks (app/utils/market_data_identifiers.py)."""
import pytest

from app.utils.market_data_identifiers import amfi_code_of, clean, symbol_key


@pytest.mark.parametrize(
    "value, expected",
    [(None, None), ("", None), ("   ", None), (" TCS ", "TCS"), (122639, "122639")],
)
def test_clean(value, expected):
    assert clean(value) == expected


@pytest.mark.parametrize(
    "values, expected",
    [
        (("122639",), "122639"),
        ((" 12345 ",), "12345"),
        # RTA codes / ISINs / too short or long numbers are not AMFI codes
        (("P8042",), None),
        (("INF879O01027",), None),
        (("1234",), None),
        (("1234567",), None),
        ((None, ""), None),
        # first AMFI code wins - amfi_code of the holding, else its remarks
        ((None, "P8042", "118989"), "118989"),
        (("120503", "118989"), "120503"),
    ],
)
def test_amfi_code_of(values, expected):
    assert amfi_code_of(*values) == expected


@pytest.mark.parametrize(
    "value, expected",
    [(None, None), ("", None), ("tcs", "TCS"), (" 500325 ", "500325"), ("M&M", "M&M")],
)
def test_symbol_key(value, expected):
    assert symbol_key(value) == expected
