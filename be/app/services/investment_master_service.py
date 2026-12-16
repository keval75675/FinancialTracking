import math
from datetime import date, timedelta

from sqlalchemy import case, func, or_
from sqlalchemy.orm import Session
from app.constants.investment_type import InvestmentType
from app.constants.market_data import (
    DEFAULT_PRICE_RANGE_DAYS,
    DataSource,
    PriceInterval,
    PriceMarket,
    PriceSource,
)
from app.models.investment_holding import InvestmentHolding
from app.models.investment_master import InvestmentMaster
from app.models.investment_transaction import InvestmentTransaction
from app.models.market_data import InvestmentPriceHistory
from app.schemas.investment_master import (
    InvestmentMasterCreate,
    InvestmentMasterUpdate,
    ManualPriceRequest,
)
from app.services.price_history_service import PriceHistoryService
from app.utils.price_series import downsample
from fastapi import HTTPException

class InvestmentMasterService:
    """
    Investments (funds, stocks, gold, saving scheme accounts ...).

    user_id empty = shared (created by the CAS import / market data /
    before masters were per user), set = private to that user (created
    from the screens - e.g. "SSY - Aanya"). A user sees the shared ones
    and their own.

    Shared masters are used by every user - only an admin changes or
    deletes them (app/dependencies.py). A master used by holdings /
    transactions is never deleted (set it inactive instead).

    Masters kept up to date by the market data (data_source AMFI / NSE /
    BSE): their details come from the lists (FEED_LOCKED_FIELDS cannot be
    changed); the exchange of the price (listed ones only), sector,
    category of a stock and status can.
    """

    # Details the lists keep up to date
    FEED_LOCKED_FIELDS = ("investment_type", "code", "name", "isin", "amc_name", "currency")

    # Sort columns of the master list (GET /investments/search)
    SORT_COLUMNS = {
        "name": InvestmentMaster.name,
        "code": InvestmentMaster.code,
        "investment_type": InvestmentMaster.investment_type,
        "amc_name": InvestmentMaster.amc_name,
        "category": InvestmentMaster.category,
        "sector": InvestmentMaster.sector,
        "exchange": InvestmentMaster.exchange,
        "data_source": InvestmentMaster.data_source,
        "last_price": InvestmentMaster.last_price,
        "last_price_date": InvestmentMaster.last_price_date,
        "updated_at": InvestmentMaster.updated_at,
    }

    @staticmethod
    def ensure_can_change(investment: InvestmentMaster, is_admin: bool):
        if investment.user_id is None and not is_admin:
            raise HTTPException(
                status_code=403,
                detail="Shared investments can only be changed by an admin.",
            )

    @staticmethod
    def usage(db: Session, investment_id) -> dict:
        """Holdings / transactions of every user using the master."""
        return {
            "holdings": db.query(InvestmentHolding)
            .filter(InvestmentHolding.investment_id == investment_id)
            .count(),
            "transactions": db.query(InvestmentTransaction)
            .filter(InvestmentTransaction.investment_id == investment_id)
            .count(),
        }

    @staticmethod
    def visible_query(db: Session, user_id):
        return db.query(InvestmentMaster).filter(
            or_(
                InvestmentMaster.user_id.is_(None),
                InvestmentMaster.user_id == user_id,
            )
        )

    @staticmethod
    def get_all(
        db: Session,
        user_id,
        investment_type=None,
        search=None,
        is_active=None,
    ):

        query = InvestmentMasterService.visible_query(db, user_id)
        
        if investment_type:
            query = query.filter(
                InvestmentMaster.investment_type == investment_type
            )
        if is_active is not None:
            query = query.filter(
                InvestmentMaster.is_active == is_active
            )
        if search:
            search = f"%{search}%"
            query = query.filter(
                (InvestmentMaster.code.ilike(search))
                | (InvestmentMaster.name.ilike(search))
                | (InvestmentMaster.amc_name.ilike(search))
            )

        return (
            query.order_by(
                InvestmentMaster.investment_type,
                InvestmentMaster.name,
            )
            .all()
        )

    @staticmethod
    def get_by_id(db, investment_id, user_id):
        return (
            InvestmentMasterService.visible_query(db, user_id)
            .filter(
                InvestmentMaster.id == investment_id
            )
            .first()
        )

    @staticmethod
    def create(
        db: Session,
        data: InvestmentMasterCreate,
        user_id,
    ):
        duplicate = InvestmentMasterService.is_duplicate(
            db,
            user_id,
            data.investment_type,
            data.code,
        )

        if duplicate:
            raise HTTPException(
                status_code=400,
                detail=f"{data.code} already exists."
            )
        investment = InvestmentMaster(
            **data.model_dump(),
            user_id=user_id,
        )

        db.add(investment)
        db.commit()
        db.refresh(investment)
        return investment

    @staticmethod
    def update(
        db: Session,
        investment_id,
        data: InvestmentMasterUpdate,
        user_id,
        is_admin: bool = False,
    ):
        investment = InvestmentMasterService.get_by_id(
            db,
            investment_id,
            user_id,
        )
        if not investment:
            return None
        InvestmentMasterService.ensure_can_change(investment, is_admin)

        duplicate = InvestmentMasterService.is_duplicate(
            db,
            user_id,
            data.investment_type,
            data.code,
            investment_id,
        )

        if duplicate:
            raise HTTPException(
                status_code=400,
                detail=f"{data.code} already exists."
            )

        InvestmentMasterService.check_feed_fields(investment, data)
        InvestmentMasterService.check_exchange(investment, data)
        market_before = PriceHistoryService.market_of(investment)

        for key, value in data.model_dump().items():
            setattr(investment, key, value)

        # another exchange: the latest price of that exchange
        if PriceHistoryService.market_of(investment) != market_before:
            PriceHistoryService.refresh_latest(db, [investment.id])

        db.commit()
        db.refresh(investment)
        return investment

    @staticmethod
    def is_feed(investment: InvestmentMaster) -> bool:
        return investment.data_source in DataSource.FEEDS

    @staticmethod
    def check_feed_fields(investment: InvestmentMaster, data):
        """A master of a list keeps the details of the list."""
        if not InvestmentMasterService.is_feed(investment):
            return
        locked = list(InvestmentMasterService.FEED_LOCKED_FIELDS)
        if investment.data_source == DataSource.AMFI:
            locked.append("category")
        changed = [
            field
            for field in locked
            if (getattr(data, field) or None) != (getattr(investment, field) or None)
        ]
        if changed:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"{investment.name} is kept up to date from {investment.data_source} - "
                    f"{', '.join(changed)} cannot be changed."
                ),
            )

    @staticmethod
    def check_exchange(investment: InvestmentMaster, data):
        """A stock of the lists is priced from an exchange it is listed on."""
        if (
            data.investment_type != InvestmentType.STOCK
            or not InvestmentMasterService.is_feed(investment)
            or data.exchange == investment.exchange
        ):
            return
        listed = {
            PriceMarket.NSE: investment.nse_symbol,
            PriceMarket.BSE: investment.bse_code,
        }
        if data.exchange not in listed or not listed[data.exchange]:
            on = [market for market, code in listed.items() if code]
            raise HTTPException(
                status_code=400,
                detail=f"{investment.name} is listed on {' and '.join(on) or 'no exchange'} only.",
            )

    @staticmethod
    def delete(
        db: Session,
        investment_id,
        user_id,
        is_admin: bool = False,
    ):
        investment = InvestmentMasterService.get_by_id(
            db,
            investment_id,
            user_id,
        )
        if not investment:
            return False
        InvestmentMasterService.ensure_can_change(investment, is_admin)

        usage = InvestmentMasterService.usage(db, investment.id)
        if usage["holdings"] or usage["transactions"]:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"{investment.name} is used by {usage['holdings']} holding(s) and "
                    f"{usage['transactions']} transaction(s) - mark it inactive instead."
                ),
            )

        # its prices go with it (ON DELETE CASCADE in the database -
        # removed here too, whatever the database does)
        db.query(InvestmentPriceHistory).filter(
            InvestmentPriceHistory.investment_id == investment.id
        ).delete(synchronize_session=False)
        db.delete(investment)
        db.commit()
        return True

    @staticmethod
    def is_duplicate(
        db: Session,
        user_id,
        investment_type: str,
        code: str,
        investment_id=None,
    ):
        """Same type and code among the investments the user sees."""

        query = (
            InvestmentMasterService.visible_query(db, user_id)
            .filter(
                InvestmentMaster.investment_type == investment_type,
                InvestmentMaster.code.ilike(code),
            )
        )

        if investment_id:
            query = query.filter(
                InvestmentMaster.id != investment_id
            )

        return query.first()    # -----------------------------
    # Master list (server side filter / sort / page)
    # -----------------------------
    @staticmethod
    def search_text(query, search: str):
        value = f"%{search.strip()}%"
        return query.filter(
            InvestmentMaster.code.ilike(value)
            | InvestmentMaster.name.ilike(value)
            | InvestmentMaster.amc_name.ilike(value)
            | InvestmentMaster.isin.ilike(value)
            | InvestmentMaster.amfi_code.ilike(value)
            | InvestmentMaster.nse_symbol.ilike(value)
            | InvestmentMaster.bse_code.ilike(value)
        )

    @staticmethod
    def search_page(
        db: Session,
        user_id,
        search=None,
        investment_type=None,
        category=None,
        amc_name=None,
        exchange=None,
        sector=None,
        data_source=None,
        plan_type=None,
        option_type=None,
        is_active=None,
        has_price=None,
        sort_by="name",
        sort_order="asc",
        page: int = 1,
        page_size: int = 20,
    ) -> dict:
        query = InvestmentMasterService.visible_query(db, user_id)
        equals = {
            InvestmentMaster.investment_type: investment_type,
            InvestmentMaster.category: category,
            InvestmentMaster.amc_name: amc_name,
            InvestmentMaster.exchange: exchange,
            InvestmentMaster.sector: sector,
            InvestmentMaster.data_source: data_source,
            InvestmentMaster.plan_type: plan_type,
            InvestmentMaster.option_type: option_type,
        }
        for column, value in equals.items():
            if value:
                query = query.filter(column == value)
        if is_active is not None:
            query = query.filter(InvestmentMaster.is_active == is_active)
        if has_price is not None:
            query = query.filter(
                InvestmentMaster.last_price.isnot(None)
                if has_price
                else InvestmentMaster.last_price.is_(None)
            )
        if search and search.strip():
            query = InvestmentMasterService.search_text(query, search)

        total = query.count()
        column = InvestmentMasterService.SORT_COLUMNS.get(sort_by, InvestmentMaster.name)
        ordered = column.desc() if sort_order == "desc" else column.asc()
        items = (
            query.order_by(ordered.nulls_last(), InvestmentMaster.name, InvestmentMaster.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
            .all()
        )
        return {
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": math.ceil(total / page_size) if total else 0,
        }

    @staticmethod
    def lookup(db: Session, user_id, q: str, investment_type=None, limit: int = 20):
        """
        Active investments matching the text - exact code / symbol / ISIN
        first, then names starting with it, then the others.
        """
        text = q.strip()
        query = InvestmentMasterService.visible_query(db, user_id).filter(
            InvestmentMaster.is_active.is_(True)
        )
        if investment_type:
            query = query.filter(InvestmentMaster.investment_type == investment_type)
        query = InvestmentMasterService.search_text(query, text)

        value = text.upper()
        exact = or_(
            func.upper(InvestmentMaster.code) == value,
            func.upper(InvestmentMaster.nse_symbol) == value,
            func.upper(InvestmentMaster.bse_code) == value,
            func.upper(InvestmentMaster.amfi_code) == value,
            func.upper(InvestmentMaster.isin) == value,
        )
        rank = case(
            (exact, 0),
            (InvestmentMaster.name.ilike(f"{text}%"), 1),
            else_=2,
        )
        return query.order_by(rank, InvestmentMaster.name, InvestmentMaster.id).limit(limit).all()

    @staticmethod
    def filter_options(db: Session, user_id, investment_type=None) -> dict:
        base = InvestmentMasterService.visible_query(db, user_id)
        if investment_type:
            base = base.filter(InvestmentMaster.investment_type == investment_type)

        def distinct(column):
            return [
                value
                for (value,) in base.with_entities(column)
                .filter(column.isnot(None), column != "")
                .distinct()
                .order_by(column)
                .all()
            ]

        return {
            "categories": distinct(InvestmentMaster.category),
            "amc_names": distinct(InvestmentMaster.amc_name),
            "sectors": distinct(InvestmentMaster.sector),
            "exchanges": distinct(InvestmentMaster.exchange),
            "data_sources": distinct(InvestmentMaster.data_source),
        }

    # -----------------------------
    # Prices
    # -----------------------------
    @staticmethod
    def get_prices(
        db: Session,
        investment: InvestmentMaster,
        market=None,
        from_date=None,
        to_date=None,
        interval=PriceInterval.DAY,
    ) -> dict:
        """
        Prices for the chart: the market of the master by default (NAV /
        its exchange), the last year up to its latest price by default.
        """
        markets = PriceHistoryService.markets_of(db, investment.id)
        market = market or PriceHistoryService.market_of(investment) or (markets[0] if markets else None)
        to_date = to_date or investment.last_price_date or date.today()
        from_date = from_date or to_date - timedelta(days=DEFAULT_PRICE_RANGE_DAYS)
        if from_date > to_date:
            raise HTTPException(
                status_code=400,
                detail="from_date must be on or before to_date.",
            )
        prices = (
            PriceHistoryService.get_prices(db, investment.id, market, from_date, to_date)
            if market
            else []
        )
        return {
            "investment_id": investment.id,
            "market": market,
            "markets": markets,
            "interval": interval,
            "from_date": from_date,
            "to_date": to_date,
            "prices": downsample(prices, interval),
        }

    @staticmethod
    def set_manual_price(
        db: Session,
        investment: InvestmentMaster,
        data: ManualPriceRequest,
        user_id,
        is_admin: bool = False,
        today: date | None = None,
    ):
        """
        Price of a fund / stock in no market data list (entered by hand) -
        the price of its holdings from then on.
        """
        today = today or date.today()
        if investment.investment_type not in InvestmentType.MARKET_DATA:
            raise HTTPException(
                status_code=400,
                detail="Only mutual funds and stocks are priced on the investment - update the holding instead.",
            )
        if InvestmentMasterService.is_feed(investment):
            raise HTTPException(
                status_code=400,
                detail=f"The price of {investment.name} comes from {investment.data_source}.",
            )
        InvestmentMasterService.ensure_can_change(investment, is_admin)
        if data.price_date > today:
            raise HTTPException(
                status_code=400,
                detail="Price date cannot be in the future.",
            )
        written = PriceHistoryService.record(
            db, investment, data.price_date, data.price, PriceSource.MANUAL
        )
        if not written:
            raise HTTPException(
                status_code=400,
                detail=f"A price of {data.price_date.isoformat()} from a more trusted source is already stored.",
            )
        db.commit()
        db.refresh(investment)
        return investment
