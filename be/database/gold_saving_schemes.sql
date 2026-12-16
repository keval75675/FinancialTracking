-- =====================================================================
-- Gold, Saving Schemes (SSY / NSC / KVP / SCSS / PO RD ...) and holding
-- payments
--
-- Run once on the existing database (safe to run again - every step
-- checks what is already there):
--
--     psql -v ON_ERROR_STOP=1 -d <database> -f database/gold_saving_schemes.sql
--
-- Rollback: database/gold_saving_schemes_rollback.sql
--
-- ---------------------------------------------------------------------
-- Design
-- ---------------------------------------------------------------------
-- Investment types stay static (app/constants/investment_type.py and
-- src/constants/investment.ts) - NO types table. New types only need
-- new rows in the existing tables:
--
--   investment_accounts.account_type   'GOLD' / 'SAVING_SCHEME' (+ existing)
--   investment_master.investment_type  'GOLD', 'SSY', 'NSC', 'KVP',
--                                      'SCSS', 'PO_RD', 'NPS', 'LIC',
--                                      'OTHER' (+ 'MF' / 'STOCK')
--
-- Holdings keep their current columns:
--   MARKET types (MF / STOCK / GOLD / NPS): units x current_price
--       GOLD: units = grams, prices = rate per gram
--   VALUE types (SSY / NSC / KVP / SCSS / PO_RD / LIC / OTHER): the
--       amounts are entered directly and stored as
--       units = 1, average_price = invested amount,
--       current_price = current value
--   so invested_amount / current_value / profit_loss keep working for
--   the net worth and the investments overview unchanged.
--
-- Payments on a holding reuse investment_transactions (today only
-- filled by the CAS import). A manual payment is linked to its holding
-- through the new investment_holding_id column:
--
--   DEPOSIT     VALUE types   amount > 0                (units / price 0)
--   WITHDRAWAL  VALUE types   amount > 0                (units / price 0)
--   BUY         MARKET types  units > 0, price > 0, amount > 0
--   SELL        MARKET types  units > 0, price > 0, amount > 0
--
--   import_source = 'MANUAL' for these rows.
--   cost_amount = invested amount the payment added (BUY / DEPOSIT: its
--   amount) or took out (SELL / WITHDRAWAL: at the average cost). Kept
--   so a payment can be edited / deleted exactly.
--   Imported (CAS) rows keep investment_holding_id empty and are not
--   checked - their transaction types / amounts are unchanged.
--   Deleting a holding deletes its payments (ON DELETE CASCADE).
--
-- Changes
--   1. investment_transactions.price - made sure it exists (the ORM
--      model uses price; a database created with a "nav" column has it
--      renamed, data kept).
--   2. investment_transactions.investment_holding_id + foreign key
--      (ON DELETE CASCADE) + partial index by holding and date,
--      investment_transactions.cost_amount.
--   3. ck_investment_transactions_payment - rules of the manual payments
--      (dropped and added again, so a re-run brings it up to date).
--   4. investment_master: index on user_id. Masters created from the
--      screens become private to the user (user_id set); the ones with
--      user_id empty (CAS import / existing) stay shared - no data is
--      changed.
-- =====================================================================

BEGIN;

-- ---------------------------------------------------------------------
-- 0. The tables this script builds on must exist
-- ---------------------------------------------------------------------
DO $$
DECLARE
    missing text;
BEGIN
    SELECT string_agg(required.name, ', ')
      INTO missing
      FROM unnest(ARRAY[
               'users',
               'investment_accounts',
               'investment_master',
               'investment_holdings',
               'investment_transactions'
           ]) AS required(name)
     WHERE to_regclass(required.name) IS NULL;

    IF missing IS NOT NULL THEN
        RAISE EXCEPTION 'gold_saving_schemes.sql: missing table(s): %', missing;
    END IF;
END
$$;

