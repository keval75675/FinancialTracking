# Gold, Saving Schemes and holding payments - database design

Script: `database/gold_saving_schemes.sql` · Rollback: `database/gold_saving_schemes_rollback.sql`
Tests: `tests/test_gold_saving_schemes_db_script.py` (needs `TEST_POSTGRES_URL`)

```
psql -v ON_ERROR_STOP=1 -d <database> -f database/gold_saving_schemes.sql
```

The script is idempotent (safe to run again) and runs in one transaction. A database with an
earlier version of the script applied is brought up to date by running it again.

## Decisions

| Topic | Decision |
|---|---|
| Investment types | Static in code (`app/constants/investment_type.py`, `src/constants/investment.ts`) - **no types table** |
| Gold | `investment_type = 'GOLD'`, MARKET valuation (units = grams, price = rate per gram), own net worth line "Gold" |
| SSY / NSC / KVP / SCSS / PO RD | VALUE valuation, net worth line "Saving Schemes" |
| NPS | MARKET valuation, "Other Investments" |
| LIC / OTHER | VALUE valuation, "Other Investments" |
| Maturity dates, value history | Not stored (out of scope) |
| Payments | Rows of the existing `investment_transactions`, linked to the holding |

## Valuation without new holding columns

| Mode | Types | Stored in `investment_holdings` |
|---|---|---|
| MARKET | MF, STOCK, GOLD, NPS | `units` x `current_price` (as today) |
| VALUE | SSY, NSC, KVP, SCSS, PO_RD, LIC, OTHER | `units = 1`, `average_price` = invested amount, `current_price` = current value |

`invested_amount`, `current_value`, `profit_loss`, `profit_percentage` are calculated exactly as
today, so net worth, allocation and the holdings table need no schema change.

## Schema changes

```
investment_holdings (unchanged)
        │ 1
        │ ON DELETE CASCADE
        │ *
investment_transactions
  + investment_holding_id  UUID NULL  -> investment_holdings.id   (fk_investment_transactions_holding)
  + cost_amount            NUMERIC(18,2) NULL - invested amount added / taken out by a payment
  + ix_investment_transactions_holding_date (investment_holding_id, transaction_date)
        WHERE investment_holding_id IS NOT NULL
  + ck_investment_transactions_payment
    price  - made sure it exists (a "nav" column is renamed, data kept)

investment_master
  + ix_investment_master_user_id (user_id)
```

### Payment rows (`investment_holding_id` set, `import_source = 'MANUAL'`)

| transaction_type | For | units | price | amount | cost_amount |
|---|---|---|---|---|---|
| DEPOSIT | VALUE types | 0 | 0 | > 0 | = amount |
| WITHDRAWAL | VALUE types | 0 | 0 | > 0 | invested x amount / value |
| BUY | MARKET types | > 0 (grams) | > 0 (rate) | > 0 (default units x price) | = amount |
| SELL | MARKET types | > 0 | > 0 | > 0 | units x average cost |

Enforced by `ck_investment_transactions_payment` (cost_amount required, >= 0).
`cost_amount` lets an edit / delete give back exactly what the payment changed, whatever
happened to the average cost since (see `app/utils/holding_payment_calculator.py`). Rows imported from a CAS statement keep
`investment_holding_id` empty and are **not** checked (their types / amounts are unchanged).

Deleting a holding deletes its payments; imported rows of the same account / investment stay.

### Masters per user

`investment_master.user_id` already exists but was never filled. From now on masters created
from the screens get the user id (names such as "SSY - Aanya" are personal). Rows with an empty
`user_id` (CAS import, existing data) stay shared - **no data is changed**.

## Rollback

Removes the columns (with the foreign key, index and check) and the master index.
**Manual payments are deleted.** Holdings, masters, accounts of the new types, imported
transactions and the `price` column are kept.

## Not in the database (by design)

- Type list / valuation mode / net worth group - code constants.
- No CHECK on `investment_master.investment_type` or `investment_accounts.account_type` -
  adding a type stays a code-only change.
