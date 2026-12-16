from datetime import date, datetime
from decimal import Decimal

from app.imports.cas_parser import CasParser
from sqlalchemy import or_
from sqlalchemy.orm import Session
from app.schemas.investment_import import (
    ImportAnalysis,
    ImportedHolding,
    ImportedInvestmentAccount,
    ImportedInvestor,
    ImportedTransaction,
    InvestmentImportPreview,
)
from datetime import datetime
from app.models.investment_account import InvestmentAccount
from app.models.investment_transaction import InvestmentTransaction
from app.models.investment_holding import InvestmentHolding
from app.models.investment_master import InvestmentMaster
from app.schemas.investment_import_request import AccountMappingRequest, InvestmentImportRequest, HoldingImportRequest
from app.constants.investment_type import InvestmentType
from app.constants.market_data import DataSource
from app.utils.investment_matcher import InvestmentMatcher
from app.utils.market_data_identifiers import amfi_code_of, clean, symbol_key
from app.utils.investment_type import is_imported_type, is_priced_by_market_data
from app.constants.market_data import PriceSource
from app.services.price_history_service import PriceHistoryService
from app.models.investment_import import InvestmentImport
import uuid

class InvestmentImportService:
    @staticmethod
    def visible_investments(db: Session, user_id=None):
        """
        Shared investments (user_id empty) and the user's own - never the
        private investments of another user (e.g. their "SSY - Aanya").
        """
        query = db.query(InvestmentMaster)
        if user_id is None:
            return query.filter(InvestmentMaster.user_id.is_(None))
        return query.filter(
            or_(
                InvestmentMaster.user_id.is_(None),
                InvestmentMaster.user_id == user_id,
            )
        )

    @staticmethod
    def add_to_lookup(lookup, investment: InvestmentMaster):
        """
        Registers a master under its keys:
          isin    ISIN
          amfi    code (AMFI / RTA code of the CAS import) and amfi_code
          symbol  NSE symbol, BSE code - and the code of a stock (the CAS
                  import stores its symbol there)
          name    normalized name
        """
        if investment.isin:
            lookup["isin"][investment.isin.upper()] = investment

        for code in (investment.code, investment.amfi_code):
            if code:
                lookup["amfi"][code.upper()] = investment

        symbols = [investment.nse_symbol, investment.bse_code]
        if investment.investment_type == InvestmentType.STOCK:
            symbols.append(investment.code)
        for symbol in symbols:
            key = symbol_key(symbol)
            if key:
                lookup["symbol"][key] = investment

        lookup["name"][
            InvestmentMatcher.normalize(
                investment.name
            )
        ] = investment

    @staticmethod
    def build_investment_lookup(db: Session, user_id=None):

        investments = InvestmentImportService.visible_investments(db, user_id).all()

        lookup = {
            "isin": {},
            "amfi": {},
            "symbol": {},
            "name": {},
        }

        for investment in investments:
            InvestmentImportService.add_to_lookup(lookup, investment)

        return lookup

    @staticmethod
    def find_investment(
        lookup,
        holding,
    ):
        """By ISIN, AMFI code, trading symbol, then normalized name."""

        if holding.isin:
            investment = lookup["isin"].get(
                holding.isin.upper()
            )
            if investment:
                return investment

        if getattr(holding, "amfi_code", None):
            investment = lookup["amfi"].get(
                holding.amfi_code.upper()
            )
            if investment:
                return investment

        key = symbol_key(getattr(holding, "symbol", None))
        if key:
            investment = lookup["symbol"].get(key)
            if investment:
                return investment

        return lookup["name"].get(
            InvestmentMatcher.normalize(
                holding.scheme_name
            )
        )

    @staticmethod
    def load_existing_data(db, user_id):
        accounts = (
            db.query(InvestmentAccount)
            .filter(
                InvestmentAccount.user_id == user_id
            )
            .all()
        )

        investments = (
            InvestmentImportService.visible_investments(db, user_id)
            .all()
        )

        holdings = (
            db.query(InvestmentHolding)
            .filter(
                InvestmentHolding.user_id == user_id
            )
            .all()
        )

        return {
            "accounts": accounts,
            "investments": investments,
            "holdings": holdings,
        }
    
    @staticmethod
    def build_lookup(existing):
        account_by_name = {}
        for account in existing["accounts"]:
            account_by_name[
                account.name.strip().lower()
            ] = account

        investment_by_isin = {}
        investment_by_code = {}
        investment_by_name = {}

        for investment in existing["investments"]:
            if investment.isin:
                investment_by_isin[
                    investment.isin.strip().upper()
                ] = investment

            if investment.code:
                investment_by_code[
                    investment.code.strip()
                ] = investment

            investment_by_name[
                investment.name.strip().lower()
            ] = investment

        holding_lookup = set()

        for holding in existing["holdings"]:
            holding_lookup.add(
                (
                    str(holding.investment_account_id),
                    str(holding.investment_id),
                )
            )

        return {
            "account_by_name": account_by_name,
            "investment_by_isin": investment_by_isin,
            "investment_by_code": investment_by_code,
            "investment_by_name": investment_by_name,
            "holding_lookup": holding_lookup,
        }
    
    @staticmethod
    def parsedate(value: str):
        if not value:
            return None
        return datetime.strptime(
            value,
            "%d-%b-%Y"
        ).date()
    
    @staticmethod
    def preview(
        pdf_path: str,
        password: str,
    ) -> InvestmentImportPreview:

        data = CasParser.parse(
            pdf_path,
            password,
        )

        preview = InvestmentImportPreview(
            source=data.file_type,
            investor=ImportedInvestor(
                name=data.investor_info.name,
                email=data.investor_info.email,
                mobile=data.investor_info.mobile,
            ),
            statement_from=InvestmentImportService.parsedate(data.statement_period.from_),
            statement_to=InvestmentImportService.parsedate(data.statement_period.to),
            accounts=[],
            holdings=[],
            transactions=[],
            warnings=[],
            analysis=ImportAnalysis(),
        )

        InvestmentImportService.load_accounts(
            preview,
            data,
        )

        InvestmentImportService.load_holdings(
            preview,
            data,
        )

        InvestmentImportService.load_transactions(
            preview,
            data,
        )
        
        preview.total_holdings = len(
            preview.holdings
        )

        preview.total_transactions = len(
            preview.transactions
        )

        preview.total_portfolio_value = sum(
            (
                h.current_value
                for h in preview.holdings
            ),
            Decimal("0"),
        )
        preview.summary.total_accounts = len(preview.accounts)

        preview.summary.total_holdings = len(preview.holdings)

        preview.summary.total_transactions = len(preview.transactions)

        preview.summary.mutual_funds = len([
            h for h in preview.holdings
            if h.investment_type == "MF"
        ])

        preview.summary.stocks = len([
            h for h in preview.holdings
            if h.investment_type == "STOCK"
        ])

        preview.summary.portfolio_value = sum(
            h.current_value for h in preview.holdings
        )
        return preview
    
    @staticmethod
    def load_accounts(
        preview,
        data,
    ):
        for account in getattr(data, "accounts", []):
            preview.accounts.append(

                ImportedInvestmentAccount(
                    statement_account_id=account.client_id or account.name,
                    account_name=account.name,
                    account_type="STOCK" if account.client_id != "" else "MF",
                    dp_id=account.dp_id,
                    client_id=account.client_id,
                    folios=account.folios,
                    balance=account.balance,
                )
            )

        if getattr(data, "folios", None):
            has_mf_folios_account = any(
                account.statement_account_id == "Mutual Fund Folios"
                for account in preview.accounts
            )
            if not has_mf_folios_account:
                preview.accounts.append(
                    ImportedInvestmentAccount(
                        statement_account_id="Mutual Fund Folios",
                        account_name="Mutual Fund Folios",
                        account_type="MF",
                        folios=len(data.folios),
                        balance=sum(
                            (
                                scheme.valuation.value
                                for folio in data.folios
                                for scheme in folio.schemes
                            ),
                            Decimal("0"),
                        ),
                    )
                )

    @staticmethod
    def load_holdings(
        preview,
        data,
    ):
        for account in getattr(data, "accounts", []):
            # ---------------- Stocks ----------------
            account_id = account.client_id or account.name
            for stock in account.equities:
                preview.holdings.append(
                    ImportedHolding(
                        statement_account_id=account_id,
                        isin=stock.isin,
                        investment_type="STOCK",
                        scheme_name=stock.name,
                        company_name=stock.name,
                        exchange=stock.exchange,
                        units=stock.num_shares,
                        current_price=stock.price,
                        current_value=stock.value,
                        remarks=stock.symbol,
                    )
                )

            # ---------------- Mutual Funds ----------------
            mf_account_id = account.client_id or account.name
            for mf in account.mutual_funds:
                preview.holdings.append(
                    ImportedHolding(
                        statement_account_id=mf_account_id,
                        isin=mf.isin,
                        folio_number=mf.folio,
                        investment_type="MF",
                        scheme_name=mf.name,
                        amc_name=mf.name.split("#")[0]
                        if "#" in mf.name
                        else None,
                        units=mf.balance,
                        nav = (
                                mf.total_cost / mf.balance
                                if mf.total_cost and mf.balance
                                else mf.nav
                            ),
                        current_price=mf.nav,
                        current_value=mf.value,
                        remarks=mf.amfi,
                    )
                )

        for folio in getattr(data, "folios", []):
            for scheme in folio.schemes:
                if scheme.close <= 0 and scheme.valuation.value <= 0:
                    continue

                preview.holdings.append(
                    ImportedHolding(
                        statement_account_id="Mutual Fund Folios",
                        isin=scheme.isin,
                        folio_number=folio.folio,
                        investment_type="MF",
                        scheme_name=scheme.scheme.replace("\n", " ").strip(),
                        amc_name=folio.amc,
                        category=scheme.type,
                        units=scheme.close,
                        nav=scheme.valuation.nav,
                        current_price=scheme.valuation.nav,
                        current_value=scheme.valuation.value,
                        remarks=scheme.amfi or scheme.rta_code,
                    )
                )
    
    @staticmethod
    def load_transactions(
        preview,
        data,
    ):

        return
    
    @staticmethod
    def count_existing_accounts(
        db,
        preview,
        user_id,
    ):
        count = 0
        for account in preview.accounts:
            exists = db.query(
                InvestmentAccount
            ).filter(
                InvestmentAccount.user_id == user_id,
                InvestmentAccount.name == account.account_name,
            ).first()
            if exists:
                count += 1

        return count

    @staticmethod
    def count_existing_investments(
        preview,
        lookup,
    ):
        count = 0
        for holding in preview.holdings:
            investment = None
            if holding.isin:
                investment = lookup[
                    "investment_by_isin"
                ].get(
                    holding.isin.strip().upper()
                )

            if (
                investment is None
                and holding.investment_type == "MF"
                and holding.remarks
            ):
                investment = lookup[
                    "investment_by_code"
                ].get(
                    holding.remarks.strip()
                )

            if investment is None:
                investment = lookup[
                    "investment_by_name"
                ].get(
                    holding.scheme_name.strip().lower()
                )

            if investment:
                count += 1

        return count

    @staticmethod
    def count_existing_holdings(
        preview,
        lookup,
    ):
        """
        Holdings of the statement the user already has: same investment in
        the investment account named like the statement account of the
        holding (demat account of any broker, "Mutual Fund Folios" ...).
        """
        # statement account id -> its name
        statement_accounts = {
            account.statement_account_id: account.account_name
            for account in preview.accounts
        }

        count = 0
        for holding in preview.holdings:
            investment = None
            if holding.isin:
                investment = lookup[
                    "investment_by_isin"
                ].get(
                    holding.isin.strip().upper()
                )

            if (
                investment is None
                and holding.investment_type == "MF"
                and holding.remarks
            ):
                investment = lookup[
                    "investment_by_code"
                ].get(
                    holding.remarks.strip()
                )

            if investment is None:
                investment = lookup[
                    "investment_by_name"
                ].get(
                    holding.scheme_name.strip().lower()
                )

            if investment is None:
                continue

            account_name = statement_accounts.get(
                holding.statement_account_id,
                holding.statement_account_id,
            )
            if not account_name:
                continue

            account = lookup[
                "account_by_name"
            ].get(
                account_name.lower()
            )

            if account is None:
                continue

            key = (
                str(account.id),
                str(investment.id),
            )

            if key in lookup["holding_lookup"]:

                count += 1

        return count

    @staticmethod
    def analyze(
        db: Session,
        preview: InvestmentImportPreview,
        user_id: int,
    ) -> ImportAnalysis:

        analysis = ImportAnalysis()
        existing = InvestmentImportService.load_existing_data(
            db,
            user_id,
        )

        lookup = InvestmentImportService.build_lookup(
            existing
        )

        analysis.existing_accounts = (
            InvestmentImportService.count_existing_accounts(
                db,
                preview,
                user_id
            )
        )

        analysis.new_accounts = (
            len(preview.accounts)
            - analysis.existing_accounts
        )

        analysis.existing_investments = (
            InvestmentImportService.count_existing_investments(
                preview,
                lookup,
            )
        )

        analysis.new_investments = (
            len(preview.holdings)
            - analysis.existing_investments
        )

        analysis.existing_holdings = (
            InvestmentImportService.count_existing_holdings(
                preview,
                lookup,
            )
        )

        analysis.new_holdings = (
            len(preview.holdings)
            - analysis.existing_holdings
        )

        return analysis 
    
    from app.models.investment_import import InvestmentImport
    @staticmethod
    def create_import_history(
        db: Session,
        user_id,
        request: InvestmentImportRequest,
    ):

        history = InvestmentImport(
            user_id=user_id,
            source=request.source,
            file_name=request.file_name,
            statement_hash=request.statement_hash,
            statement_from=request.statement_from,
            statement_to=request.statement_to,
            investor_name=request.investor_name,
            accounts_found=len(request.account_mappings),
            holdings_found=len(request.holdings),
            transactions_found=len(request.transactions),
            status="IN_PROGRESS",
            started_at=datetime.utcnow(),
        )

        db.add(history)
        db.flush()
        return history
    
    @staticmethod
    def complete_import_history(
        db: Session,
        history: InvestmentImport,
        result,
    ):
        history.accounts_created = result["accounts_created"]
        history.investments_created = result["investments_created"]
        history.holdings_created = result["holdings_created"]
        history.holdings_updated = result["holdings_updated"]
        history.holdings_closed = result["holdings_closed"]
        history.transactions_imported = result["transactions_imported"]
        history.status = "SUCCESS"
        history.completed_at = datetime.utcnow()
        history.duration_ms = int(
            (
                history.completed_at -
                history.started_at
            ).total_seconds() * 1000
        )

    @staticmethod
    def fail_import_history(
        history: InvestmentImport,
        error: Exception,
    ):
        history.status = "FAILED"
        history.error_message = str(error)
        history.completed_at = datetime.utcnow()
        history.duration_ms = int(
            (
                history.completed_at -
                history.started_at
            ).total_seconds() * 1000
        )

    @staticmethod
    def new_investment_values(holding: HoldingImportRequest) -> dict:
        """
        Shared master of a holding not known yet (data_source CAS). code:
        AMFI code, else the remarks of the statement (RTA code / stock
        symbol), the symbol, the ISIN.
        """
        code = (
            clean(holding.amfi_code)
            or clean(holding.remarks)
            or clean(holding.symbol)
            or clean(holding.isin)
        )
        if code is None:
            raise ValueError(
                f"{holding.scheme_name}: no ISIN, AMFI code or symbol to identify it."
            )

        values = {
            "investment_type": holding.investment_type,
            "code": code,
            "name": holding.scheme_name,
            "isin": holding.isin,
            "amc_name": holding.amc_name,
            "exchange": holding.exchange,
            "category": holding.category,
            "sector": holding.sector,
            "currency": "INR",
            "is_active": True,
            "data_source": DataSource.CAS,
            "user_id": None,
        }
        if holding.investment_type == InvestmentType.MF:
            values["amfi_code"] = amfi_code_of(holding.amfi_code, holding.remarks)
        return values

    @staticmethod
    def create_or_get_investments(
        db: Session,
        holdings: list[HoldingImportRequest],
        user_id=None,
    ):
        lookup = InvestmentImportService.build_investment_lookup(db, user_id)
        investments = {}
        created = 0
        for holding in holdings:
            investment = InvestmentImportService.find_investment(
                lookup=lookup,
                holding=holding,
            )

            if investment is None:
                investment = InvestmentMaster(
                    **InvestmentImportService.new_investment_values(holding),
                )

                db.add(investment)
                db.flush()
                created += 1
                InvestmentImportService.add_to_lookup(lookup, investment)

            investment_key = InvestmentImportService.get_investment_key(
                holding
            )
            investments[investment_key] = investment

        return {
            "created": created,
            "investments": investments,
        }

    @staticmethod
    def create_or_get_accounts(
        db: Session,
        user_id: int,
        mappings: list[AccountMappingRequest],
    ):
        accounts = {}
        created = 0
        for mapping in mappings:
            if mapping.create_new:
                account = InvestmentAccount(
                    name=mapping.new_account_name,
                    account_type=mapping.statement_account_type,
                    provider_name=mapping.statement_account_name,
                    account_number=None,
                    notes="Created from Investment Import",
                    user_id=user_id,
                    created_at=datetime.utcnow(),
                    updated_at=datetime.utcnow(),
                )

                db.add(account)
                db.flush()
                created += 1
            else:
                account = (
                    db.query(InvestmentAccount)
                    .filter(
                        InvestmentAccount.id == mapping.mapped_account_id,
                        InvestmentAccount.user_id == user_id,
                    )
                    .first()
                )

                if account is None:
                    raise Exception(
                        f"Investment Account not found. Id : {mapping.mapped_account_id}"
                    )
            accounts[mapping.statement_account_id] = account
        return {
            "created": created,
            "accounts": accounts,
        }
    
    @staticmethod
    def get_investment_key(holding):
        if getattr(holding, "isin", None):
            return holding.isin.upper()
        if getattr(holding, "amfi_code", None):
            return holding.amfi_code.upper()
        # if getattr(holding, "symbol", None):
        #     return holding.symbol.upper()
        
        return holding.scheme_name.upper()
    
    @staticmethod
    def import_holdings(
        db: Session,
        user_id: int,
        request: InvestmentImportRequest,
        account_lookup,
        investment_lookup,
    ):
        created = 0
        updated = 0
        existing_holdings = (
            db.query(InvestmentHolding)
            .filter(
                InvestmentHolding.user_id == user_id
            )
            .all()
        )

        holding_lookup = {}
        for holding in existing_holdings:
            key = (
                holding.investment_account_id,
                holding.investment_id,
            )
            holding_lookup[key] = holding

        for item in request.holdings:
            if not item.import_flag:
                continue
            account = account_lookup["accounts"][
                item.statement_account_id
            ]
            investment_key = InvestmentImportService.get_investment_key(
                item
            )
            investment = investment_lookup["investments"][
                investment_key
            ]
            key = (
                account.id,
                investment.id,
            )

            existing = holding_lookup.get(key)
            invested_amount = item.units * item.nav
            if is_priced_by_market_data(investment.investment_type):
                # the price belongs to the master - the statement NAV /
                # price goes to its price history
                InvestmentImportService.record_statement_price(
                    db,
                    investment,
                    request.statement_to,
                    item.current_price,
                )
                current_price = current_value = profit_loss = profit_percentage = None
            else:
                current_price = item.current_price
                current_value = item.current_value
                profit_loss = current_value - invested_amount
                profit_percentage = 0
                if invested_amount > 0:
                    profit_percentage = (
                        profit_loss * 100
                    ) / invested_amount

            if existing:
                existing.units = item.units
                existing.average_price = item.nav
                existing.current_price = current_price
                existing.invested_amount = invested_amount
                existing.current_value = current_value
                existing.profit_loss = profit_loss
                existing.profit_percentage = profit_percentage
                existing.remarks = item.remarks
                existing.last_updated = datetime.utcnow()
                existing.updated_at = datetime.utcnow()

                updated += 1

            else:
                holding = InvestmentHolding(
                    investment_account_id=account.id,
                    investment_id=investment.id,
                    units=item.units,
                    average_price=item.nav,
                    current_price=current_price,
                    invested_amount=invested_amount,
                    current_value=current_value,
                    profit_loss=profit_loss,
                    profit_percentage=profit_percentage,
                    remarks=item.remarks,
                    last_updated=datetime.utcnow(),
                    user_id=user_id,
                    created_at=datetime.utcnow(),
                    updated_at=datetime.utcnow(),
                )

                db.add(holding)
                created += 1

        return {
            "created": created,
            "updated": updated,
        }

    @staticmethod
    def record_statement_price(db: Session, investment: InvestmentMaster, statement_date, price):
        """
        NAV / price of the statement as the price of the master on the
        statement day - kept unless the market data has that day already
        (AMFI / NSE / BSE are more trusted); the latest price of the master
        only moves to it when it is newer.
        """
        if statement_date is None or price is None or Decimal(str(price)) <= 0:
            return False
        return PriceHistoryService.record(
            db,
            investment,
            statement_date,
            Decimal(str(price)),
            PriceSource.CAS,
        )

    @staticmethod
    def parse_transaction_date(value):
        """ISO date (as sent back from the preview) or as in the statement (01-Jan-2024)."""
        if isinstance(value, date):
            return value
        try:
            return date.fromisoformat(value)
        except ValueError:
            return InvestmentImportService.parsedate(value)

    @staticmethod
    def transaction_account(request, item, account_lookup):
        """
        Investment account of an imported transaction: the one mapped to
        its statement account, else the one of the imported holding of the
        same investment. None when it is not known.
        """
        accounts = account_lookup["accounts"]
        if item.statement_account_id in accounts:
            return accounts[item.statement_account_id]

        key = InvestmentImportService.get_investment_key(item)
        for holding in request.holdings:
            if (
                holding.import_flag
                and holding.statement_account_id in accounts
                and InvestmentImportService.get_investment_key(holding) == key
            ):
                return accounts[holding.statement_account_id]
        return None

    @staticmethod
    def import_transactions(
        db: Session,
        user_id: int,
        request: InvestmentImportRequest,
        account_lookup,
        investment_lookup,
    ):
        """
        Transactions of the statement. Skipped: already imported (same
        account, investment, date, type, units and amount) and those whose
        account / investment is not part of the import.
        """

        if not request.transactions:
            return 0

        existing = (
            db.query(InvestmentTransaction)
            .filter(
                InvestmentTransaction.user_id == user_id,
                # manual payments of a holding are not imported rows
                InvestmentTransaction.investment_holding_id.is_(None),
            )
            .all()
        )

        transaction_lookup = set()

        for txn in existing:

            key = (
                txn.investment_account_id,
                txn.investment_id,
                txn.transaction_date,
                txn.transaction_type,
                txn.units,
                txn.amount,
            )

            transaction_lookup.add(key)

        imported = 0

        for item in request.transactions:

            if not item.import_flag:
                continue

            account = InvestmentImportService.transaction_account(
                request,
                item,
                account_lookup,
            )

            investment_key = InvestmentImportService.get_investment_key(
                item
            )

            investment = investment_lookup["investments"].get(
                investment_key
            )

            if account is None or investment is None:
                continue

            transaction_date = InvestmentImportService.parse_transaction_date(
                item.transaction_date
            )
            units = Decimal(str(item.units))
            amount = Decimal(str(item.amount))

            key = (
                account.id,
                investment.id,
                transaction_date,
                item.transaction_type,
                units,
                amount,
            )

            if key in transaction_lookup:
                continue

            transaction = InvestmentTransaction(
                investment_account_id=account.id,
                investment_id=investment.id,
                transaction_date=transaction_date,
                transaction_type=item.transaction_type,
                units=units,
                # the statement NAV is the price of the transaction
                price=Decimal(str(item.nav)),
                amount=amount,
                balance_units=(
                    Decimal(str(item.balance_units))
                    if item.balance_units is not None
                    else None
                ),
                remarks=item.remarks,
                user_id=user_id,
                created_at=datetime.utcnow(),
                updated_at=datetime.utcnow(),
            )

            db.add(transaction)
            imported += 1
        return imported

    @staticmethod
    def sync_account_holdings(
        db: Session,
        user_id,
        request: InvestmentImportRequest,
        account_lookup,
        investment_lookup,
    ):
        closed = 0
        imported_accounts = {}
        for item in request.holdings:
            if not item.import_flag:
                continue
            account = account_lookup["accounts"][
                item.statement_account_id
            ]
            investment_key = InvestmentImportService.get_investment_key(
                item
            )
            investment = investment_lookup["investments"][
                investment_key
            ]
            if account.id not in imported_accounts:
                imported_accounts[account.id] = set()

            imported_accounts[account.id].add(
                investment.id
            )

        for account_id, investment_ids in imported_accounts.items():
            holdings = (
                db.query(InvestmentHolding)
                .filter(
                    InvestmentHolding.user_id == user_id,
                    InvestmentHolding.investment_account_id == account_id,
                )
                .all()
            )

            for holding in holdings:
                if holding.investment_id in investment_ids:
                    continue
                # gold / saving schemes ... are never in a CAS statement -
                # only mutual funds / stocks missing from it are closed
                if not is_imported_type(holding.investment.investment_type):
                    continue
                if float(holding.units) == 0:
                    continue
                # sold out: nothing invested, no value (funds / stocks keep
                # no price - it is the master's)
                holding.units = 0
                holding.invested_amount = 0
                holding.current_price = None
                holding.current_value = None
                holding.profit_loss = None
                holding.profit_percentage = None
                holding.last_updated = datetime.utcnow()
                holding.updated_at = datetime.utcnow()
                closed += 1
        return closed

    @staticmethod
    def validate_import_request(
        db: Session,
        user_id,
        request: InvestmentImportRequest,
    ):
        if not request.account_mappings:
            raise ValueError("No account mapping found.")

        if not request.holdings:
            raise ValueError("No holdings found to import.")

        if not any(h.import_flag for h in request.holdings):
            raise ValueError("Please select at least one holding.")

        statement_accounts = {
            h.statement_account_id
            for h in request.holdings
            if h.import_flag
        }

        mapped_accounts = {
            m.statement_account_id
            for m in request.account_mappings
        }

        missing_accounts = statement_accounts - mapped_accounts

        if missing_accounts:
            raise ValueError(
                "Some statement accounts are not mapped."
            )

        used_account_ids = set()

        for mapping in request.account_mappings:

            if mapping.create_new:

                if (
                    not mapping.new_account_name
                    or not mapping.new_account_name.strip()
                ):
                    raise ValueError(
                        f"Please enter account name for '{mapping.statement_account_name}'."
                    )

                continue

            if mapping.mapped_account_id is None:
                raise ValueError(
                    f"Please map '{mapping.statement_account_name}'."
                )

            account = (
                db.query(InvestmentAccount)
                .filter(
                    InvestmentAccount.id == mapping.mapped_account_id,
                    InvestmentAccount.user_id == user_id,
                )
                .first()
            )

            if account is None:
                raise ValueError(
                    f"Investment account not found for '{mapping.statement_account_name}'."
                )

            if account.account_type != mapping.statement_account_type:
                raise ValueError(
                    f"Account type mismatch for '{mapping.statement_account_name}'."
                )

            if account.id in used_account_ids:
                raise ValueError(
                    f"Investment account '{account.name}' is mapped more than once."
                )

            used_account_ids.add(account.id)

    @staticmethod
    def import_data(
        db: Session,
        user_id: int,
        request: InvestmentImportRequest,
    ):
        try:
            InvestmentImportService.validate_import_request(
                db=db,
                user_id=user_id,
                request=request,
            )
            history = InvestmentImportService.create_import_history(
                db=db,
                user_id=user_id,
                request=request,
            )
            account_lookup = InvestmentImportService.create_or_get_accounts(
                db=db,
                user_id=user_id,
                mappings=request.account_mappings,
            )

            investment_lookup = InvestmentImportService.create_or_get_investments(
                db=db,
                holdings=request.holdings,
                user_id=user_id,
            )

            transaction_count = InvestmentImportService.import_transactions(
                db=db,
                user_id=user_id,
                request=request,
                account_lookup=account_lookup,
                investment_lookup=investment_lookup,
            )

            holding_result = InvestmentImportService.import_holdings(
                db=db,
                user_id=user_id,
                request=request,
                account_lookup=account_lookup,
                investment_lookup=investment_lookup,
            )
            closed_holdings = InvestmentImportService.sync_account_holdings(
                db=db,
                user_id=user_id,
                request=request,
                account_lookup=account_lookup,
                investment_lookup=investment_lookup,
            )
            db.commit()
            result = {
                "accounts_created": account_lookup["created"],
                "investments_created": investment_lookup["created"],
                "transactions_imported": transaction_count,
                "holdings_created": holding_result["created"],
                "holdings_updated": holding_result["updated"],
                "holdings_closed": closed_holdings,
            }
            InvestmentImportService.complete_import_history(
                db=db,
                history=history,
                result=result,
            )
            return result

        except Exception as ex:
            db.rollback()
            raise