-- ---------------------------------------------------------------------
-- 1. investment_transactions.price (ORM column name)
-- ---------------------------------------------------------------------
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
          FROM information_schema.columns
         WHERE table_schema = current_schema()
           AND table_name = 'investment_transactions'
           AND column_name = 'price'
    ) THEN
        IF EXISTS (
            SELECT 1
              FROM information_schema.columns
             WHERE table_schema = current_schema()
               AND table_name = 'investment_transactions'
               AND column_name = 'nav'
        ) THEN
            ALTER TABLE investment_transactions RENAME COLUMN nav TO price;
            RAISE NOTICE 'investment_transactions.nav renamed to price';
        ELSE
            ALTER TABLE investment_transactions
                ADD COLUMN price NUMERIC(18, 6) NOT NULL DEFAULT 0;
            RAISE NOTICE 'investment_transactions.price added';
        END IF;
    END IF;
END
$$;

-- ---------------------------------------------------------------------
-- 2. Link of a manual payment to its holding
-- ---------------------------------------------------------------------
ALTER TABLE investment_transactions
    ADD COLUMN IF NOT EXISTS investment_holding_id UUID;

-- Invested amount added / taken out by a manual payment
ALTER TABLE investment_transactions
    ADD COLUMN IF NOT EXISTS cost_amount NUMERIC(18, 2);

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
          FROM pg_constraint
         WHERE conname = 'fk_investment_transactions_holding'
           AND conrelid = 'investment_transactions'::regclass
    ) THEN
        ALTER TABLE investment_transactions
            ADD CONSTRAINT fk_investment_transactions_holding
            FOREIGN KEY (investment_holding_id)
            REFERENCES investment_holdings (id)
            ON DELETE CASCADE;
    END IF;
END
$$;

-- Payments of a holding, by date (imported rows have no holding - left out)
CREATE INDEX IF NOT EXISTS ix_investment_transactions_holding_date
    ON investment_transactions (investment_holding_id, transaction_date)
    WHERE investment_holding_id IS NOT NULL;

-- ---------------------------------------------------------------------
-- 3. Rules of the manual payments (imported rows are not checked)
-- ---------------------------------------------------------------------
ALTER TABLE investment_transactions
    DROP CONSTRAINT IF EXISTS ck_investment_transactions_payment;

ALTER TABLE investment_transactions
    ADD CONSTRAINT ck_investment_transactions_payment
    CHECK (
        investment_holding_id IS NULL
        OR (
            cost_amount IS NOT NULL
            AND cost_amount >= 0
            AND (
                (
                    transaction_type IN ('DEPOSIT', 'WITHDRAWAL')
                    AND amount > 0
                )
                OR (
                    transaction_type IN ('BUY', 'SELL')
                    AND units > 0
                    AND price > 0
                    AND amount > 0
                )
            )
        )
    );

-- ---------------------------------------------------------------------
-- 4. Masters per user (empty user_id = shared)
-- ---------------------------------------------------------------------
CREATE INDEX IF NOT EXISTS ix_investment_master_user_id
    ON investment_master (user_id);

-- ---------------------------------------------------------------------
-- Documentation
-- ---------------------------------------------------------------------
COMMENT ON COLUMN investment_transactions.investment_holding_id IS
    'Manual payment (DEPOSIT / WITHDRAWAL / BUY / SELL) of this holding. Empty for imported rows.';

COMMENT ON COLUMN investment_transactions.cost_amount IS
    'Manual payment: invested amount added (BUY / DEPOSIT) or taken out at the average cost (SELL / WITHDRAWAL).';

COMMENT ON COLUMN investment_master.investment_type IS
    'MF / STOCK / GOLD / SSY / NSC / KVP / SCSS / PO_RD / NPS / LIC / OTHER - see app/constants/investment_type.py';

COMMENT ON COLUMN investment_master.user_id IS
    'Owner - empty = shared (CAS import / existing rows)';

COMMIT;
