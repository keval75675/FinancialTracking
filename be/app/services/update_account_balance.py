from app.models.models import  Account
from decimal import Decimal

def update_account_balance(
    db,
    account_id,
    amount_change
):
    account = (
        db.query(Account)
        .filter(
            Account.id == account_id
        )
        .first()
    )

    account.current_balance += Decimal(
        str(amount_change)
    )