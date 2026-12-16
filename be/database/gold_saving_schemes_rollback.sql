-- =====================================================================
-- Rollback of database/gold_saving_schemes.sql
--
--     psql -v ON_ERROR_STOP=1 -d <database> -f database/gold_saving_schemes_rollback.sql
--
-- WARNING: the manual payments (investment_transactions rows linked to a
-- holding) are DELETED - they cannot be told apart from imported rows
-- once the link column is gone. The holdings themselves, their amounts
-- and the imported transactions are kept.
--
-- Not reverted:
--   - investment_transactions.price (the ORM model needs this name)
--   - rows with the new types (GOLD / SSY / ... masters, holdings,
--     investment accounts) - they stay and are counted under
--     "Other Investments" by the previous application version.
--
-- Safe to run again.
-- =====================================================================

BEGIN;

DO $$
BEGIN
    IF EXISTS (
        SELECT 1
          FROM information_schema.columns
         WHERE table_schema = current_schema()
           AND table_name = 'investment_transactions'
           AND column_name = 'investment_holding_id'
    ) THEN
        DELETE FROM investment_transactions
         WHERE investment_holding_id IS NOT NULL;
    END IF;
END
$$;

ALTER TABLE investment_transactions
    DROP CONSTRAINT IF EXISTS ck_investment_transactions_payment;

DROP INDEX IF EXISTS ix_investment_transactions_holding_date;

ALTER TABLE investment_transactions
    DROP CONSTRAINT IF EXISTS fk_investment_transactions_holding;

ALTER TABLE investment_transactions
    DROP COLUMN IF EXISTS investment_holding_id;

ALTER TABLE investment_transactions
    DROP COLUMN IF EXISTS cost_amount;

DROP INDEX IF EXISTS ix_investment_master_user_id;

COMMENT ON COLUMN investment_master.investment_type IS NULL;
COMMENT ON COLUMN investment_master.user_id IS NULL;

COMMIT;
