from datetime import date
from decimal import Decimal

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.constants.investment_type import InvestmentType
from app.constants.market_data import (
    PRICE_BATCH_SIZE,
    PriceMarket,
    PriceRank,
)
from app.models.investment_master import InvestmentMaster
from app.models.market_data import InvestmentPriceHistory
from app.utils.price_source import UNKNOWN_RANK, can_replace

PRICE_COLUMNS = (
    "investment_id",
    "market",
    "price_date",
    "close",
    "open",
    "high",
    "low",
    "previous_close",
    "volume",
    "source",
)

# Masters whose latest price is worked out per statement
REFRESH_BATCH_SIZE = 500


class PriceHistoryService:
    """
    Day end prices (investment_price_history) and the latest price of the
    masters (investment_master.last_price ...).

    One price per investment, market and day. A stored price is replaced
    only by a price from a source as trusted or more (PriceRank): the
    AMFI NAV is never overwritten by a CAS statement NAV of the same day.

    The latest price of a master is the latest price of its market: NAV
    for a fund, the exchange of the master (NSE / BSE) for a stock.
    """

    # -----------------------------
    # Market of a master
    # -----------------------------
    @staticmethod
    def market_of(master: InvestmentMaster) -> str | None:
        """NAV for a fund, NSE / BSE for a stock, None for the other types."""
        if master.investment_type == InvestmentType.MF:
            return PriceMarket.NAV
        if master.investment_type != InvestmentType.STOCK:
            return None
        if master.exchange in PriceMarket.EXCHANGES:
            return master.exchange
        if master.nse_symbol:
            return PriceMarket.NSE
        if master.bse_code:
            return PriceMarket.BSE
        return PriceMarket.NSE

    # -----------------------------
    # Writing prices
    # -----------------------------
    @staticmethod
    def insert_statement(db: Session):
        dialect = db.get_bind().dialect.name
        if dialect == "postgresql":
            from sqlalchemy.dialects.postgresql import insert
        elif dialect == "sqlite":
            from sqlalchemy.dialects.sqlite import insert
        else:
            raise NotImplementedError(f"Price upsert not supported on {dialect}")
        return insert

    @staticmethod
    def rank_expression(column):
        return case(PriceRank.RANK, value=column, else_=UNKNOWN_RANK)

    @staticmethod
    def deduplicate(rows: list[dict]) -> list[dict]:
        """
        One row per key (a statement cannot update a row twice): the most
        trusted source, the last one of equal trust.
        """
        kept = {}
        for row in rows:
            key = (row["investment_id"], row["market"], row["price_date"])
            stored = kept.get(key)
            if stored is None or can_replace(stored["source"], row["source"]):
                kept[key] = row
        return list(kept.values())

    @staticmethod
    def upsert(db: Session, rows: list[dict]) -> int:
        """
        Adds / replaces prices (dicts with PRICE_COLUMNS - missing values
        are empty). Returns the prices written (rows not replaced by a less
        trusted source are not counted).
        """
        if not rows:
            return 0
        insert = PriceHistoryService.insert_statement(db)
        table = InvestmentPriceHistory.__table__
        rows = PriceHistoryService.deduplicate(
            [{column: row.get(column) for column in PRICE_COLUMNS} for row in rows]
        )

        written = 0
        for start in range(0, len(rows), PRICE_BATCH_SIZE):
            statement = insert(table).values(rows[start:start + PRICE_BATCH_SIZE])
            excluded = statement.excluded
            statement = statement.on_conflict_do_update(
                index_elements=["investment_id", "market", "price_date"],
                set_={
                    "close": excluded.close,
                    "open": excluded.open,
                    "high": excluded.high,
                    "low": excluded.low,
                    "previous_close": excluded.previous_close,
                    "volume": excluded.volume,
                    "source": excluded.source,
                    "updated_at": func.now(),
                },
                where=(
                    PriceHistoryService.rank_expression(excluded.source)
                    <= PriceHistoryService.rank_expression(table.c.source)
                ),
            )
            result = db.execute(statement)
            written += max(result.rowcount or 0, 0)
        return written

    @staticmethod
    def price_row(master_id, market, price_date, close, source, **values) -> dict:
        return {
            "investment_id": master_id,
            "market": market,
            "price_date": price_date,
            "close": close,
            "source": source,
            **values,
        }

    # -----------------------------
    # Latest price of the masters
    # -----------------------------
    @staticmethod
    def latest_rows(db: Session, investment_ids, since: date | None = None) -> dict:
        """{(investment id, market): [latest row, the one before]}"""
        table = InvestmentPriceHistory
        number = func.row_number().over(
            partition_by=(table.investment_id, table.market),
            order_by=table.price_date.desc(),
        ).label("number")
        query = select(
            table.investment_id,
            table.market,
            table.price_date,
            table.close,
            table.previous_close,
            table.source,
            number,
        ).where(table.investment_id.in_(investment_ids))
        if since is not None:
            query = query.where(table.price_date >= since)
        ranked = query.subquery()

        latest = {}
        for row in db.execute(
            select(ranked).where(ranked.c.number <= 2).order_by(ranked.c.number)
        ).mappings():
            latest.setdefault((row["investment_id"], row["market"]), []).append(row)
        return latest

    @staticmethod
    def apply_latest(master: InvestmentMaster, rows: list) -> bool:
        """Latest price of the master from its 2 latest rows - True when changed."""
        if rows:
            latest = rows[0]
            previous_close = latest["previous_close"]
            if not previous_close and len(rows) > 1:
                previous_close = rows[1]["close"]
            values = {
                "last_price": latest["close"],
                "last_price_date": latest["price_date"],
                "previous_close": previous_close if previous_close and previous_close > 0 else None,
                "price_source": latest["source"],
            }
        else:
            values = {
                "last_price": None,
                "last_price_date": None,
                "previous_close": None,
                "price_source": None,
            }

        changed = False
        for key, value in values.items():
            current = getattr(master, key)
            if isinstance(value, Decimal) and current is not None:
                same = Decimal(str(current)) == value
            else:
                same = current == value
            if not same:
                setattr(master, key, value)
                changed = True
        return changed

    @staticmethod
    def refresh_latest(db: Session, investment_ids, since: date | None = None) -> int:
        """
        Latest price of these masters from the history of their market.
        since: only prices from this day on are looked at (daily jobs -
        keeps the query small); a master without any price since keeps its
        latest price. Returns the masters changed.
        """
        ids = list(dict.fromkeys(investment_ids))
        changed = 0
        for start in range(0, len(ids), REFRESH_BATCH_SIZE):
            chunk = ids[start:start + REFRESH_BATCH_SIZE]
            masters = db.query(InvestmentMaster).filter(InvestmentMaster.id.in_(chunk)).all()
            latest = PriceHistoryService.latest_rows(db, chunk, since)
            for master in masters:
                market = PriceHistoryService.market_of(master)
                if market is None:
                    continue
                rows = latest.get((master.id, market), [])
                if not rows and since is not None:
                    continue
                if PriceHistoryService.apply_latest(master, rows):
                    changed += 1
        db.flush()
        return changed

    # -----------------------------
    # One price (CAS statement / entered by hand)
    # -----------------------------
    @staticmethod
    def record(db: Session, master: InvestmentMaster, price_date: date, price, source: str) -> bool:
        """
        Price of a master on a day (its market) - kept unless a more
        trusted price of that day is stored. Updates its latest price.
        Returns True when written.
        """
        market = PriceHistoryService.market_of(master)
        if market is None or price is None or Decimal(str(price)) <= 0 or price_date is None:
            return False
        written = PriceHistoryService.upsert(
            db,
            [PriceHistoryService.price_row(master.id, market, price_date, Decimal(str(price)), source)],
        )
        PriceHistoryService.refresh_latest(db, [master.id])
        return written > 0

    # -----------------------------
    # Reading prices
    # -----------------------------
    @staticmethod
    def get_prices(db: Session, investment_id, market: str, from_date: date, to_date: date):
        """Prices of a market between two days, oldest first."""
        table = InvestmentPriceHistory
        rows = (
            db.query(table)
            .filter(
                table.investment_id == investment_id,
                table.market == market,
                table.price_date >= from_date,
                table.price_date <= to_date,
            )
            .order_by(table.price_date)
            .all()
        )
        return [
            {
                "price_date": row.price_date,
                "close": row.close,
                "open": row.open,
                "high": row.high,
                "low": row.low,
                "previous_close": row.previous_close,
                "volume": row.volume,
                "source": row.source,
            }
            for row in rows
        ]

    @staticmethod
    def markets_of(db: Session, investment_id) -> list[str]:
        """Markets with prices for an investment (a stock may have NSE and BSE)."""
        rows = (
            db.query(InvestmentPriceHistory.market)
            .filter(InvestmentPriceHistory.investment_id == investment_id)
            .distinct()
            .all()
        )
        return sorted(row.market for row in rows)

    @staticmethod
    def latest_dates(db: Session) -> dict:
        """{market: latest day with prices}"""
        rows = (
            db.query(InvestmentPriceHistory.market, func.max(InvestmentPriceHistory.price_date))
            .group_by(InvestmentPriceHistory.market)
            .all()
        )
        return {market: latest for market, latest in rows}

    @staticmethod
    def latest_date(db: Session, market: str, source: str | None = None) -> date | None:
        query = db.query(func.max(InvestmentPriceHistory.price_date)).filter(
            InvestmentPriceHistory.market == market
        )
        if source is not None:
            query = query.filter(InvestmentPriceHistory.source == source)
        return query.scalar()

    @staticmethod
    def update_history_from(db: Session, investment_ids=None) -> int:
        """investment_master.history_from = oldest price (of every market)."""
        table = InvestmentPriceHistory
        query = db.query(table.investment_id, func.min(table.price_date)).group_by(table.investment_id)
        if investment_ids is not None:
            ids = list(investment_ids)
            if not ids:
                return 0
            query = query.filter(table.investment_id.in_(ids))
        oldest = dict(query.all())
        if not oldest:
            return 0
        changed = 0
        for master in db.query(InvestmentMaster).filter(InvestmentMaster.id.in_(list(oldest))).all():
            if master.history_from != oldest[master.id]:
                master.history_from = oldest[master.id]
                changed += 1
        db.flush()
        return changed
