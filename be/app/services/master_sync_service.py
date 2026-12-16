from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal

from sqlalchemy.orm import Session

from app.constants.investment_type import InvestmentType
from app.constants.market_data import (
    FUND_ISIN_PREFIX,
    MF_MISSING_DAYS,
    MIN_SCHEMES_FOR_DEACTIVATION,
    STOCK_MISSING_DAYS,
    DataSource,
    PriceMarket,
    SyncWarning,
)
from app.market_data.records import AmfiScheme
from app.models.investment_holding import InvestmentHolding
from app.models.investment_master import InvestmentMaster
from app.models.investment_transaction import InvestmentTransaction
from app.models.market_data import InvestmentPriceHistory
from app.services.market_data_run_service import JobResult, as_utc
from app.utils.mf_scheme import is_direct_growth

# Identifiers unique among the shared masters (database/market_data.sql)
UNIQUE_IDENTIFIERS = ("amfi_code", "nse_symbol", "bse_code")

# ETFs (units of a fund traded on an exchange) get this category
ETF_CATEGORY = "ETF"


def upper(value) -> str | None:
    return value.strip().upper() if value and value.strip() else None


class MasterIndex:
    """
    In-memory lookups of the MF / STOCK masters of every user (private
    copies included - they are merged into the shared master of the list).
    Kept in step with the changes of a sync (reindex after a change).
    """

    def __init__(self, masters):
        self.masters = {}
        # {master id: [(lookup, key)]} - removing a master touches its keys only
        self.keys = {}
        self.by_amfi = defaultdict(set)
        self.by_isin = defaultdict(set)
        self.by_nse = defaultdict(set)
        self.by_bse = defaultdict(set)
        self.by_stock_code = defaultdict(set)
        for master in masters:
            self.add(master)

    def keys_of(self, master: InvestmentMaster):
        keys = []
        if master.isin:
            keys.append((self.by_isin, upper(master.isin)))
        if master.isin_reinvest:
            keys.append((self.by_isin, upper(master.isin_reinvest)))
        if master.investment_type == InvestmentType.MF:
            for code in (master.amfi_code, master.code):
                if upper(code):
                    keys.append((self.by_amfi, upper(code)))
        if master.investment_type == InvestmentType.STOCK and upper(master.code):
            keys.append((self.by_stock_code, upper(master.code)))
        if upper(master.nse_symbol):
            keys.append((self.by_nse, upper(master.nse_symbol)))
        if upper(master.bse_code):
            keys.append((self.by_bse, upper(master.bse_code)))
        return keys

    def add(self, master: InvestmentMaster):
        self.masters[master.id] = master
        keys = self.keys_of(master)
        self.keys[master.id] = keys
        for lookup, key in keys:
            lookup[key].add(master.id)

    def remove(self, master: InvestmentMaster):
        self.masters.pop(master.id, None)
        for lookup, key in self.keys.pop(master.id, []):
            lookup[key].discard(master.id)

    def reindex(self, master: InvestmentMaster):
        self.remove(master)
        self.add(master)

    def get(self, ids) -> list[InvestmentMaster]:
        return [self.masters[master_id] for master_id in ids if master_id in self.masters]

    # -----------------------------
    # Candidates
    # -----------------------------
    def fund_candidates(self, scheme: AmfiScheme) -> list[InvestmentMaster]:
        """Funds with the AMFI code (or as code) or one of the ISINs of the scheme."""
        ids = set(self.by_amfi.get(upper(scheme.amfi_code), set()))
        for isin in scheme.isins:
            ids |= self.by_isin.get(upper(isin), set())
        return [m for m in self.get(ids) if m.investment_type == InvestmentType.MF]

    def stock_candidates(self, isin=None, nse_symbol=None, bse_code=None) -> list[InvestmentMaster]:
        """
        Stocks with the ISIN / NSE symbol / BSE code (or one of them as
        code), and funds with the ISIN (an ETF traded on the exchange).
        """
        ids = set()
        if upper(isin):
            ids |= self.by_isin.get(upper(isin), set())
        for code, lookup in ((nse_symbol, self.by_nse), (bse_code, self.by_bse)):
            if upper(code):
                ids |= lookup.get(upper(code), set())
                ids |= self.by_stock_code.get(upper(code), set())
        candidates = []
        for master in self.get(ids):
            if master.investment_type == InvestmentType.STOCK:
                # a symbol / code match of another ISIN is another company
                if upper(isin) and upper(master.isin) and upper(master.isin) != upper(isin):
                    continue
                candidates.append(master)
            elif (
                master.investment_type == InvestmentType.MF
                and upper(isin)
                and upper(isin).startswith(FUND_ISIN_PREFIX)
                and upper(isin) in {upper(master.isin), upper(master.isin_reinvest)}
            ):
                candidates.append(master)
        return candidates

    def is_exchange_traded(self, isins) -> bool:
        """One of the ISINs is a stock (ETF on an exchange) - not added as a fund."""
        for isin in isins:
            for master in self.get(self.by_isin.get(upper(isin), set())):
                if master.investment_type == InvestmentType.STOCK:
                    return True
        return False

    def holders_of(self, lookup_name: str, value, keep: InvestmentMaster) -> list[InvestmentMaster]:
        lookup = getattr(self, lookup_name)
        return [
            master
            for master in self.get(lookup.get(upper(value), set()))
            if master.id != keep.id
        ]


