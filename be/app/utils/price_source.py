"""
Trust of the price sources (app/constants/market_data.py PriceRank) -
pure functions, no database.
"""
from app.constants.market_data import PriceRank

# Unknown sources are the least trusted
UNKNOWN_RANK = max(PriceRank.RANK.values()) + 1


def rank_of(source: str | None) -> int:
    """Lower = more trusted."""
    return PriceRank.RANK.get(source, UNKNOWN_RANK)


def can_replace(stored_source: str | None, new_source: str) -> bool:
    """A stored price is replaced by one from a source as trusted or more."""
    if stored_source is None:
        return True
    return rank_of(new_source) <= rank_of(stored_source)
