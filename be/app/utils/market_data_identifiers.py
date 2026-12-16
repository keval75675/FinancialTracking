"""
Identifiers of the mutual funds / stocks (pure functions, no database).
"""
import re

from app.constants.market_data import AMFI_CODE_PATTERN

_AMFI_CODE = re.compile(AMFI_CODE_PATTERN)


def clean(value) -> str | None:
    """Trimmed text, None when empty."""
    if value is None:
        return None
    value = str(value).strip()
    return value or None


def amfi_code_of(*values) -> str | None:
    """
    First value that is an AMFI scheme code (5 / 6 digits) - e.g. the
    amfi_code of a CAS holding, else its remarks (AMFI or RTA code).
    """
    for value in values:
        value = clean(value)
        if value and _AMFI_CODE.match(value):
            return value
    return None


def symbol_key(value) -> str | None:
    """Key of a trading symbol / scrip code in lookups (upper case)."""
    value = clean(value)
    return value.upper() if value else None
