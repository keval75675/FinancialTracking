from app.constants.investment_type import ValuationMode


class InvestmentTransactionType:

    BUY = "BUY"

    SELL = "SELL"

    SIP = "SIP"

    REDEMPTION = "REDEMPTION"

    SWITCH_IN = "SWITCH_IN"

    SWITCH_OUT = "SWITCH_OUT"

    DIVIDEND = "DIVIDEND"

    BONUS = "BONUS"

    SPLIT = "SPLIT"

    MERGER = "MERGER"

    REVERSAL = "REVERSAL"

    OTHER = "OTHER"

    # Manual payments of a holding (VALUE types: SSY, NSC ...)
    DEPOSIT = "DEPOSIT"

    WITHDRAWAL = "WITHDRAWAL"

    # Manual payments allowed per valuation mode - BUY / SELL of units
    # (gold grams) or DEPOSIT / WITHDRAWAL of an amount
    PAYMENTS = {
        ValuationMode.MARKET: [BUY, SELL],
        ValuationMode.VALUE: [DEPOSIT, WITHDRAWAL],
    }

    ALL_PAYMENTS = [BUY, SELL, DEPOSIT, WITHDRAWAL]


# investment_transactions.import_source of the manual payments
MANUAL_SOURCE = "MANUAL"