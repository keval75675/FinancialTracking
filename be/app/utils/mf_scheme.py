"""
Mutual fund scheme details from the AMFI list (pure functions).

AMFI scheme names carry the plan and option in free text, e.g.
  "Parag Parikh Flexi Cap Fund - Direct Plan - Growth"
  "HDFC Mid-Cap Opportunities Fund - Growth Option - Direct Plan"
  "SBI Blue Chip Fund-Regular Plan-IDCW"
  "Axis Liquid Fund - Direct Plan - Daily IDCW Reinvestment"
Section headings carry the scheme type and category, e.g.
  "Open Ended Schemes(Equity Scheme - Large Cap Fund)"
"""
import re

from app.constants.market_data import OptionType, PlanType

_DIRECT = re.compile(r"\bdirect\b", re.I)
_REGULAR = re.compile(r"\b(regular|retail)\b", re.I)
# IDCW and its older names (dividend / bonus / payout / reinvestment)
_IDCW = re.compile(
    r"idcw|dividend|\bdiv\b|bonus|payout|re-?investment|income distribution",
    re.I,
)
_GROWTH = re.compile(r"growth|\bgr\b|cumulative", re.I)
# Part of a fund's name, not its option ("Dividend Yield Fund - Direct - Growth")
_NAME_WORDS = re.compile(r"dividend\s+yield", re.I)

# "Open Ended Schemes(Equity Scheme - Large Cap Fund)"
_HEADING = re.compile(r"^(?P<scheme_type>[^()]*?Schemes?)\s*\((?P<category>.*)\)\s*$", re.I)


def plan_type_of(name: str | None) -> str:
    """DIRECT when the name says so, else REGULAR (plans before 2013 had no name)."""
    if name and _DIRECT.search(name) and not _REGULAR.search(name):
        return PlanType.DIRECT
    return PlanType.REGULAR


def option_type_of(name: str | None) -> str | None:
    """IDCW / GROWTH, None when the name tells neither (e.g. an ETF)."""
    if not name:
        return None
    name = _NAME_WORDS.sub(" ", name)
    if _IDCW.search(name):
        return OptionType.IDCW
    if _GROWTH.search(name):
        return OptionType.GROWTH
    return None


def is_direct_growth(name: str | None) -> bool:
    """Schemes added to the master list: Direct plan, Growth option."""
    return plan_type_of(name) == PlanType.DIRECT and option_type_of(name) == OptionType.GROWTH


def parse_heading(line: str) -> tuple[str, str] | None:
    """(scheme type, category) of a section heading, None for other lines."""
    match = _HEADING.match(line.strip())
    if not match:
        return None
    return match.group("scheme_type").strip(), match.group("category").strip()
