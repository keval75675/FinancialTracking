"""
Helpers of the market data parsers (pure functions): numbers, dates and
CSV files read by their header names.
"""
import csv
import io
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

# Values meaning "no value" in the files
EMPTY_VALUES = {"", "-", "N.A.", "NA", "N/A", "NULL", "NIL"}


def clean_text(value) -> str | None:
    if value is None:
        return None
    value = str(value).strip()
    if value.upper() in EMPTY_VALUES:
        return None
    return value


def to_decimal(value) -> Decimal | None:
    """"1,234.50" -> Decimal("1234.50"); empty / not a number -> None."""
    value = clean_text(value)
    if value is None:
        return None
    try:
        number = Decimal(value.replace(",", ""))
    except InvalidOperation:
        return None
    return number if number.is_finite() else None


def to_int(value) -> int | None:
    number = to_decimal(value)
    return int(number) if number is not None else None


def to_date(value, formats: tuple[str, ...]) -> date | None:
    value = clean_text(value)
    if value is None:
        return None
    for text_format in formats:
        try:
            return datetime.strptime(value, text_format).date()
        except ValueError:
            continue
    return None


def header_key(name: str) -> str:
    """" ISIN NUMBER" / "ISIN_NUMBER" / "IsinNumber" -> "isinnumber"."""
    return re.sub(r"[^a-z0-9]", "", (name or "").lower())


def read_rows(text: str) -> list[dict]:
    """
    Rows of a CSV file as {header key: value} (header_key names, values
    stripped). Blank lines are skipped.
    """
    text = (text or "").lstrip("\ufeff")
    reader = csv.reader(io.StringIO(text))
    headers = None
    rows = []
    for values in reader:
        if not values or all(not value.strip() for value in values):
            continue
        if headers is None:
            headers = [header_key(value) for value in values]
            continue
        rows.append({
            header: values[index].strip() if index < len(values) else ""
            for index, header in enumerate(headers)
            if header
        })
    return rows


def pick(row: dict, *names: str):
    """First of the header keys present in the row."""
    for name in names:
        if name in row:
            return row[name]
    return None


def has_columns(rows: list[dict], *names: str) -> bool:
    return bool(rows) and all(name in rows[0] for name in names)