class MasterSyncService:
    """
    Masters of the market data lists (funds of AMFI, stocks of NSE / BSE).

    Matching: fund by AMFI code / ISIN, stock by ISIN / NSE symbol / BSE
    code - every user's masters. The details of the list overwrite the
    master (made shared); other matching masters (duplicates, private
    copies) are merged into it: their holdings and transactions move to
    it and they are deleted. A duplicate held in the same account as the
    kept master is not merged (MERGE_CONFLICT warning - to be merged by
    hand).
    """

    @staticmethod
    def load_index(db: Session) -> MasterIndex:
        return MasterIndex(
            db.query(InvestmentMaster)
            .filter(InvestmentMaster.investment_type.in_(InvestmentType.MARKET_DATA))
            .all()
        )

    # -----------------------------
    # Keeping one master
    # -----------------------------
    @staticmethod
    def survivor_order(master: InvestmentMaster):
        """Shared masters of a list first, then shared ones, then the oldest."""
        created = as_utc(master.created_at) if master.created_at else None
        return (
            0 if master.user_id is None and master.data_source in DataSource.FEEDS else 1,
            0 if master.user_id is None else 1,
            created is None,
            created or datetime.max,
            str(master.id),
        )

    @staticmethod
    def merge_into(db: Session, index: MasterIndex, duplicate: InvestmentMaster, survivor: InvestmentMaster, result: JobResult) -> bool:
        """Moves the holdings / transactions of the duplicate to the survivor and deletes it."""
        kept = {
            (holding.user_id, holding.investment_account_id, holding.holding_type)
            for holding in db.query(InvestmentHolding).filter(InvestmentHolding.investment_id == survivor.id)
        }
        clash = (
            db.query(InvestmentHolding)
            .filter(InvestmentHolding.investment_id == duplicate.id)
            .all()
        )
        if any((h.user_id, h.investment_account_id, h.holding_type) in kept for h in clash):
            result.conflicts += 1
            result.warn(
                SyncWarning.MERGE_CONFLICT,
                f"{duplicate.name} was not merged into {survivor.name}: the same account holds both "
                "- merge the two holdings by hand.",
                investment_id=str(duplicate.id),
                into_investment_id=str(survivor.id),
            )
            # the survivor takes the identifiers of the list - written
            # now, before the survivor gets them (unique among shared)
            if duplicate.user_id is None:
                for identifier in UNIQUE_IDENTIFIERS:
                    setattr(duplicate, identifier, None)
                index.reindex(duplicate)
                db.flush()
            return False

        db.query(InvestmentHolding).filter(
            InvestmentHolding.investment_id == duplicate.id
        ).update({InvestmentHolding.investment_id: survivor.id}, synchronize_session=False)
        db.query(InvestmentTransaction).filter(
            InvestmentTransaction.investment_id == duplicate.id
        ).update({InvestmentTransaction.investment_id: survivor.id}, synchronize_session=False)
        db.query(InvestmentPriceHistory).filter(
            InvestmentPriceHistory.investment_id == duplicate.id
        ).delete(synchronize_session=False)
        index.remove(duplicate)
        # its transactions were moved - nothing left to cascade
        db.expire(duplicate)
        db.delete(duplicate)
        db.flush()
        result.masters_merged += 1
        return True

    @staticmethod
    def resolve(db: Session, index: MasterIndex, candidates: list, result: JobResult):
        """The master kept among the candidates (others merged into it), None if none."""
        if not candidates:
            return None
        ordered = sorted(candidates, key=MasterSyncService.survivor_order)
        survivor = ordered[0]
        for duplicate in ordered[1:]:
            MasterSyncService.merge_into(db, index, duplicate, survivor, result)
        return survivor

    @staticmethod
    def release_identifiers(db: Session, index: MasterIndex, master: InvestmentMaster, values: dict):
        """
        An AMFI code / NSE symbol / BSE code going to this master is taken
        off the other shared masters (a symbol re-used after a rename).
        """
        lookups = {"amfi_code": "by_amfi", "nse_symbol": "by_nse", "bse_code": "by_bse"}
        released = False
        for identifier, lookup_name in lookups.items():
            value = values.get(identifier)
            if not value:
                continue
            for other in index.holders_of(lookup_name, value, master):
                if other.user_id is None and upper(getattr(other, identifier)) == upper(value):
                    setattr(other, identifier, None)
                    index.reindex(other)
                    released = True
        if released:
            db.flush()

    @staticmethod
    def assign(master: InvestmentMaster, values: dict) -> bool:
        """Sets the values - True when one changed."""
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
    def mark_seen(master: InvestmentMaster, now: datetime):
        """In the list today - active again if the sync had set it inactive."""
        master.last_synced_at = now
        if master.missing_since is not None:
            master.missing_since = None
            master.is_active = True

    @staticmethod
    def save(db: Session, index: MasterIndex, master, values: dict, result: JobResult, now: datetime):
        """Creates (master None) or updates a master with the list values."""
        if master is None:
            master = InvestmentMaster(is_active=True, currency="INR", **values)
            MasterSyncService.release_identifiers(db, index, master, values)
            db.add(master)
            db.flush()
            result.masters_created += 1
        else:
            MasterSyncService.release_identifiers(db, index, master, values)
            if MasterSyncService.assign(master, values):
                result.masters_updated += 1
        MasterSyncService.mark_seen(master, now)
        index.reindex(master)
        return master

    # -----------------------------
    # Funds (AMFI)
    # -----------------------------
    @staticmethod
    def fund_values(scheme: AmfiScheme) -> dict:
        return {
            "investment_type": InvestmentType.MF,
            "code": scheme.amfi_code,
            "amfi_code": scheme.amfi_code,
            "name": scheme.name[:250],
            "isin": scheme.isin_growth,
            "isin_reinvest": scheme.isin_reinvest,
            "amc_name": scheme.amc_name[:150] if scheme.amc_name else None,
            "category": scheme.category[:100] if scheme.category else None,
            "scheme_type": scheme.scheme_type[:100] if scheme.scheme_type else None,
            "plan_type": scheme.plan_type,
            "option_type": scheme.option_type,
            "data_source": DataSource.AMFI,
            "user_id": None,
        }

    @staticmethod
    def save_fund(db: Session, index: MasterIndex, scheme: AmfiScheme, result: JobResult, now: datetime):
        """
        Existing funds of the scheme are updated (whatever their plan /
        option); new ones are only added for Direct + Growth schemes that
        are not traded on an exchange (ETFs are stocks). None = skipped.
        """
        master = MasterSyncService.resolve(db, index, index.fund_candidates(scheme), result)
        if master is None and (
            not is_direct_growth(scheme.name) or index.is_exchange_traded(scheme.isins)
        ):
            return None
        return MasterSyncService.save(db, index, master, MasterSyncService.fund_values(scheme), result, now)

    @staticmethod
    def deactivate_missing_funds(db: Session, seen_ids: set, today: date, schemes_read: int, result: JobResult):
        """
        AMFI funds not in the list: missing since today, inactive after
        MF_MISSING_DAYS. Skipped when the list looks cut.
        """
        if schemes_read < MIN_SCHEMES_FOR_DEACTIVATION:
            result.warn(
                SyncWarning.DEACTIVATION_SKIPPED,
                f"Only {schemes_read} schemes in the AMFI list - no fund set inactive.",
            )
            return
        missing = (
            db.query(InvestmentMaster)
            .filter(
                InvestmentMaster.investment_type == InvestmentType.MF,
                InvestmentMaster.data_source == DataSource.AMFI,
                InvestmentMaster.user_id.is_(None),
            )
            .all()
        )
        for master in missing:
            if master.id in seen_ids:
                continue
            if master.missing_since is None:
                master.missing_since = today
            if master.is_active and (today - master.missing_since).days >= MF_MISSING_DAYS:
                master.is_active = False
                result.masters_deactivated += 1
        db.flush()

    # -----------------------------
    # Stocks (NSE / BSE)
    # -----------------------------
    @staticmethod
    def stock_values(master, source: str, isin=None, name=None, symbol=None, series=None, official_name=False) -> dict:
        """
        List values of a stock. source NSE: symbol / series are the NSE
        ones, BSE: the scrip code / group. NSE comes first for the code,
        name and data source of a stock listed on both.
        """
        values = {"investment_type": InvestmentType.STOCK, "user_id": None}
        if upper(isin):
            values["isin"] = upper(isin)
        if source == PriceMarket.NSE:
            values["nse_symbol"] = upper(symbol)
            values["nse_series"] = upper(series)
        else:
            values["bse_code"] = upper(symbol)
            values["bse_group"] = upper(series)

        nse_symbol = values.get("nse_symbol") or (master.nse_symbol if master else None)
        bse_code = values.get("bse_code") or (master.bse_code if master else None)
        on_nse = bool(nse_symbol)

        values["data_source"] = DataSource.NSE if on_nse else DataSource.BSE
        values["code"] = nse_symbol if on_nse else bse_code

        # name: the NSE list, else the bhavcopy name the first time it is seen
        first_time = master is None or master.data_source not in DataSource.FEEDS
        if name and (official_name or first_time or (source == PriceMarket.NSE and master.data_source == DataSource.BSE)):
            values["name"] = name[:250]
        elif master is None:
            values["name"] = values["code"]

        # exchange of the price: kept when the stock is listed there
        exchange = master.exchange if master else None
        listed = {PriceMarket.NSE: bool(nse_symbol), PriceMarket.BSE: bool(bse_code)}
        if exchange not in PriceMarket.EXCHANGES or not listed[exchange]:
            values["exchange"] = PriceMarket.NSE if on_nse else PriceMarket.BSE

        if values.get("isin", "").startswith(FUND_ISIN_PREFIX) and not (master and master.category):
            values["category"] = ETF_CATEGORY
        return values

    @staticmethod
    def save_stock(
        db: Session,
        index: MasterIndex,
        source: str,
        result: JobResult,
        now: datetime,
        isin=None,
        symbol=None,
        series=None,
        name=None,
        official_name=False,
        sector=None,
        create=True,
    ):
        """Creates / updates the stock of a list row - None when skipped (create False)."""
        nse_symbol = symbol if source == PriceMarket.NSE else None
        bse_code = symbol if source == PriceMarket.BSE else None
        master = MasterSyncService.resolve(
            db, index, index.stock_candidates(isin, nse_symbol, bse_code), result
        )
        if master is None and not create:
            return None
        values = MasterSyncService.stock_values(master, source, isin, name, symbol, series, official_name)
        if sector:
            values["sector"] = sector[:100]
        return MasterSyncService.save(db, index, master, values, result, now)

    @staticmethod
    def deactivate_missing_stocks(db: Session, reference_day: date, result: JobResult):
        """
        Stocks of the lists not seen (list / bhavcopy) for STOCK_MISSING_DAYS
        before the latest trading day loaded are set inactive.
        """
        cutoff = reference_day - timedelta(days=STOCK_MISSING_DAYS)
        stocks = (
            db.query(InvestmentMaster)
            .filter(
                InvestmentMaster.investment_type == InvestmentType.STOCK,
                InvestmentMaster.data_source.in_([DataSource.NSE, DataSource.BSE]),
                InvestmentMaster.user_id.is_(None),
                InvestmentMaster.is_active.is_(True),
            )
            .all()
        )
        for master in stocks:
            seen = as_utc(master.last_synced_at).date() if master.last_synced_at else None
            if seen is not None and seen >= cutoff:
                continue
            master.missing_since = master.missing_since or (seen + timedelta(days=1) if seen else cutoff)
            master.is_active = False
            result.masters_deactivated += 1
        db.flush()
